"""Regression checks for AUDIT_MVP.md P1-1 and P1-2."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from w2b.core import EnvironmentFault, build, export, read_json, reset, run, write_json


ROOT = Path(__file__).resolve().parents[1]


class AuditRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="w2b-regression-")
        self.base = Path(self.temp.name)
        self.bundle, self.workspace = self.base / "task", self.base / "workspace"
        self.runs = self.base / "runs"
        self.destination = self.base / "export.jsonl"
        build(ROOT / "materials/temperature", self.bundle)
        reset(self.bundle, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def successful_run(self, **kwargs):
        result = run(self.bundle, self.workspace, self.runs,
                     [sys.executable, "-m", "w2b.reference"], **kwargs)
        return Path(result["archive"])

    def failed_run(self, **kwargs):
        result = run(self.bundle, self.workspace, self.runs,
                     [sys.executable, "-c", "print('no answer')"], **kwargs)
        self.assertEqual(result["result"]["outcome"], "agent_error")
        return Path(result["archive"])

    def trace(self, archive):
        return [json.loads(line) for line in (archive / "trace.jsonl").read_text().splitlines()]

    def write_trace(self, archive, events):
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    def assert_export_refused(self):
        with self.assertRaisesRegex(EnvironmentFault, "unverified archive"):
            export(self.runs, self.destination)
        self.assertFalse(self.destination.exists())

    def test_p1_1_bundle_and_descendant_archive_paths_rejected_before_any_copy(self):
        (self.workspace / "output").mkdir()
        (self.workspace / "output/keep.txt").write_text("must not be removed")
        before = {str(p.relative_to(self.bundle)): p.read_bytes()
                  for p in self.bundle.rglob("*") if p.is_file()}
        targets = [self.bundle, self.bundle / "runs", self.bundle / ".." / "task" / "nested"]
        for target in targets:
            with self.subTest(target=target), patch("w2b.core.shutil.copytree") as copied:
                with self.assertRaisesRegex(EnvironmentFault, "outside the task bundle"):
                    run(self.bundle, self.workspace, target, [sys.executable, "-c", "pass"])
                copied.assert_not_called()
        after = {str(p.relative_to(self.bundle)): p.read_bytes()
                 for p in self.bundle.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.bundle / "runs").exists())
        self.assertFalse((self.bundle / "nested").exists())
        self.assertEqual((self.workspace / "output/keep.txt").read_text(), "must not be removed")

    def test_p1_1_symlink_resolving_inside_bundle_is_rejected(self):
        alias = self.base / "alias"
        alias.symlink_to(self.bundle, target_is_directory=True)
        with patch("w2b.core.shutil.copytree") as copied:
            with self.assertRaisesRegex(EnvironmentFault, "outside the task bundle"):
                run(self.bundle, self.workspace, alias / "runs", [sys.executable, "-c", "pass"])
            copied.assert_not_called()
        self.assertFalse((self.bundle / "runs").exists())

    def test_p1_1_safe_siblings_and_common_parent_still_work(self):
        for run_root in [self.runs, self.base]:
            with self.subTest(run_root=run_root):
                result = run(self.bundle, self.workspace, run_root,
                             [sys.executable, "-m", "w2b.reference"])
                self.assertEqual(result["result"]["outcome"], "success")

    def test_p1_2_bare_success_metadata_and_empty_trace_are_refused(self):
        archive = self.runs / "forged"
        archive.mkdir(parents=True)
        write_json(archive / "run.json", {"task_id": "temperature-calibration-v1",
                   "run_id": "forged", "role": "agent", "model_id": "audit-declared-only",
                   "result": {"outcome": "success", "score": 100}})
        (archive / "trace.jsonl").write_text("")
        self.assert_export_refused()

    def test_p1_2_real_failure_cannot_be_promoted_by_editing_run_json(self):
        archive = self.failed_run(role="agent", model_id="audit-declared-only")
        meta = read_json(archive / "run.json")
        meta["result"] = {"outcome": "success", "score": 100}
        write_json(archive / "run.json", meta)
        self.assertEqual(read_json(archive / "grade.json")["outcome"], "agent_error")
        self.assert_export_refused()

    def test_p1_2_matching_success_labels_still_need_a_valid_artifact(self):
        archive = self.failed_run(role="agent", model_id="audit-declared-only")
        claim = {"outcome": "success", "score": 100, "checks": []}
        meta = read_json(archive / "run.json")
        meta["result"] = claim
        write_json(archive / "run.json", meta)
        write_json(archive / "grade.json", claim)
        events = self.trace(archive)
        events[-2]["result"] = claim
        events[-1]["outcome"] = "success"
        self.write_trace(archive, events)
        self.assert_export_refused()

    def test_success_with_missing_artifact_is_refused(self):
        archive = self.successful_run()
        (archive / "artifacts/model.json").unlink()
        self.assert_export_refused()

    def test_success_with_modified_artifact_is_regraded_and_refused(self):
        archive = self.successful_run()
        write_json(archive / "artifacts/model.json", {"kind": "affine", "slope": 0.02, "intercept": 5})
        self.assert_export_refused()

    def test_success_with_inaccurate_stored_metric_is_refused(self):
        archive = self.successful_run()
        meta = read_json(archive / "run.json")
        meta["result"]["checks"][-1]["evidence"]["rmse"] = 0
        write_json(archive / "run.json", meta)
        write_json(archive / "grade.json", meta["result"])
        events = self.trace(archive)
        events[-2]["result"] = meta["result"]
        self.write_trace(archive, events)
        self.assert_export_refused()

    def test_renamed_run_id_is_refused(self):
        archive = self.successful_run()
        meta = read_json(archive / "run.json")
        meta["run_id"] = "other-run"
        write_json(archive / "run.json", meta)
        self.assert_export_refused()

    def test_trace_sequence_run_id_and_event_chain_are_checked(self):
        archive = self.successful_run()
        original = self.trace(archive)
        for mutation in ["sequence", "run_id", "missing_grade", "order"]:
            with self.subTest(mutation=mutation):
                events = json.loads(json.dumps(original))
                if mutation == "sequence":
                    events[1]["seq"] = 99
                elif mutation == "run_id":
                    events[1]["run_id"] = "other"
                elif mutation == "missing_grade":
                    del events[-2]
                else:
                    events[1]["event"], events[2]["event"] = events[2]["event"], events[1]["event"]
                self.write_trace(archive, events)
                self.assert_export_refused()
        self.write_trace(archive, original)

    def test_missing_empty_or_malformed_trace_is_refused(self):
        archive = self.successful_run()
        original = (archive / "trace.jsonl").read_text()
        for text in ["", "not json\n", '{"event":"run_start","event":"run_end"}\n']:
            with self.subTest(text=text):
                (archive / "trace.jsonl").write_text(text)
                self.assert_export_refused()
        (archive / "trace.jsonl").unlink()
        self.assert_export_refused()
        (archive / "trace.jsonl").write_text(original)

    def test_reference_cannot_become_agent_by_editing_only_metadata(self):
        archive = self.successful_run()
        meta = read_json(archive / "run.json")
        meta.update(role="agent", model_id="audit-declared-only")
        write_json(archive / "run.json", meta)
        self.assert_export_refused()

    def test_snapshot_task_identity_mismatch_is_refused(self):
        archive = self.successful_run()
        task = read_json(archive / "task_snapshot/task.json")
        task["task_id"] = "different-task"
        write_json(archive / "task_snapshot/task.json", task)
        self.assert_export_refused()

    def test_tool_command_and_returncode_are_checked(self):
        archive = self.successful_run()
        original = self.trace(archive)
        for mutation in ["command", "returncode", "failure"]:
            with self.subTest(mutation=mutation):
                events = json.loads(json.dumps(original))
                if mutation == "command":
                    events[1]["arguments"]["argv"] = ["different-command"]
                elif mutation == "returncode":
                    events[2]["returncode"] = 7
                else:
                    events[2]["error"] = "time budget exceeded"
                self.write_trace(archive, events)
                self.assert_export_refused()
        self.write_trace(archive, original)

    def test_stdout_file_must_match_recorded_return(self):
        archive = self.successful_run()
        (archive / "stdout.txt").write_text("altered")
        self.assert_export_refused()

    def test_valid_failures_and_reference_runs_are_preserved(self):
        self.failed_run(role="scripted_baseline")
        self.successful_run()
        result = export(self.runs, self.destination)
        rows = [json.loads(line) for line in self.destination.read_text().splitlines()]
        self.assertEqual(result, {"records": 2, "agent_training_eligible": 0})
        self.assertEqual(sum(row["verified_success"] for row in rows), 1)
        self.assertEqual({row["result"]["outcome"] for row in rows}, {"success", "agent_error"})

    def test_verified_success_with_declared_agent_role(self):
        # This is an analytical script with a TEST declaration, not a model measurement.
        self.successful_run(role="agent", model_id="audit-declared-only-not-an-llm")
        result = export(self.runs, self.destination)
        self.assertEqual(result, {"records": 1, "agent_training_eligible": 1})

    def test_valid_environment_failures_remain_null_scored(self):
        (self.workspace / "input/train.csv").unlink()
        result = run(self.bundle, self.workspace, self.runs, [sys.executable, "-c", "pass"])
        self.assertEqual(result["result"]["outcome"], "environment_error")
        exported = export(self.runs, self.destination)
        row = json.loads(self.destination.read_text())
        self.assertEqual(exported["agent_training_eligible"], 0)
        self.assertIsNone(row["result"]["score"])

    def test_invalid_archive_prevents_any_partial_dataset_from_being_written(self):
        self.successful_run()
        bad = self.runs / "zz-incomplete"
        bad.mkdir()
        write_json(bad / "run.json", {"run_id": "zz-incomplete"})
        self.assert_export_refused()

    def test_missing_failure_metadata_cannot_silently_shrink_denominator(self):
        self.successful_run()
        archive = self.failed_run()
        (archive / "run.json").unlink()
        self.assert_export_refused()

    def test_single_missing_run_json_is_not_exported_as_empty_dataset(self):
        archive = self.failed_run()
        (archive / "run.json").unlink()
        self.assert_export_refused()

    def test_each_residual_marker_detects_an_incomplete_archive(self):
        self.runs.mkdir()
        for marker in ["trace.jsonl", "grade.json", "task_snapshot", "artifacts"]:
            with self.subTest(marker=marker):
                archive = self.runs / "incomplete"
                archive.mkdir()
                (archive / marker).write_text("leftover")
                self.assert_export_refused()
                (archive / marker).unlink()
                archive.rmdir()

    def test_empty_uuid_run_directory_is_reported(self):
        (self.runs / ("a" * 32)).mkdir(parents=True)
        self.assert_export_refused()

    def test_empty_run_root_and_ordinary_sibling_trees_remain_valid(self):
        self.runs.mkdir()
        self.assertEqual(export(self.runs, self.destination)["records"], 0)
        self.destination.unlink()
        self.assertEqual(export(self.base, self.destination)["records"], 0)


if __name__ == "__main__":
    unittest.main()
