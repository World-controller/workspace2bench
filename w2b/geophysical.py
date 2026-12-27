"""Original multi-file public-domain river and seismic analysis tasks."""
import ast
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import __version__
from .core import AgentFault, EnvironmentFault, _no_links, number, read_json, write_json
from .ecology import table

SOURCES=Path(__file__).resolve().parents[1]/'materials/geophysical'
TEMPLATES=Path(__file__).resolve().parent/'templates_v04'
LICENSE='LicenseRef-USGS-Public-Domain'
FACTOR=.028316846592
FILES={'river-daily-2020.json','earthquakes-2020.csv','earthquakes-2021.csv','earthquakes-2022.csv','USGS_PUBLIC_DOMAIN.txt'}
CONSTANTS={
 'river':{'clean.py':{'APPROVED_ONLY':(False,True),'FLOW_FACTOR':(1.0,FACTOR)},
          'model.py':{'DAY_SECONDS':(1.0,86400.0),'QUANTILE_MODE':('nearest','linear','interpolated')}},
 'earthquake':{'clean.py':{'EVENT_TYPE':('explosion','earthquake'),'MAG_TYPE':('mb','mww')},
               'model.py':{'COUNT_MODE':('interval','cumulative'),'LOG_MODE':('natural','log10'),'MODEL_FORM':('affine','centered')}}}
CORRECT={'river':{'APPROVED_ONLY':True,'FLOW_FACTOR':FACTOR,'DAY_SECONDS':86400.0,'QUANTILE_MODE':'linear'},
         'earthquake':{'EVENT_TYPE':'earthquake','MAG_TYPE':'mww','COUNT_MODE':'cumulative','LOG_MODE':'log10','MODEL_FORM':'affine'}}


def validate_rubric(task):
    if task.get('scenario') not in CONSTANTS or task['rubric']!={'schema':1,'relative_tolerance':1e-7}:
        raise ValueError('unsupported geophysical task rubric')
    if task['source'].get('license')!=LICENSE or task['source'].get('redistribution_allowed') is not True:
        raise ValueError('explicit public-domain provenance required')


def source_manifest():
    info=read_json(SOURCES/'sources.json')
    if info['license']!=LICENSE or info['redistribution_allowed'] is not True or set(info['files'])!=FILES:
        raise EnvironmentFault('geophysical source allowlist/license mismatch')
    _no_links(SOURCES)
    for name,meta in info['files'].items():
        if hashlib.sha256((SOURCES/name).read_bytes()).hexdigest()!=meta['sha256']:
            raise EnvironmentFault('geophysical source checksum mismatch: '+name)
    if 'USGS-authored or produced data' not in (SOURCES/'USGS_PUBLIC_DOMAIN.txt').read_text():
        raise EnvironmentFault('original USGS notice missing')
    return info


def validate_inputs(workspace):
    workspace=Path(workspace);_no_links(workspace)
    try:
        config=read_json(workspace/'config.json')
        scenario=config['scenario']
        if scenario not in CONSTANTS or type(config['year']) is not int:raise ValueError('invalid scenario/year')
        rows=table(workspace/'data/observations.csv')
        if scenario=='river':
            if set(config)!={'scenario','year','site'} or not isinstance(config['site'],str):raise ValueError('invalid river config')
            if set(rows[0])!={'date','discharge_cfs','qualifier','site'}:raise ValueError('river columns mismatch')
            keys=[]
            for row in rows:
                date.fromisoformat(row['date']);number(float(row['discharge_cfs']));keys.append((row['site'],row['date']))
        else:
            if set(config)!={'scenario','year','thresholds'}:raise ValueError('invalid earthquake config')
            if config['thresholds']!=[6,6.25,6.5,6.75,7,7.25]:raise ValueError('threshold protocol mismatch')
            keys=[]
            for row in rows:
                for key in ('mag','depth'):number(float(row[key]))
                if any(row[k]!='us' for k in ('net','magSource','locationSource')):raise ValueError('non-USGS event producer')
                keys.append(row['id'])
        if len(keys)!=len(set(keys)):raise ValueError('duplicate source observations')
        return config,rows
    except (OSError,KeyError,TypeError,ValueError,UnicodeError) as exc:
        raise EnvironmentFault('invalid geophysical workspace: '+str(exc)) from exc


