import copy
import csv
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from w2b.core import EnvironmentFault, build, grade, read_json, reset, verify_archive, write_json
from w2b.geophysical import SOURCES, FACTOR, expected, prepare_materials, source_manifest, validate_inputs
from w2b.geophysical_tools import GeophysicalTools, GeophysicalPolicy
from w2b.harness import PolicyViolation, run_harness
from w2b.v04 import calibration, repair
from w2b.benchmark import evaluate
from w2b.dataflow_pipeline import prepare as dataflow_prepare, validate_record, VerifiedTrajectoryFilter


@unittest.skipUnless((SOURCES/'sources.json').is_file(),'optional v04 source snapshot omitted from legacy package')
class V04Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.shared_root=Path(cls.shared.name)
        cls.manifest=prepare_materials(cls.shared_root/'materials')
        cls.bundles={}
        for row in cls.manifest:
            bundle=cls.shared_root/'tasks'/row['material'];build(cls.shared_root/'materials'/row['material'],bundle)
            cls.bundles[row['material']]=bundle
    @classmethod
    def tearDownClass(cls):cls.shared.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.bundle=self.bundles['river-01646500-2020'];self.work=self.root/'workspace';reset(self.bundle,self.work)
    def tearDown(self):self.temp.cleanup()
    def test_original_policy_and_all_source_checksums(self):
        info=source_manifest();self.assertTrue(info['redistribution_allowed'])
        self.assertEqual(len(info['files']),5)
        self.assertIn('USGS-authored or produced data',(SOURCES/'USGS_PUBLIC_DOMAIN.txt').read_text())
    def test_all_six_new_materials_and_equivalent_solutions(self):
        self.assertEqual(len(self.manifest),6)
        for row in self.manifest:
            with self.subTest(task=row['material']):
                bundle=self.bundles[row['material']];work=self.root/row['material'];reset(bundle,work);repair(work,'equivalent')
                self.assertEqual(grade(bundle,work/'output/model.json')['score'],100)
    def test_reset_recreates_entire_workspace(self):
        initial={str(p.relative_to(self.work)):p.read_bytes() for p in self.work.rglob('*') if p.is_file()}
        repair(self.work);(self.work/'rogue.txt').write_text('leftover');reset(self.bundle,self.work);reset(self.bundle,self.work)
        self.assertEqual(initial,{str(p.relative_to(self.work)):p.read_bytes() for p in self.work.rglob('*') if p.is_file()})
    def test_every_new_material_calibration(self):
        for row in self.manifest:
            with self.subTest(task=row['material']):
                r=calibration(self.bundles[row['material']],self.root/'calibration'/row['material'])
                self.assertEqual((r['cases'],r['matched']),(12,12))
    def test_true_tool_error_recovery_and_policy_rejection(self):
        for mode,outcome in [('recover_tool_error','success'),('path_escape','agent_error'),('wrong_model','agent_error')]:
            with self.subTest(mode=mode):
                reset(self.bundle,self.work)
                r=run_harness(self.bundle,self.work,self.root/'runs',GeophysicalPolicy(mode))
                meta,events=verify_archive(Path(r['archive']))
                self.assertEqual(meta['result']['outcome'],outcome)
                self.assertTrue(any(e['event']=='tool_result' and not e['result']['ok'] for e in events) if mode!='wrong_model' else True)
    def test_no_arbitrary_python_import_or_encoded_payload_executes(self):
        tools=GeophysicalTools(self.work);p=self.work/'src/clean.py';before=p.read_bytes()
        with self.assertRaises(PolicyViolation):tools.call('replace_text',{'path':'src/clean.py','old':'APPROVED_ONLY = False','new':'APPROVED_ONLY = True\nimport os'})
        self.assertEqual(p.read_bytes(),before)
        (self.work/'src/__init__.py').write_text('raise Exception("must not execute")')
        with self.assertRaises(PolicyViolation):tools.call('run_pipeline',{})
        self.assertFalse((self.work/'output').exists())
    def test_boolean_numeric_repair_is_refused(self):
        with self.assertRaises(PolicyViolation):GeophysicalTools(self.work).call('replace_text',{'path':'src/clean.py','old':'FLOW_FACTOR = 1.0','new':'FLOW_FACTOR = True'})
    def test_artifact_symlink_rejected(self):
        repair(self.work);p=self.work/'output/quality.json';p.unlink();p.symlink_to(self.work/'config.json')
        self.assertEqual(grade(self.bundle,self.work/'output/model.json')['score'],0)
    def test_missing_or_duplicate_input_is_environment_fault(self):
        p=self.work/'data/observations.csv';text=p.read_text();p.write_text(text+text.splitlines()[1]+'\n')
        with self.assertRaises(EnvironmentFault):validate_inputs(self.work)
        p.unlink()
        with self.assertRaises(EnvironmentFault):validate_inputs(self.work)
    def test_same_source_group_cannot_cross_split(self):
        groups={}
        for row in self.manifest:groups.setdefault(row['group'],set()).add(row['split'])
        self.assertEqual({k:len(v) for k,v in groups.items()},{'usgs-nwis':1,'usgs-neic':1})
    def test_frozen_observations_determine_grade(self):
        repair(self.work)
        model=read_json(self.work/'output/model.json');model['volume_m3']+=100000000
        write_json(self.work/'output/model.json',model)
        self.assertEqual(grade(self.bundle,self.work/'output/model.json')['outcome'],'agent_error')
    def test_invalid_numeric_model_schema_does_not_earn_schema_credit(self):
        repair(self.work);p=self.work/'output/model.json';obj=read_json(p);obj['volume_m3']='pretend number';write_json(p,obj)
        self.assertEqual(grade(self.bundle,p)['score'],0)
    def test_deeply_nested_json_is_agent_failure_not_grader_crash(self):
        repair(self.work);p=self.work/'output/model.json';p.write_text('['*1400+'0'+']'*1400)
        self.assertEqual(grade(self.bundle,p)['outcome'],'agent_error')
    def test_river_approved_leap_year_daily_means(self):
        config,rows,quality,model,report,metrics=expected(self.bundle/'initial')
        self.assertEqual(len(rows),366);self.assertEqual(metrics['months'],12)
        self.assertEqual(next(r for r in report if r['month']=='2020-02')['days'],29)
        self.assertAlmostEqual(sum(r['volume_m3'] for r in report),model['volume_m3'],delta=.01)
    def test_independent_small_river_golden(self):
        config={'scenario':'river','site':'test','year':2020}
        raw=[{'site':'test','date':'2020-01-0'+str(i+1),'discharge_cfs':str(v),'qualifier':q}
             for i,(v,q) in enumerate([(0,'A'),(10,'A'),(20,'P'),(-1,'A'),(30,'A')])]
        with patch('w2b.geophysical.validate_inputs',return_value=(config,raw)):
            _,rows,quality,model,report,metrics=expected(self.work)
        self.assertEqual(len(rows),3)
        self.assertAlmostEqual(model['volume_m3'],40*FACTOR*86400)
        self.assertAlmostEqual(model['quantiles_m3s']['p50'],10*FACTOR)
        self.assertAlmostEqual(model['quantiles_m3s']['p05'],FACTOR)
        self.assertAlmostEqual(model['quantiles_m3s']['p95'],28*FACTOR)
    def test_earthquake_source_producer_and_cumulative_invariants(self):
        for name,bundle in self.bundles.items():
            if not name.startswith('earthquake'):continue
            config,rows,quality,model,report,metrics=expected(bundle/'initial')
            self.assertTrue(all(r['count']>=report[i+1]['count'] for i,r in enumerate(report[:-1])))
            self.assertLess(model['slope'],0);self.assertGreater(len(rows),20)
    def test_dataflow_verified_pipeline_and_false_label_detection(self):
        run_harness(self.bundle,self.work,self.root/'runs',GeophysicalPolicy())
        result=dataflow_prepare(self.root/'runs',self.root/'pipeline')
        self.assertEqual((result['records'],result['training_candidates']),(1,0))
        row=json.loads((self.root/'pipeline/verified/records.jsonl').read_text())
        row['training_eligible']=True
        with self.assertRaises(ValueError):validate_record(row)
    def test_operator_uses_step_read_write_contract(self):
        run_harness(self.bundle,self.work,self.root/'runs',GeophysicalPolicy())
        dataflow_prepare(self.root/'runs',self.root/'pipeline')
        row=json.loads((self.root/'pipeline/verified/records.jsonl').read_text())
        # Minimal in-memory contract double, not the official package.
        class Frame:
            def __init__(self,rows):self.rows=rows;self.loc=self
            def to_dict(self,orient):return self.rows
            def __getitem__(self,mask):return Frame([r for r,keep in zip(self.rows,mask) if keep])
            def copy(self):return Frame(self.rows[:])
            def astype(self,dtypes):return self
        class Storage:
            def read(self,output_type):return Frame([row])
            def write(self,frame):self.output=frame.rows
        storage=Storage();VerifiedTrajectoryFilter().run(storage)
        self.assertEqual(storage.output,[])
    def plan(self,providers):
        plan={'tasks':[str(self.bundle)],'providers':providers,'repeats':1,'max_turns':16,'max_tool_calls':32}
        write_json(self.root/'plan.json',plan);return self.root/'plan.json'
    def test_two_controlled_baselines_have_equal_coverage_and_keep_failures(self):
        plan=self.plan([{'id':'reference','kind':'controlled','mode':'correct'},{'id':'fault','kind':'controlled','mode':'wrong_model'}])
        summary=evaluate(plan,self.root/'comparison')
        self.assertEqual([r['successes'] for r in summary['comparison']],[1,0])
        self.assertEqual([r['attempts'] for r in summary['comparison']],[1,1])
        self.assertTrue(summary['controlled_results_are_not_model_comparison'])
        self.assertEqual(summary['real_llm_attempts'],0)
    def test_network_plan_refused_before_output_or_key_lookup(self):
        plan=self.plan([{'id':'qwen','kind':'modelscope','model':'YOUR_MODEL'}])
        with patch('w2b.benchmark.backend',side_effect=AssertionError('key access forbidden')):
            with self.assertRaises(EnvironmentFault):evaluate(plan,self.root/'blocked')
        self.assertFalse((self.root/'blocked').exists())
    def test_nullable_usage_promotion_does_not_become_zero(self):
        run_harness(self.bundle,self.work,self.root/'runs',GeophysicalPolicy())
        dataflow_prepare(self.root/'runs',self.root/'pipeline')
        row=json.loads((self.root/'pipeline/verified/records.jsonl').read_text())
        row['token_usage']=float('nan')
        class Frame:
            loc=None
            def to_dict(self,orient):return [row]
            def __getitem__(self,mask):return self
            def copy(self):return self
            def astype(self,dtypes):return self
        frame=Frame();frame.loc=frame
        class Storage:
            def read(self,output_type):return frame
            def write(self,value):self.result=value
        storage=Storage();VerifiedTrajectoryFilter().run(storage)
        self.assertIsNone(row['token_usage'])
    def test_provider_setup_failure_remains_in_comparison(self):
        plan=self.plan([{'id':'missing','kind':'modelscope','model':'example'}])
        with patch('w2b.benchmark.backend',side_effect=EnvironmentFault('not configured')):
            result=evaluate(plan,self.root/'setup-failure',allow_network=True)
        self.assertEqual(result['comparison'][0]['outcomes'],{'environment_error':1})
        self.assertEqual(result['remote_request_attempts'],0)
        self.assertEqual(result['dataflow']['records'],0)
    def test_repeated_task_ids_and_unsafe_case_paths_rejected(self):
        p=self.plan([{'id':'../escape','kind':'controlled','mode':'correct'}])
        with self.assertRaises(ValueError):evaluate(p,self.root/'bad')
        p=self.plan([{'id':'ok','kind':'controlled','mode':'correct'}]);obj=read_json(p);obj['tasks']*=2;write_json(p,obj)
        with self.assertRaises(ValueError):evaluate(p,self.root/'bad')
    def test_compare_never_claims_missing_token_measurements_zero(self):
        p=self.plan([{'id':'reference','kind':'controlled','mode':'correct'}]);r=evaluate(p,self.root/'comp')['comparison'][0]
        self.assertEqual(r['unknown_usage_attempts'],1)
        self.assertEqual(r['reported_tokens'],0)
    def test_release_has_nine_tasks_and_no_private_or_nist_payloads(self):
        from w2b.release import package_v04
        result=package_v04(self.root/'release.zip')
        with zipfile.ZipFile(self.root/'release.zip') as z:
            names=z.namelist()
            self.assertEqual(sum(n.startswith('tasks/') and n.endswith('/task.json') for n in names),9)
            self.assertFalse(any(n.startswith('runs/') or n.endswith('source.dat') or '.cc-switch' in n or '__pycache__' in n for n in names))
            self.assertEqual(len(names),len(set(names)))
            self.assertIn('materials/geophysical/USGS_PUBLIC_DOMAIN.txt',names)
        self.assertEqual(result['scenarios'],3)
