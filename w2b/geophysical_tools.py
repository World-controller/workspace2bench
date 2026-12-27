"""Bounded tools and honestly labeled policies for geophysical workspaces."""
import json
from .core import AgentFault, EnvironmentFault, decode_json, read_json
from .ecology_tools import EcologyTools, TOOL_SCHEMAS
from .harness import PolicyViolation
from .geophysical import CONSTANTS, CORRECT, run_pipeline, script_constants, validate_inputs, validate_scripts


class GeophysicalTools(EcologyTools):
    def call(self,name,arguments):
        if name not in ('replace_text','run_pipeline'):
            return super().call(name,arguments)
        required={'path','old','new'} if name=='replace_text' else set()
        if not isinstance(arguments,dict) or set(arguments)!=required:raise AgentFault('unexpected/missing tool arguments')
        try:
            config,_=validate_inputs(self.workspace)
            if name=='run_pipeline':
                try:validate_scripts(self.workspace,config)
                except (ValueError,TypeError,SyntaxError,KeyError) as exc:raise PolicyViolation('unapproved source execution refused') from exc
                return run_pipeline(self.workspace)
            value=arguments['path'];path=self.path(value)
            if value not in ('src/clean.py','src/model.py'):raise PolicyViolation('only two declared scripts are repairable')
            old,new=arguments['old'],arguments['new']
            if not isinstance(old,str) or not old or not isinstance(new,str) or len(new.encode())>20000:raise AgentFault('invalid source replacement')
            before=path.read_text()
            if before.count(old)!=1:raise AgentFault('old text must occur once')
            path.write_text(before.replace(old,new,1))
            try:script_constants(path,config)
            except (ValueError,TypeError,SyntaxError,KeyError) as exc:
                path.write_text(before);raise PolicyViolation('undeclared executable behavior refused') from exc
            return {'path':value,'replacements':1}
        except (OSError,UnicodeError,EnvironmentFault,ValueError,TypeError,KeyError) as exc:raise AgentFault(str(exc)) from exc


class GeophysicalPolicy:
    role,kind,model_id='scripted_baseline','scripted_policy',None
    def __init__(self,mode='correct'):
        if mode not in ('correct','equivalent','wrong_model','recover_tool_error','path_escape','unrepaired'):raise ValueError('unknown controlled mode')
        self.mode,self.step=mode,0
    def complete(self,messages,tools):
        observations=[decode_json(m['content']) for m in messages if m['role']=='tool']
        config=next((v['value'] for v in observations if v.get('ok') and isinstance(v.get('value'),dict) and 'scenario' in v['value']),None)
        actions=[('read_json',{'path':'config.json'}),('read_table',{'path':'data/observations.csv'}),
                 ('read_text',{'path':'src/clean.py'}),('read_text',{'path':'src/model.py'})]
        if config and self.mode!='unrepaired':
            correct=dict(CORRECT[config['scenario']])
            if self.mode=='equivalent':
                correct['QUANTILE_MODE' if config['scenario']=='river' else 'MODEL_FORM']='interpolated' if config['scenario']=='river' else 'centered'
            for filename,constants in CONSTANTS[config['scenario']].items():
                for key,values in constants.items():
                    if self.mode=='wrong_model' and key in ('DAY_SECONDS','LOG_MODE'):continue
                    actions.append(('replace_text',{'path':'src/'+filename,'old':key+' = '+repr(values[0]),'new':key+' = '+repr(correct[key])}))
        actions.append(('run_pipeline',{}))
        if self.mode=='recover_tool_error':actions.insert(0,('read_text',{'path':'data/missing-observation-file.csv'}))
        if self.mode=='path_escape':actions.insert(0,('read_text',{'path':'../task.json'}))
        index=self.step;self.step+=1
        if index>=len(actions):return {'message':{'role':'assistant','content':'Controlled scientific workflow finished.'},'usage':None}
        name,arguments=actions[index]
        return {'message':{'role':'assistant','content':None,'tool_calls':[{'id':'geophysical-'+str(index),'type':'function',
                'function':{'name':name,'arguments':json.dumps(arguments)}}]},'usage':None}