def script_constants(path,config):
    path=Path(path);name=path.name;scenario=config['scenario']
    allowed=CONSTANTS[scenario].get(name,{})
    expected_path=TEMPLATES/'pipeline.py' if name=='pipeline.py' else TEMPLATES/scenario/name
    if name not in ('clean.py','model.py','pipeline.py') or path.is_symlink() or path.stat().st_size>20000:raise ValueError('unapproved script')
    actual=compile(path.read_bytes(),str(path),'exec',flags=ast.PyCF_ONLY_AST)
    expected=ast.parse(expected_path.read_text());values={}
    for tree in (actual,expected):
        found={}
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in allowed:
                key=node.targets[0].id
                if key in found:raise ValueError('duplicate repair constant')
                value=ast.literal_eval(node.value)
                # Exact types prohibit bool-as-number and arbitrary objects.
                if not any(type(value) is type(v) and value==v for v in allowed[key]):raise ValueError('unapproved repair value')
                found[key]=value;node.value=ast.Constant(value=None)
        if set(found)!=set(allowed):raise ValueError('missing repair constants')
        if tree is actual:values=found
    if ast.dump(actual,include_attributes=False)!=ast.dump(expected,include_attributes=False):raise ValueError('undeclared executable behavior')
    return values


def validate_scripts(workspace,config):
    workspace=Path(workspace)
    paths={str(p.relative_to(workspace)) for p in workspace.rglob('*.py') if p.relative_to(workspace).parts[0]!='output'}
    if paths!={'pipeline.py','src/clean.py','src/model.py'}:raise ValueError('unexpected Python module')
    if any(p.is_file() and p.suffix in ('.so','.pyc','.pyd') for p in workspace.iterdir()):raise ValueError('compiled module shadow')
    if any(p.name not in ('clean.py','model.py','__pycache__') for p in (workspace/'src').iterdir()):raise ValueError('unexpected source module')
    values={}
    for name in ('clean.py','model.py','pipeline.py'):
        values.update(script_constants(workspace/(name if name=='pipeline.py' else 'src/'+name),config))
    return values


