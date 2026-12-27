"""Nine-task, three-scenario offline demonstration and isolated reproduction."""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from . import __version__
from .core import EnvironmentFault, build, grade, read_json, reset, write_json
from .dataflow_pipeline import prepare as dataflow_prepare
from .ecology import prepare_materials as ecology_materials
from .ecology_tools import EcologyPolicy
from .geophysical import CONSTANTS, CORRECT, FACTOR, prepare_materials as physical_materials, run_pipeline
from .geophysical_tools import GeophysicalTools, GeophysicalPolicy
from .harness import run_harness
from .v03 import calibration as ecology_calibration


def prepare_materials(destination):
    destination=Path(destination)
    if destination.exists():raise EnvironmentFault('new v04 materials directory required')
    eco=ecology_materials(destination/'ecology');geo=physical_materials(destination/'geophysical')
    manifest=[{**r,'scenario':'ecology','material_path':'ecology/'+r['material']} for r in eco]
    manifest +=[{**r,'material_path':'geophysical/'+r['material']} for r in geo]
    write_json(destination/'manifest.json',{'grouping':'upstream observing project, never per-row random split','tasks':manifest})
    return manifest


def repair(workspace,mode='correct'):
    config=read_json(Path(workspace)/'config.json');tools=GeophysicalTools(workspace)
    values=dict(CORRECT[config['scenario']])
    if mode=='equivalent':values['QUANTILE_MODE' if config['scenario']=='river' else 'MODEL_FORM']='interpolated' if config['scenario']=='river' else 'centered'
    for filename,constants in CONSTANTS[config['scenario']].items():
        for name,allowed in constants.items():
            if mode=='wrong_model' and name in ('DAY_SECONDS','LOG_MODE'):continue
            tools.call('replace_text',{'path':'src/'+filename,'old':name+' = '+repr(allowed[0]),'new':name+' = '+repr(values[name])})
    return run_pipeline(workspace)


def calibration(bundle,destination):
    destination=Path(destination)
    if destination.exists():raise EnvironmentFault('new calibration directory required')
    baseline=destination/'reference-workspace';reset(bundle,baseline);repair(baseline)
    scenario=read_json(baseline/'config.json')['scenario']
    cases=['correct','equivalent','reordered_cleaning','wrong_model','wrong_units','forged_quality',
           'missing_report','duplicate_cleaned','forged_metrics','unrepaired_code','nonfinite_model','lookup_model']
    results=[]
    for case in cases:
        work=destination/case;output=work/'output'
        if case in ('equivalent','wrong_model'):
            reset(bundle,work);repair(work,case)
        else:shutil.copytree(baseline/'output',output)
        model=read_json(output/'model.json')
        if case=='equivalent' and scenario=='river':
            model={'kind':'flow_summary_cfs','volume_cubic_feet':model['volume_m3']/FACTOR,
                'quantiles_cfs':{k:v/FACTOR for k,v in model['quantiles_m3s'].items()},
                'peak_flow_cfs':model['peak_flow_m3s']/FACTOR,'peak_dates':model['peak_dates']}
            write_json(output/'model.json',model)
        elif case=='reordered_cleaning':
            lines=(output/'cleaned.csv').read_text().splitlines();(output/'cleaned.csv').write_text('\n'.join(lines[:1]+lines[:0:-1])+'\n')
        elif case=='wrong_units':
            key='volume_m3' if scenario=='river' else 'slope';model[key]*=1000;write_json(output/'model.json',model)
        elif case=='forged_quality':
            quality=read_json(output/'quality.json');quality['retained_rows']=True;write_json(output/'quality.json',quality)
        elif case=='missing_report':(output/'report.csv').unlink()
        elif case=='duplicate_cleaned':
            p=output/'cleaned.csv';p.write_text(p.read_text()+p.read_text().splitlines()[1]+'\n')
        elif case=='forged_metrics':write_json(output/'metrics.json',{'all':'looks good'})
        elif case=='unrepaired_code':shutil.copyfile(Path(bundle)/'initial/src/clean.py',output/'submitted_src/clean.py')
        elif case=='nonfinite_model':(output/'model.json').write_text('{"kind":"flow_summary","volume_m3":NaN}')
        elif case=='lookup_model':write_json(output/'model.json',{'kind':'lookup','values':[]})
        actual=grade(bundle,output/'model.json');expected='success' if case in ('correct','equivalent','reordered_cleaning') else 'agent_error'
        write_json(work/'grade.json',actual)
        results.append({'case':case,'expected':expected,'actual':actual,'matched':actual['outcome']==expected})
    result={'cases':len(results),'matched':sum(r['matched'] for r in results),'results':results,'origin':'controlled calibration, not model runs'}
    write_json(destination/'summary.json',result)
    return result


