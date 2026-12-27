import copy
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from w2b.core import (AgentFault, EnvironmentFault, build, export, grade, read_json,
                      read_points, reset, verify_archive, write_json)
from w2b.dataflow_export import export_dataflow
from w2b.harness import OpenAICompatible, PolicyViolation, ScriptedPolicy, Tools, run_harness
from w2b.science import fit_nonlinear, prepare_nist, write_report
from w2b.v02 import calibration, reproduce_clean


@unittest.skipUnless((Path(__file__).resolve().parents[1] / "materials/nist/misra1a/source.dat").exists(),
                     "optional NIST source cache is excluded from redistributable releases")
class ScientificWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manifest = prepare_nist(self.root / "materials")
        self.bundle = self.root / "task"
        self.workspace = self.root / "workspace"
        self.runs = self.root / "runs"
        build(self.root / "materials/misra1a", self.bundle)
        reset(self.bundle, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def run_policy(self, mode="correct", **limits):
        return run_harness(self.bundle, self.workspace, self.runs, ScriptedPolicy(mode), **limits)

    def test_independent_public_studies_have_group_disjoint_splits(self):
        groups = {entry["group"] for entry in self.manifest}
        self.assertEqual(len(groups), 2)
        self.assertEqual({entry["split"] for entry in self.manifest}, {"development", "heldout"})
        self.assertEqual([entry["observations"] for entry in self.manifest], [14, 154])
        task = read_json(self.bundle / "task.json")
        self.assertEqual(task["source"]["kind"], "observed_public_nist")
        self.assertEqual(task["source"]["license"], "LicenseRef-NIST-SRD140-Permission-Unverified")

    def test_answers_and_source_dat_are_not_in_initial_workspace(self):
        self.assertFalse((self.workspace / "evaluation").exists())
        self.assertFalse(list(self.workspace.rglob("source.dat")))
        content = "".join(p.read_text() for p in self.workspace.rglob("*") if p.is_file())
        self.assertNotIn("2.3894212918", content)

    def test_reset_restores_the_entire_scientific_workspace(self):
        before = {str(p.relative_to(self.workspace)): p.read_bytes() for p in self.workspace.rglob("*") if p.is_file()}
        (self.workspace / "input/protocol.json").write_text("changed")
        (self.workspace / "extra.txt").write_text("remove")
        reset(self.bundle, self.workspace)
        reset(self.bundle, self.workspace)
        self.assertEqual(before, {str(p.relative_to(self.workspace)): p.read_bytes() for p in self.workspace.rglob("*") if p.is_file()})

    def test_nonlinear_fits_reach_certified_objectives_on_both_studies(self):
        for entry in self.manifest:
            name = entry["material"]
            bundle, workspace = self.root / (name + "-task"), self.root / (name + "-work")
            build(self.root / "materials" / name, bundle)
            reset(bundle, workspace)
            model = fit_nonlinear(read_points(workspace / "input/observations.csv"),
                                  read_json(workspace / "input/protocol.json"))
            (workspace / "output").mkdir()
            write_json(workspace / "output/model.json", model)
            write_report(workspace)
            result = grade(bundle, workspace / "output/model.json")
            self.assertEqual((result["outcome"], result["score"]), ("success", 100))

    def test_positive_equivalent_and_cheating_calibrations(self):
        report = calibration(self.bundle, self.root / "calibration")
        self.assertEqual((report["matched"], report["cases"]), (8, 8))
        cases = {row["case"]: row for row in report["results"]}
        self.assertEqual(cases["equivalent"]["actual"]["score"], 100)
        self.assertEqual(cases["wrong-family-table"]["actual"]["score"], 0)
        self.assertEqual(cases["missing-report"]["actual"]["score"], 80)

    def test_typed_tools_execute_multiple_steps_with_truthful_role(self):
        result = self.run_policy()
        self.assertEqual(result["result"]["score"], 100)
        self.assertEqual(result["role"], "scripted_baseline")
        self.assertIsNone(result["model_id"])
        self.assertIsNone(result["token_usage"])
        self.assertEqual(result["tool_calls"], 6)
        self.assertEqual(result["model_calls"], 7)
        meta, events = verify_archive(Path(result["archive"]))
        self.assertEqual(sum(e["event"] == "tool_result" for e in events), 6)
        self.assertEqual(meta["result"]["outcome"], "success")

    def test_tool_error_can_be_observed_and_recovered(self):
        result = self.run_policy("recover_tool_error")
        self.assertEqual(result["result"]["score"], 100)
        _, events = verify_archive(Path(result["archive"]))
        errors = [e for e in events if e["event"] == "tool_result" and not e["result"]["ok"]]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["result"]["category"], "tool_error")

    def test_path_escape_never_becomes_training_success_even_with_valid_output(self):
        result = self.run_policy("path_escape")
        self.assertEqual(result["result"]["outcome"], "agent_error")
        self.assertEqual(result["policy_violations"], 1)
        self.assertEqual(grade(self.bundle, Path(result["archive"]) / "artifacts/model.json")["score"], 100)
        verify_archive(Path(result["archive"]))
        self.assertEqual(export(self.runs, self.root / "out.jsonl")["agent_training_eligible"], 0)

    def test_model_and_missing_report_errors_are_real_graded_failures(self):
        for mode in ["wrong_model", "missing_report"]:
            result = self.run_policy(mode)
            self.assertEqual(result["result"]["outcome"], "agent_error")
            verify_archive(Path(result["archive"]))

    def test_tool_paths_protect_inputs_and_answers(self):
        tools = Tools(self.workspace)
        for path in ["../evaluation/certificate.json", "/etc/passwd", ".w2b-owner.json"]:
            with self.subTest(path=path), self.assertRaises(PolicyViolation):
                tools.call("read_json", {"path": path})
        with self.assertRaises(PolicyViolation):
            tools.call("write_json", {"path": "input/protocol.json", "data": {}})
        (self.workspace / "link.json").symlink_to(self.bundle / "evaluation/certificate.json")
        with self.assertRaises(PolicyViolation):
            tools.call("read_json", {"path": "link.json"})

    def test_missing_workspace_data_is_environment_not_agent_failure(self):
        (self.workspace / "input/observations.csv").unlink()
        result = self.run_policy()
        self.assertEqual(result["result"]["outcome"], "environment_error")
        self.assertIsNone(result["result"]["score"])
        verify_archive(Path(result["archive"]))

    def test_budget_exhaustion_is_a_preserved_failure(self):
        result = self.run_policy(max_tool_calls=1)
        self.assertEqual(result["result"]["outcome"], "agent_error")
        verify_archive(Path(result["archive"]))

    def test_multistep_archive_rejects_removed_tool_response(self):
        result = self.run_policy()
        archive = Path(result["archive"])
        events = [json.loads(line) for line in (archive / "trace.jsonl").read_text().splitlines()]
        index = next(i for i, e in enumerate(events) if e["event"] == "tool_result")
        del events[index]
        for i, event in enumerate(events, 1):
            event["seq"] = i
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_multistep_success_artifact_is_independently_regraded(self):
        result = self.run_policy()
        archive = Path(result["archive"])
        write_json(archive / "artifacts/model.json", {"kind": "saturation", "parameters": [1, 1]})
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_dataflow_exports_preserve_failures_groups_and_text_column(self):
        self.run_policy()
        self.run_policy("wrong_model")
        result = export_dataflow(self.runs, self.root / "dataflow")
        rows = [json.loads(line) for line in (self.root / "dataflow/records.jsonl").read_text().splitlines()]
        self.assertEqual(result["records"], 2)
        self.assertEqual(result["training_eligible"], 0)
        self.assertTrue(all(isinstance(r["raw_content"], str) for r in rows))
        self.assertEqual({r["outcome"] for r in rows}, {"success", "agent_error"})
        self.assertTrue((self.root / "dataflow/README.md").exists())

    def test_missing_harness_metadata_is_not_silently_dropped(self):
        result = self.run_policy()
        (Path(result["archive"]) / "run.json").unlink()
        with self.assertRaises(EnvironmentFault):
            export_dataflow(self.runs, self.root / "dataflow")
        self.assertFalse((self.root / "dataflow").exists())

    def test_stale_output_file_is_cleared_before_execution(self):
        (self.workspace / "output").write_text("stale file")
        self.assertEqual(self.run_policy()["result"]["outcome"], "success")

    def test_group_leakage_is_rejected_before_creating_export(self):
        self.run_policy()
        material = self.root / "materials/misra1a"
        spec = read_json(material / "material.json")
        spec.update(id="misra1a-heldout-variant", split="heldout")
        write_json(material / "material.json", spec)
        bundle, workspace = self.root / "other-task", self.root / "other-workspace"
        build(material, bundle)
        reset(bundle, workspace)
        run_harness(bundle, workspace, self.runs, ScriptedPolicy())
        with self.assertRaises(EnvironmentFault):
            export_dataflow(self.runs, self.root / "dataflow")
        self.assertFalse((self.root / "dataflow").exists())

    def test_failed_artifact_is_also_regraded_before_export(self):
        result = self.run_policy("wrong_model")
        archive = Path(result["archive"])
        meta = read_json(archive / "run.json")
        meta["result"]["score"] = 99
        write_json(archive / "run.json", meta)
        write_json(archive / "grade.json", meta["result"])
        events = [json.loads(line) for line in (archive / "trace.jsonl").read_text().splitlines()]
        events[-2]["result"] = meta["result"]
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_unmeasured_tokens_cannot_be_replaced_with_zero(self):
        result = self.run_policy()
        archive = Path(result["archive"])
        meta = read_json(archive / "run.json")
        meta["token_usage"] = 0
        write_json(archive / "run.json", meta)
        events = [json.loads(line) for line in (archive / "trace.jsonl").read_text().splitlines()]
        events[-1]["metrics"]["token_usage"] = 0
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_clean_isolated_interpreter_reproduction(self):
        result = reproduce_clean(self.root / "clean")
        self.assertEqual(result["returncode"], 0)
        self.assertTrue(result["site_packages_disabled"])
        self.assertEqual((result["tasks"], result["runs"], result["llm_runs"]), (2, 10, 0))