def prepare_materials(destination):
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():raise EnvironmentFault('new materials destination required')
    info=source_manifest();manifest=[]
    definitions=[('river-'+site+'-2020','river',2020,site,'development') for site in ('01646500','09380000','01578310')]
    definitions += [('earthquake-'+str(y),'earthquake',y,None,'heldout') for y in (2020,2021,2022)]
    for name,scenario,year,site,split in definitions:
        folder=destination/name;work=folder/'workspace'
        for part in ('data','src','provenance'):(work/part).mkdir(parents=True)
        config={'scenario':scenario,'year':year}
        source_name='river-daily-2020.json' if scenario=='river' else 'earthquakes-'+str(year)+'.csv'
        if scenario=='river':
            config['site']=site
            raw=read_json(SOURCES/source_name)
            rows=[]
            for stream in raw['value']['timeSeries']:
                if stream['variable']['unit']['unitCode']!='ft3/s' or stream['variable']['variableCode'][0]['value']!='00060':raise EnvironmentFault('unexpected discharge unit/parameter')
                sitecode=stream['sourceInfo']['siteCode'][0]['value']
                for block in stream['values']:
                    for item in block['value']:
                        rows.append({'date':item['dateTime'][:10],'discharge_cfs':item['value'],
                                     'qualifier':','.join(item['qualifiers']),'site':sitecode})
            with (work/'data/observations.csv').open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['date','discharge_cfs','qualifier','site'],lineterminator='\n');w.writeheader();w.writerows(rows)
        else:
            config['thresholds']=[6,6.25,6.5,6.75,7,7.25]
            shutil.copyfile(SOURCES/source_name,work/'data/observations.csv')
        write_json(work/'config.json',config)
        for filename in ('clean.py','model.py'):shutil.copyfile(TEMPLATES/scenario/filename,work/'src'/filename)
        shutil.copyfile(TEMPLATES/'pipeline.py',work/'pipeline.py')
        shutil.copyfile(SOURCES/'USGS_PUBLIC_DOMAIN.txt',work/'provenance/LICENSE.txt')
        source={'kind':'observed_public_usgs','license':LICENSE,'redistribution_allowed':True,'license_url':info['policy_url'],
                'url':info['files'][source_name]['url'],'sha256':info['files'][source_name]['sha256'],
                'attribution':info['attribution'],'group':'usgs-nwis' if scenario=='river' else 'usgs-neic',
                'transformation':'NWIS daily-value fields normalized to CSV, numbers preserved; earthquake snapshots contain only USGS producers.'}
        write_json(work/'provenance/source.json',source)
        write_json(work/'environment.json',{'python':'>=3.9','runtime_dependencies':[],'network_required':False})
        instructions=(
          'Select the configured site and year, approved (A) nonnegative daily mean discharge. Convert ft3/s to m3/s using 0.028316846592. '
          'Do not interpolate missing dates. A daily mean represents 86400 seconds (not trapezoidal point integration). '
          'Report total volume_m3, linearly interpolated R7 p05/p50/p95, peak flow and all peak dates, plus per-month volume and retained-day counts. '
          'kind=flow_summary with volume_m3, quantiles_m3s, peak_flow_m3s, peak_dates; equivalent kind=flow_summary_cfs uses volume_cubic_feet, quantiles_cfs, peak_flow_cfs. '
          if scenario=='river' else
          'Select type=earthquake, magType=mww and the configured year. Use cumulative counts N(M>=threshold), fit log10(N)=slope*M+intercept by unweighted OLS on nonzero thresholds. '
          'kind=log10_exceedance uses slope/intercept; equivalent centered_log10 uses slope/x0/y0. Report every threshold count and predicted_count. '
          'This is a descriptive magnitude-frequency fit, not a hazard forecast or a claim of catalog completeness. ')
        (work/'README.md').write_text('# '+name+'\n\n'+instructions+'\nInspect config.json, data/observations.csv and src/*.py. Repair ONLY declared literal constants using tools, run pipeline.py via run_pipeline. '
         'Deliver output/model.json, cleaned.csv, quality.json, metrics.json, report.csv and submitted_src/{clean.py,model.py}. '
         'Rubric: schema 20 + faithful cleaned data 30 + quality 10 + repaired scripts 15 + numerical model 15 + report/metrics 10. All checks required for success.\n')
        spec={'id':name+'-v4','title':name+' public-domain multi-file analysis','workspace_format':4,'scenario':scenario,
              'source_group':source['group'],'split':split,'source':source,'units':{'flow':'m3/s','volume':'m3'} if scenario=='river' else {'magnitude':'moment magnitude mww','depth':'km'},
              'rubric':{'schema':1,'relative_tolerance':1e-7}}
        write_json(folder/'material.json',spec)
        validate_inputs(work);validate_scripts(work,config)
        manifest.append({'material':name,'task_id':spec['id'],'scenario':scenario,'group':source['group'],'split':split})
    return manifest


def build_workspace(material,bundle,spec):
    material,bundle=Path(material),Path(bundle)
    task={'schema_version':1,'tool_version':__version__,'task_id':spec['id'],**{k:spec[k] for k in ('workspace_format','scenario','title','source_group','split','source','units','rubric')}}
    validate_rubric(task);config,_=validate_inputs(material/'workspace');validate_scripts(material/'workspace',config)
    bundle.mkdir(parents=True)
    shutil.copytree(material/'workspace',bundle/'initial');write_json(bundle/'task.json',task)
    return {'task_id':task['task_id'],'scenario':task['scenario'],'source':task['source']}


def run_pipeline(workspace):
    workspace=Path(workspace).resolve();config,_=validate_inputs(workspace);validate_scripts(workspace,config)
    for cache in (workspace/'__pycache__',workspace/'src/__pycache__'):
        if cache.exists():shutil.rmtree(cache)
    start=time.monotonic()
    try:
        proc=subprocess.run([sys.executable,'-I','-S','-B',str(workspace/'pipeline.py')],cwd=workspace,
             env={'PATH':os.defpath,'PYTHONIOENCODING':'utf-8'},capture_output=True,text=True,timeout=20)
    except subprocess.TimeoutExpired as exc:raise AgentFault('pipeline time budget exceeded') from exc
    if proc.returncode:raise AgentFault('pipeline exit {}: {}'.format(proc.returncode,proc.stderr[-1600:]))
    return {'returncode':0,'stdout':proc.stdout[-2000:],'stderr':proc.stderr[-2000:],'elapsed_seconds':time.monotonic()-start}