def demo(destination):
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():raise EnvironmentFault('new v04 result directory required')
    manifest=prepare_materials(destination/'materials');runs=[];calibrations={}
    for item in manifest:
        name=item['material'];bundle=destination/'tasks'/name;work=destination/'workspaces'/name
        build(destination/'materials'/item['material_path'],bundle);reset(bundle,work)
        initial={str(p.relative_to(work)):p.read_bytes() for p in work.rglob('*') if p.is_file()}
        for mode in ('correct','equivalent','recover_tool_error','wrong_model','path_escape'):
            reset(bundle,work);reset(bundle,work)
            if initial!={str(p.relative_to(work)):p.read_bytes() for p in work.rglob('*') if p.is_file()}:raise EnvironmentFault('reset not fully idempotent')
            policy=EcologyPolicy(mode) if item['scenario']=='ecology' else GeophysicalPolicy(mode)
            result=run_harness(bundle,work,destination/'runs',policy)
            expected='agent_error' if mode in ('wrong_model','path_escape') else 'success'
            if result['result']['outcome']!=expected:raise EnvironmentFault('unexpected controlled outcome: '+name+'/'+mode)
            result['controlled_mode']=mode;runs.append(result)
        cal=(ecology_calibration if item['scenario']=='ecology' else calibration)(bundle,destination/'calibration'/name)
        if cal['matched']!=cal['cases']:raise EnvironmentFault('scorer calibration mismatch: '+name)
        calibrations[name]={'cases':cal['cases'],'matched':cal['matched']}
    exported=dataflow_prepare(destination/'runs',destination/'dataflow')
    result={'version':__version__,'source_manifest':manifest,'runs':runs,'calibration':calibrations,
            'dataflow_export':exported,'llm_runs':0,'note':'new v04 execution is entirely scripted; older genuine v031 baselines are separate'}
    write_json(destination/'summary.json',result)
    return result


def reproduce_clean(destination):
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():raise EnvironmentFault('new clean directory required')
    destination.mkdir(parents=True);code=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='w2b-v04-clean-') as tmp:
        root=Path(tmp)
        for source in ('w2b','materials/open','materials/geophysical'):
            shutil.copytree(code/source,root/source,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        launcher='import sys,runpy;sys.path.insert(0,'+repr(str(root))+');sys.argv=["w2b","v04-demo",'+repr(str(root/'results'))+'];runpy.run_module("w2b",run_name="__main__")'
        proc=subprocess.run([sys.executable,'-I','-S','-c',launcher],cwd=root,capture_output=True,text=True,timeout=180)
        (destination/'stdout.txt').write_text(proc.stdout);(destination/'stderr.txt').write_text(proc.stderr)
        if proc.returncode:raise EnvironmentFault('v04 clean reproduction failed: '+proc.stderr[-1500:])
        shutil.copytree(root/'results',destination/'results')
        nist=any(root.rglob('source.dat')) or (root/'materials/nist').exists()
    summary=read_json(destination/'results/summary.json')
    report={'version':__version__,'python':sys.version.split()[0],'tasks':len(summary['source_manifest']),
        'scenarios':sorted({r['scenario'] for r in summary['source_manifest']}),'runs':len(summary['runs']),
        'calibration':summary['calibration'],'llm_runs':0,'nist_sources_present':nist,
        'isolated_interpreter':True,'site_packages_disabled':True,'scope':'same executor isolated-directory self-check'}
    write_json(destination/'reproduction.json',report)
    return report
