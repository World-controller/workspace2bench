import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
import importlib.util
from pathlib import Path

from w2b.core import (EnvironmentFault, build, coefficients, export, grade,
                      read_json, read_points, reset, run, write_json)
from w2b.reference import fit
from w2b.calibration import calibrate


ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.bundle = self.base / "task"
        self.workspace = self.base / "workspace"
        self.runs = self.base / "runs"
        build(ROOT / "materials/temperature", self.bundle)
        reset(self.bundle, self.workspace)
        self.model = fit(read_points(self.workspace / "input/train.csv"))
        self.artifact = self.base / "answer.json"
        write_json(self.artifact, self.model)

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, code, **kwargs):
        return run(self.bundle, self.workspace, self.runs,
                   [sys.executable, "-c", code], **kwargs)

    def test_material_is_explicitly_synthetic_and_licensed(self):
        task = read_json(self.bundle / "task.json")
        self.assertEqual(task["source"]["kind"], "original_synthetic")
        self.assertEqual(task["source"]["license"], "Apache-2.0")
        self.assertEqual(len(read_points(self.workspace / "input/train.csv")), 8)
        self.assertEqual(len(read_points(self.bundle / "evaluation/validation.csv")), 4)

    def test_validation_is_not_in_initial_workspace(self):
        self.assertFalse((self.workspace / "evaluation").exists())
        self.assertFalse((self.workspace / "validation.csv").exists())

    def test_reset_is_idempotent_and_preserves_archive(self):
        first = {str(p.relative_to(self.workspace)): p.read_bytes()
                 for p in self.workspace.rglob("*") if p.is_file()}
        archive = self.runs / "saved.txt"
        archive.parent.mkdir()
        archive.write_text("keep")
        (self.workspace / "input/train.csv").write_text("corrupted")
        (self.workspace / "junk").mkdir()
        (self.workspace / "junk/generated.txt").write_text("discard")
        reset(self.bundle, self.workspace)
        reset(self.bundle, self.workspace)
        second = {str(p.relative_to(self.workspace)): p.read_bytes()
                  for p in self.workspace.rglob("*") if p.is_file()}
        self.assertEqual(first, second)
        self.assertEqual(archive.read_text(), "keep")

    def test_unowned_directory_is_never_deleted(self):
        other = self.base / "personal"
        other.mkdir()
        (other / "important.txt").write_text("keep")
        with self.assertRaises(EnvironmentFault):
            reset(self.bundle, other)
        self.assertEqual((other / "important.txt").read_text(), "keep")

    def test_cross_task_reset_is_refused(self):
        force = self.base / "force-task"
        build(ROOT / "materials/force", force)
        with self.assertRaises(EnvironmentFault):
            reset(force, self.workspace)
        self.assertTrue((self.workspace / "input/train.csv").exists())

    def test_reset_rejects_workspace_symlink(self):
        link = self.base / "link"
        link.symlink_to(self.workspace, target_is_directory=True)
        with self.assertRaises(EnvironmentFault):
            reset(self.bundle, link)

    def test_reset_rejects_internal_symlink_without_touching_target(self):
        outside = self.base / "outside.txt"
        outside.write_text("keep")
        (self.workspace / "link").symlink_to(outside)
        with self.assertRaises(EnvironmentFault):
            reset(self.bundle, self.workspace)
        self.assertEqual(outside.read_text(), "keep")

    def test_reset_rejects_overlapping_trees(self):
        for target in [self.bundle, self.bundle / "nested", self.base]:
            with self.subTest(target=target), self.assertRaises(EnvironmentFault):
                reset(self.bundle, target)

    def test_missing_initial_input_does_not_erase_workspace(self):
        (self.bundle / "initial/input/train.csv").unlink()
        with self.assertRaises(EnvironmentFault):
            reset(self.bundle, self.workspace)
        self.assertTrue((self.workspace / "input/train.csv").exists())

    def test_existing_bundle_is_not_overwritten(self):
        before = (self.bundle / "task.json").read_bytes()
        with self.assertRaises(EnvironmentFault):
            build(ROOT / "materials/force", self.bundle)
        self.assertEqual(before, (self.bundle / "task.json").read_bytes())

    def test_material_and_bundle_trees_must_be_separate(self):
        with self.assertRaises(EnvironmentFault):
            build(ROOT / "materials/temperature", ROOT / "materials/temperature/generated")

    def test_reference_solution_scores_full_points(self):
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["outcome"], "success")
        self.assertEqual(result["score"], 100)
        self.assertLess(result["checks"][-1]["evidence"]["rmse"], 0.003)

    def test_centered_solution_has_identical_score(self):
        a, b = self.model["slope"], self.model["intercept"]
        write_json(self.artifact, {"kind": "centered", "slope": a, "x0": 25, "y0": a * 25 + b})
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["outcome"], "success")

    def test_polynomial_equivalent_with_trailing_zeros_passes(self):
        write_json(self.artifact, {"kind": "polynomial", "coefficients":
                                  [self.model["intercept"], self.model["slope"], 0, 0]})
        self.assertEqual(grade(self.bundle, self.artifact)["score"], 100)

    def test_wrong_intercept_gets_only_schema_and_physical_points(self):
        write_json(self.artifact, {"kind": "affine", "slope": 0.02, "intercept": 5})
        result = grade(self.bundle, self.artifact)
        self.assertEqual((result["outcome"], result["score"]), ("agent_error", 40))
        self.assertFalse(result["checks"][-1]["passed"])

    def test_negative_gain_fails_physics_and_validation(self):
        write_json(self.artifact, {"kind": "affine", "slope": -0.02, "intercept": 0.5})
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["score"], 20)
        self.assertFalse(result["checks"][1]["passed"])

    def test_nonlinear_polynomial_is_not_an_equivalent_solution(self):
        write_json(self.artifact, {"kind": "polynomial", "coefficients": [0.5, 0.02, 0.001]})
        self.assertEqual(grade(self.bundle, self.artifact)["score"], 0)

    def test_missing_artifact_is_agent_error(self):
        self.artifact.unlink()
        self.assertEqual(grade(self.bundle, self.artifact)["outcome"], "agent_error")

    def test_malformed_nonfinite_boolean_and_duplicate_keys_are_rejected(self):
        bad = ['not json', '{"kind":"affine","slope":NaN,"intercept":0}',
               '{"kind":"affine","slope":true,"intercept":0}',
               '{"kind":"affine","slope":0.02,"slope":2,"intercept":0}',
               '{"kind":"affine","slope":1e999,"intercept":0}',
               '[]', '{"kind":"centered","slope":0.02}',
               '[' * 2000 + '0' + ']' * 2000]
        for text in bad:
            with self.subTest(text=text[:70]):
                self.artifact.write_text(text)
                result = grade(self.bundle, self.artifact)
                self.assertEqual((result["outcome"], result["score"]), ("agent_error", 0))

    def test_huge_finite_model_does_not_emit_nan_or_infinity(self):
        write_json(self.artifact, {"kind": "affine", "slope": 1e308, "intercept": 1e308})
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["outcome"], "agent_error")
        json.dumps(result, allow_nan=False)

    def test_artifact_symlink_and_oversize_are_rejected(self):
        link = self.base / "link.json"
        link.symlink_to(self.artifact)
        self.assertEqual(grade(self.bundle, link)["score"], 0)
        self.artifact.write_text(" " * 65537)
        self.assertEqual(grade(self.bundle, self.artifact)["score"], 0)

    def test_missing_validation_is_environment_not_agent_failure(self):
        (self.bundle / "evaluation/validation.csv").unlink()
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["outcome"], "environment_error")
        self.assertIsNone(result["score"])

    def test_invalid_rubric_is_scoring_fault_not_agent_failure(self):
        task = read_json(self.bundle / "task.json")
        task["rubric"]["max_validation_rmse"] = -1
        write_json(self.bundle / "task.json", task)
        result = grade(self.bundle, self.artifact)
        self.assertEqual(result["outcome"], "scoring_fault")
        self.assertIsNone(result["score"])

    def test_bad_csv_is_environment_error(self):
        for text in ['x,y\n0,nan\n1,1\n', 'wrong,y\n0,0\n1,1\n',
                     'x,y\n0,0,extra\n1,1\n', 'x,y\n0,0\n0,1\n']:
            with self.subTest(text=text):
                (self.bundle / "evaluation/validation.csv").write_text(text)
                self.assertEqual(grade(self.bundle, self.artifact)["outcome"], "environment_error")

    def test_reference_runner_has_real_logs_and_archived_artifact(self):
        result = run(self.bundle, self.workspace, self.runs,
                     [sys.executable, "-m", "w2b.reference"])
        archive = Path(result["archive"])
        self.assertEqual(result["result"]["outcome"], "success")
        self.assertEqual(result["role"], "reference")
        self.assertIsNone(result["model_id"])
        self.assertIsNone(result["token_usage"])
        self.assertTrue((archive / "artifacts/model.json").exists())
        self.assertTrue((archive / "task_snapshot/task.json").exists())
        rows = [json.loads(x) for x in (archive / "trace.jsonl").read_text().splitlines()]
        self.assertEqual([r["seq"] for r in rows], list(range(1, len(rows) + 1)))
        self.assertEqual([r["event"] for r in rows],
                         ["run_start", "tool_call", "tool_result", "grade", "run_end"])
        self.assertEqual(rows[2]["returncode"], 0)
        self.assertIn("8 rows", rows[2]["stdout"])
        reset(self.bundle, self.workspace)
        self.assertEqual(grade(archive / "task_snapshot", archive / "artifacts/model.json")["score"], 100)

    def test_nonzero_solver_exit_is_agent_failure(self):
        result = self.execute('raise SystemExit(7)')
        self.assertEqual(result["result"]["outcome"], "agent_error")
        self.assertEqual(result["result"]["returncode"], 7)

    def test_zero_exit_without_output_is_not_success(self):
        self.assertEqual(self.execute('print("success")')["result"]["outcome"], "agent_error")

    def test_stale_output_is_removed_before_execution(self):
        (self.workspace / "output").mkdir()
        write_json(self.workspace / "output/model.json", self.model)
        result = self.execute('print("did nothing")')
        self.assertEqual(result["result"]["score"], 0)
        self.assertFalse((Path(result["archive"]) / "artifacts/model.json").exists())

    def test_output_file_is_agent_error(self):
        result = self.execute('from pathlib import Path; Path("output").write_text("wrong shape")')
        self.assertEqual(result["result"]["outcome"], "agent_error")

    def test_missing_input_is_recorded_as_environment_failure(self):
        (self.workspace / "input/train.csv").unlink()
        result = self.execute('print("should not execute")')
        self.assertEqual(result["result"]["outcome"], "environment_error")
        trace = (Path(result["archive"]) / "trace.jsonl").read_text()
        self.assertIn('"event": "preflight_error"', trace)
        self.assertNotIn('"event": "tool_call"', trace)

    def test_missing_executable_is_environment_failure(self):
        result = run(self.bundle, self.workspace, self.runs, [str(self.base / "missing-executable")])
        self.assertEqual(result["result"]["outcome"], "environment_error")

    def test_timeout_is_agent_budget_failure(self):
        result = self.execute('import time; time.sleep(1)', timeout=0.05)
        self.assertEqual(result["result"]["outcome"], "agent_error")
        self.assertEqual(result["result"]["error"], "time budget exceeded")

    @unittest.skipUnless(os.name == "posix", "POSIX process-group guarantee")
    def test_timeout_kills_descendants_and_preserves_partial_output(self):
        code = ('import subprocess,sys,time; '
                'subprocess.Popen([sys.executable,"-c","import time; time.sleep(2)"]); '
                'print("started",flush=True); time.sleep(2)')
        result = self.execute(code, timeout=0.2)
        self.assertEqual(result["result"]["outcome"], "agent_error")
        self.assertLess(result["elapsed_seconds"], 1.5)
        self.assertIn("started", (Path(result["archive"]) / "stdout.txt").read_text())

    def test_agent_role_requires_model_identity(self):
        with self.assertRaises(ValueError):
            self.execute('print("x")', role="agent")

    def test_run_archives_cannot_be_in_resettable_workspace(self):
        with self.assertRaises(EnvironmentFault):
            run(self.bundle, self.workspace, self.workspace / "runs", [sys.executable, "-c", "pass"])

    def test_export_keeps_failures_and_reference_provenance(self):
        self.execute('print("no model")', role="scripted_baseline")
        run(self.bundle, self.workspace, self.runs, [sys.executable, "-m", "w2b.reference"])
        target = self.base / "dataset.jsonl"
        result = export(self.runs, target)
        self.assertEqual(result, {"records": 2, "agent_training_eligible": 0})
        rows = [json.loads(x) for x in target.read_text().splitlines()]
        self.assertEqual({r["role"] for r in rows}, {"reference", "scripted_baseline"})
        self.assertEqual(sum(r["verified_success"] for r in rows), 1)
        with self.assertRaises(EnvironmentFault):
            export(self.runs, target)

    def test_two_independent_materials_run_through_same_pipeline(self):
        force = self.base / "force-task"
        info = build(ROOT / "materials/force", force)
        force_workspace = self.base / "force-workspace"
        reset(force, force_workspace)
        result = run(force, force_workspace, self.runs, [sys.executable, "-m", "w2b.reference"])
        self.assertEqual(info["task_id"], "force-calibration-v1")
        self.assertEqual(result["result"]["score"], 100)
        self.assertNotEqual(read_points(force_workspace / "input/train.csv"),
                            read_points(self.workspace / "input/train.csv"))

    def test_reference_fit_matches_known_noiseless_line(self):
        model = fit([(-3, -5), (0, 1), (4, 9)])
        self.assertEqual(coefficients(model), (2.0, 1.0))

    def test_calibration_labels_are_satisfied_and_evidence_is_saved(self):
        destination = self.base / "calibration"
        report = calibrate(self.bundle, ROOT / "materials/temperature/calibration.json", destination)
        self.assertEqual((report["cases"], report["matched"]), (7, 7))
        self.assertEqual(read_json(destination / "wrong-offset.grade.json")["score"], 40)
        self.assertEqual(read_json(destination / "equivalent-centered.grade.json")["score"], 100)
        with self.assertRaises(EnvironmentFault):
            calibrate(self.bundle, ROOT / "materials/temperature/calibration.json", destination)

    def test_original_materials_can_be_regenerated_exactly(self):
        spec = importlib.util.spec_from_file_location("material_generator", ROOT / "materials/generate.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        destination = self.base / "regenerated"
        module.generate(destination)
        for name in ["temperature", "force"]:
            for filename in ["train.csv", "validation.csv"]:
                self.assertEqual((destination / name / filename).read_bytes(),
                                 (ROOT / "materials" / name / filename).read_bytes())

    def test_cli_demo_runs_both_materials_and_persists_calibration(self):
        proc = subprocess.run([sys.executable, "-m", "w2b", "demo", str(self.base / "demo")],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(len(result["runs"]), 2)
        self.assertEqual(result["export"]["agent_training_eligible"], 0)
        for name in ["temperature", "force"]:
            report = read_json(self.base / "demo/calibration" / name / "summary.json")
            self.assertEqual(report["matched"], 7)

    def test_cli_nonzero_exit_on_invalid_inputs(self):
        proc = subprocess.run([sys.executable, "-m", "w2b", "grade", str(self.bundle), str(self.base / "missing")],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["outcome"], "agent_error")
        proc = subprocess.run([sys.executable, "-m", "w2b", "reset", str(self.bundle), str(self.bundle)],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["outcome"], "environment_error")


if __name__ == "__main__":
    unittest.main()
