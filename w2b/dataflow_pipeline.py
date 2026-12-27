"""Verified archives -> DataFlow records -> conservative training candidate filter."""
import json
import math
from pathlib import Path
from .core import EnvironmentFault, decode_json, write_json
from .dataflow_export import export_dataflow, open_in_dataflow

REQUIRED={'raw_content','messages','task_id','run_id','source_group','split','source',
          'execution_role','model_id','outcome','score','verified_success','training_eligible','token_usage','checks'}


def validate_record(row):
    if not isinstance(row,dict) or not REQUIRED<=set(row):raise ValueError('trajectory columns missing')
    if not isinstance(row['raw_content'],str) or not isinstance(row['messages'],list):raise ValueError('invalid conversation record')
    raw=decode_json(row['raw_content'])
    if raw.get('messages')!=row['messages']:raise ValueError('text/conversation mismatch')
    if row['split'] not in ('development','heldout','unspecified'):raise ValueError('invalid split')
    if row['outcome'] not in ('success','agent_error','environment_error','scoring_fault'):raise ValueError('invalid outcome')
    if type(row['verified_success']) is not bool or row['verified_success']!=(row['outcome']=='success'):raise ValueError('success label mismatch')
    eligible=(row['verified_success'] and row['execution_role']=='agent' and row['split']=='development'
              and row['source'].get('redistribution_allowed',True))
    if type(row['training_eligible']) is not bool or row['training_eligible']!=bool(eligible):raise ValueError('training eligibility mismatch')
    if eligible and (not isinstance(row['model_id'],str) or not row['model_id']):raise ValueError('missing declared agent model')
    if row['token_usage'] is not None and (type(row['token_usage']) is not int or row['token_usage']<0):raise ValueError('invalid token measurement')
    return row


class VerifiedTrajectoryFilter:
    """Original deterministic operator using DataFlow's storage read/write contract.

    Call operator.run(storage.step()); official package integration is optional.
    Verification of archives occurs upstream in prepare, not by trusting a JSON flag.
    """
    def get_desc(self):
        return 'Validate trajectory columns and retain verified development Agent successes.'
    def run(self,storage,input_key='raw_content'):
        if input_key!='raw_content':raise ValueError('this operator expects the verified raw_content column')
        frame=storage.read(output_type='dataframe')
        rows=frame.to_dict(orient='records')
        if not rows:
            storage.write(frame.copy())
            return ['raw_content','messages','training_eligible']
        for row in rows:
            # Pandas promotes nullable integer columns to float; preserve null
            # measurement semantics rather than inventing zero usage.
            usage=row.get('token_usage')
            if isinstance(usage,float):
                if math.isnan(usage):row['token_usage']=None
                elif math.isfinite(usage) and usage.is_integer():row['token_usage']=int(usage)
            validate_record(row)
        selected=frame.loc[[row['training_eligible'] for row in rows]].copy()
        selected=selected.astype({'token_usage':'Int64'})
        storage.write(selected)
        return ['raw_content','messages','training_eligible']


def prepare(run_root,destination,official=False):
    destination=Path(destination)
    if destination.exists():raise EnvironmentFault('new DataFlow pipeline destination required')
    # Source archives are verified before any candidate selection/output.
    summary=export_dataflow(run_root,destination/'verified')
    rows=[validate_record(decode_json(line)) for line in (destination/'verified/records.jsonl').read_text().splitlines()]
    selected=[r for r in rows if r['training_eligible']]
    with (destination/'training_candidates.jsonl').open('x') as stream:
        for row in selected:
            stream.write(json.dumps({'messages':row['messages'],'raw_content':row['raw_content'],
              'metadata':{k:row[k] for k in ('task_id','run_id','source_group','split','source','model_id','token_usage')}},ensure_ascii=False,allow_nan=False)+'\n')
    actual=False
    if official:
        try:
            from dataflow.utils.storage import FileStorage
        except ImportError as exc:
            write_json(destination/'integration.json',{'official_filestorage':False,'reason':'optional official dependency unavailable','records':len(rows)})
            raise EnvironmentFault('official DataFlow is unavailable; verified exports preserved, no integration success claimed') from exc
        storage=FileStorage(first_entry_file_name=str(destination/'verified/records.jsonl'),cache_path=str(destination/'official-cache'),
                            file_name_prefix='verified_agent',cache_type='jsonl')
        VerifiedTrajectoryFilter().run(storage.step())
        actual=True
    report={**summary,'training_candidates':len(selected),'official_filestorage':actual,
            'implementation':'original deterministic validation/filter; no LLM or synthetic augmentation',
            'official_full_pipeline':False}
    write_json(destination/'integration.json',report)
    return report