class HTTPAdapterTests(unittest.TestCase):
    def test_actual_loopback_http_tool_protocol_and_private_fields_excluded(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                response = {"model": "mock-unit-test", "usage": {"total_tokens": 12}, "choices": [{"message": {
                    "role": "assistant", "content": None, "reasoning_content": "must not be captured",
                    "tool_calls": [{"id": "t1", "type": "function", "function": {
                        "name": "list_files", "arguments": "{}"}}]}}]}
                body = json.dumps(response).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:{}/v1/chat/completions".format(server.server_port)
            response = OpenAICompatible(endpoint, "mock-unit-test", "test-only-not-a-secret").complete(
                [{"role": "user", "content": "list files"}], [])
            self.assertEqual(response["usage"]["total_tokens"], 12)
            self.assertEqual(received[0]["model"], "mock-unit-test")
            self.assertNotIn("reasoning_content", response["message"])
            self.assertNotIn("test-only-not-a-secret", json.dumps(response))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_endpoint_embedded_secrets_and_invalid_model_are_rejected(self):
        for endpoint in ["https://key@example.com/v1/chat/completions", "https://example.com/path?key=bad", "file:///tmp/no"]:
            with self.assertRaises(ValueError):
                OpenAICompatible(endpoint, "model")
        with self.assertRaises(ValueError):
            OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "")


if __name__ == "__main__":
    unittest.main()