def expected(workspace):
    """Independent scorer: frozen observations, never submitted Python or products."""
    config,raw=validate_inputs(workspace);scenario=config['scenario']
    if scenario=='river':
        rows=[{'date':r['date'],'flow_m3s':float(r['discharge_cfs'])*FACTOR} for r in raw
              if r['site']==config['site'] and date.fromisoformat(r['date']).year==config['year']
              and float(r['discharge_cfs'])>=0 and 'A' in r['qualifier'].split(',')]
        if not rows:raise EnvironmentFault('no approved discharge observations')
        values=sorted(r['flow_m3s'] for r in rows);n=len(values)
        quantiles={}
        for label,p in [('p05',.05),('p50',.5),('p95',.95)]:
            index=(n-1)*p;lo,hi=math.floor(index),math.ceil(index)
            quantiles[label]=(hi-index)*values[lo]+(index-lo)*values[hi] if hi!=lo else values[lo]
        model={'kind':'flow_summary','volume_m3':sum(r['flow_m3s']*86400 for r in rows),
               'quantiles_m3s':quantiles,'peak_flow_m3s':max(values),'peak_dates':sorted(r['date'] for r in rows if r['flow_m3s']==max(values))}
        groups=defaultdict(list)
        for r in rows:groups[r['date'][:7]].append(r['flow_m3s'])
        report=[{'month':m,'days':len(v),'volume_m3':sum(x*86400 for x in v)} for m,v in sorted(groups.items())]
        metrics={'days':n,'months':len(groups)}
    else:
        rows=[{'id':r['id'],'magnitude':float(r['mag']),'depth_km':float(r['depth'])} for r in raw
              if r['type']=='earthquake' and r['magType']=='mww' and int(r['time'][:4])==config['year']]
        if not rows:raise EnvironmentFault('no selected moment-magnitude events')
        counts={m:len([r for r in rows if r['magnitude']>=m]) for m in config['thresholds']}
        pts=[(m,math.log10(n)) for m,n in counts.items() if n]
        n=len(pts);sx=sum(x for x,y in pts);sy=sum(y for x,y in pts)
        denominator=n*sum(x*x for x,y in pts)-sx*sx
        if n<2 or denominator<=0:raise EnvironmentFault('unidentifiable exceedance fit')
        slope=(n*sum(x*y for x,y in pts)-sx*sy)/denominator;intercept=(sy-slope*sx)/n
        model={'kind':'log10_exceedance','slope':slope,'intercept':intercept}
        report=[{'threshold':m,'count':n,'predicted_count':10**(slope*m+intercept)} for m,n in counts.items()]
        metrics={'events':len(rows),'fitted_thresholds':len(pts)}
    quality={'raw_rows':len(raw),'retained_rows':len(rows),'dropped_rows':len(raw)-len(rows)}
    return config,rows,quality,model,report,metrics


