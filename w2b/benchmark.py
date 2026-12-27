"""Bounded repeated evaluation with complete coverage, failures and usage accounting."""
import math
import time
from pathlib import Path
from urllib.parse import urlparse
from .core import EnvironmentFault, load_task, read_json, reset, verify_archive, write_json
from .dataflow_export import export_dataflow
from .ecology_tools import EcologyPolicy
from .geophysical_tools import GeophysicalPolicy
from .harness import run_harness
from .llm import backend


def evaluate(plan_path,destination,allow_network=False):
    plan_path=Path(plan_path).resolve();plan=read_json(plan_path)
    if set(plan)!={'tasks','providers','repeats','max_turns','max_tool_calls'}:raise ValueError('unexpected benchmark plan fields')
    if any(type(plan[k]) is not int or plan[k]<1 for k in ('repeats','max_turns','max_tool_calls')):raise ValueError('positive exact integer budgets required')
    if plan['repeats']>2 or plan['max_turns']>20 or plan['max_tool_calls']>48:raise ValueError('benchmark exceeds conservative default caps')
    if not plan['tasks'] or not plan['providers']:raise ValueError('nonempty task/provider lists required')
    ids=[p.get('id') for p in plan['providers']]
    if any(not isinstance(v,str) or not v or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in v) for v in ids) or len(ids)!=len(set(ids)):raise ValueError('unique safe provider IDs required')
    for provider in plan['providers']:
        if provider.get('kind')=='controlled':
            if set(provider)!={'id','kind','mode'}:raise ValueError('controlled provider fields invalid')
            EcologyPolicy(provider['mode']);GeophysicalPolicy(provider['mode'])
        elif provider.get('kind') in ('modelscope','openai'):
            if not allow_network:raise EnvironmentFault('network/LLM execution disabled; explicit --allow-network required')
            if not {'id','kind','model'}<=set(provider) or not set(provider)<={'id','kind','model','base_url','api_key_env','max_completion_tokens','reasoning_effort'}:raise ValueError('remote provider fields invalid')
            url=provider.get('base_url')
            if url:
                u=urlparse(url)
                if u.username or u.password or u.query or u.fragment or not u.hostname:raise ValueError('clean base URL required')
                if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):raise ValueError('TLS required for remote model endpoints')
        else:raise ValueError('unrecognized provider kind')
    tasks=[(plan_path.parent/name).resolve() for name in plan['tasks']]
    loaded=[load_task(task) for task in tasks]
    if len({t['task_id'] for t in loaded})!=len(loaded):raise ValueError('duplicate benchmark task IDs')
    destination=Path(destination)
    if destination.exists():raise EnvironmentFault('new benchmark destination required')
    destination.mkdir(parents=True)
    (destination/'runs').mkdir()
    # No original config, headers, endpoint credentials or environment values are persisted.
    manifest={'task_ids':[t['task_id'] for t in loaded],'limits':{k:plan[k] for k in ('repeats','max_turns','max_tool_calls')},
              'providers':[{'id':p['id'],'kind':p['kind'],'model':p.get('model'),'mode':p.get('mode')} for p in plan['providers']],
              'attempts':[]}
    write_json(destination/'plan.json',manifest)
    for provider in plan['providers']:
        for task,definition in zip(tasks,loaded):
            for repeat in range(plan['repeats']):
                work=destination/'workspaces'/provider['id']/definition['task_id']/str(repeat)
                reset(task,work)
                if provider['kind']=='controlled':
                    client=(GeophysicalPolicy if definition.get('workspace_format')==4 else EcologyPolicy)(provider['mode'])
                else:
                    started=time.monotonic()
                    try:
                        client=backend(provider['kind'],provider['model'],provider.get('base_url'),provider.get('api_key_env'))
                        from .harness import OpenAICompatible
                        client=OpenAICompatible(client.endpoint,client.model_id,client.api_key,client.timeout,
                                 provider.get('max_completion_tokens',2048),provider.get('reasoning_effort'))
                    except EnvironmentFault:
                        manifest['attempts'].append({'provider':provider['id'],'repeat':repeat,'task_id':definition['task_id'],
                            'run_id':None,'outcome':'environment_error','score':None,'token_usage':None,
                            'elapsed_seconds':time.monotonic()-started,'failure_phase':'provider_setup',
                            'normal_model_responses':0,'remote_request_attempts':0})
                        write_json(destination/'plan.json',manifest)
                        continue
                result=run_harness(task,work,destination/'runs',client,plan['max_turns'],plan['max_tool_calls'])
                _,events=verify_archive(Path(result['archive']))
                manifest['attempts'].append({'provider':provider['id'],'repeat':repeat,'task_id':definition['task_id'],
                    'run_id':result['run_id'],'outcome':result['result']['outcome'],'score':result['result']['score'],
                    'token_usage':result['token_usage'],'elapsed_seconds':result['elapsed_seconds'],
                    'normal_model_responses':sum(e['event']=='model_result' for e in events) if provider['kind']!='controlled' else 0,
                    'remote_request_attempts':result['model_calls'] if provider['kind']!='controlled' else 0})
                write_json(destination/'plan.json',manifest)
    comparison=[]
    for provider in plan['providers']:
        attempts=[r for r in manifest['attempts'] if r['provider']==provider['id']]
        successes=sum(r['outcome']=='success' for r in attempts)
        comparison.append({'provider':provider['id'],'kind':provider['kind'],'model':provider.get('model'),
             'expected_attempts':len(tasks)*plan['repeats'],'attempts':len(attempts),'successes':successes,
             'task_coverage':len({r['task_id'] for r in attempts}),'pass_rate':successes/len(attempts),
             'outcomes':{o:sum(r['outcome']==o for r in attempts) for o in sorted({r['outcome'] for r in attempts})},
             'reported_tokens':sum(r['token_usage'] for r in attempts if r['token_usage'] is not None),
             'unknown_usage_attempts':sum(r['token_usage'] is None for r in attempts),
             'harness_seconds':math.fsum(r['elapsed_seconds'] for r in attempts)})
    data=export_dataflow(destination/'runs',destination/'dataflow')
    summary={'comparison':comparison,'dataflow':data,
             'real_llm_attempts':sum(r['normal_model_responses']>0 for r in manifest['attempts']),
             'remote_request_attempts':sum(r['remote_request_attempts'] for r in manifest['attempts']),
             'controlled_results_are_not_model_comparison':all(p['kind']=='controlled' for p in plan['providers']),
             'comparison_scope':'same tasks and declared budgets; API latency/hidden compute are not equalized'}
    write_json(destination/'summary.json',summary)
    return summary