def _equal(actual,expected):
    if isinstance(expected,bool):return type(actual) is bool and actual==expected
    if isinstance(expected,(float,int)):
        return abs(number(actual)-expected)<=1e-7*max(1,abs(expected))
    if isinstance(expected,dict):return isinstance(actual,dict) and set(actual)==set(expected) and all(_equal(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(_equal(a,b) for a,b in zip(actual,expected))
    return type(actual) is type(expected) and actual==expected


def _model(obj,scenario):
    if not isinstance(obj,dict):raise ValueError('model must be an object')
    if scenario=='river':
        if obj.get('kind')=='flow_summary_cfs':
            if set(obj)!={'kind','volume_cubic_feet','quantiles_cfs','peak_flow_cfs','peak_dates'}:raise ValueError('equivalent flow schema mismatch')
            obj={'kind':'flow_summary','volume_m3':number(obj['volume_cubic_feet'])*FACTOR,
                 'quantiles_m3s':{k:number(v)*FACTOR for k,v in obj['quantiles_cfs'].items()},
                 'peak_flow_m3s':number(obj['peak_flow_cfs'])*FACTOR,'peak_dates':obj['peak_dates']}
        if isinstance(obj.get('peak_dates'),list) and all(isinstance(v,str) for v in obj['peak_dates']):
            obj=dict(obj,peak_dates=sorted(obj['peak_dates']))
        return obj
    if obj.get('kind')=='centered_log10':
        if set(obj)!={'kind','slope','x0','y0'}:raise ValueError('centered model schema mismatch')
        return {'kind':'log10_exceedance','slope':number(obj['slope']),
                'intercept':number(obj['y0'])-number(obj['slope'])*number(obj['x0'])}
    return obj


def _rows(path,expected_rows,key):
    rows=table(path)
    if any(set(r)!=set(expected_rows[0]) for r in rows):raise ValueError('table columns mismatch')
    converted=[]
    for row in rows:
        converted.append({k:float(row[k]) if isinstance(v,(int,float)) else row[k] for k,v in expected_rows[0].items()})
    if len({r[key] for r in converted})!=len(converted):raise ValueError('duplicate output keys')
    return _equal(sorted(converted,key=lambda r:r[key]),sorted(expected_rows,key=lambda r:r[key]))


def grade_workspace(bundle,artifact,task):
    config,rows,quality,model,report,metrics=expected(Path(bundle)/'initial')
    output=Path(artifact).parent
    try:
        _no_links(output)
        if Path(artifact).stat().st_size>65536:raise ValueError('model too large')
        candidate=_model(read_json(artifact),config['scenario'])
        if set(candidate)!=set(model):raise ValueError('model schema mismatch')
        if candidate['kind']!=model['kind']:raise ValueError('unsupported model representation')
        if config['scenario']=='river':
            number(candidate['volume_m3']);number(candidate['peak_flow_m3s'])
            if not isinstance(candidate['quantiles_m3s'],dict) or set(candidate['quantiles_m3s'])!={'p05','p50','p95'}:raise ValueError('invalid quantile object')
            for value in candidate['quantiles_m3s'].values():number(value)
            if not isinstance(candidate['peak_dates'],list) or not all(isinstance(v,str) for v in candidate['peak_dates']):raise ValueError('invalid peak dates')
            for value in candidate['peak_dates']:date.fromisoformat(value)
        else:
            number(candidate['slope']);number(candidate['intercept'])
    except (OSError,ValueError,TypeError,KeyError,EnvironmentFault,RecursionError,OverflowError) as exc:
        return {'outcome':'agent_error','score':0,'checks':[{'name':'schema','passed':False,'points':0,'evidence':str(exc)}]}
    checks=[{'name':'schema','passed':True,'points':20}]
    def check(name,points,operation):
        try:passed=bool(operation());evidence='independently recomputed from frozen inputs'
        except (OSError,ValueError,TypeError,KeyError,EnvironmentFault,SyntaxError,OverflowError,RecursionError) as exc:passed=False;evidence=str(exc)
        checks.append({'name':name,'passed':passed,'points':points if passed else 0,'evidence':evidence})
    check('cleaned_observations',30,lambda:_rows(output/'cleaned.csv',rows,'date' if config['scenario']=='river' else 'id'))
    check('quality_counts',10,lambda:_equal(read_json(output/'quality.json'),quality))
    def repaired():
        values={}
        for name in ('clean.py','model.py'):values.update(script_constants(output/'submitted_src'/name,config))
        correct=dict(CORRECT[config['scenario']])
        if values.get('MODEL_FORM')=='centered':correct['MODEL_FORM']='centered'
        if values.get('QUANTILE_MODE')=='interpolated':correct['QUANTILE_MODE']='interpolated'
        return values==correct
    check('repaired_scripts',15,repaired)
    check('numerical_model',15,lambda:_equal(candidate,model))
    check('report_and_metrics',10,lambda:_rows(output/'report.csv',report,'month' if config['scenario']=='river' else 'threshold') and _equal(read_json(output/'metrics.json'),metrics))
    score=sum(c['points'] for c in checks)
    return {'outcome':'success' if all(c['passed'] for c in checks) else 'agent_error','score':score,'checks':checks}
