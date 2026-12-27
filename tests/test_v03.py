import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from w2b.core import EnvironmentFault, build, grade, read_json, reset, verify_archive, write_json
from w2b.dataflow_export import export_dataflow
from w2b.ecology import SOURCE_ROOT, expected_rows, prepare_materials, run_pipeline
from w2b.ecology_tools import EcologyPolicy, EcologyTools
from w2b.harness import OpenAICompatible, PolicyViolation, RejectRedirects, run_harness
from w2b.llm import backend
from w2b.release import package_cc0
from w2b.v03 import calibration, repair, reproduce_clean


@contextmanager
def redirect_services():
    """Two real loopback servers; credentials below are test fixtures only."""
    received = {"source": [], "target": []}
    class Target(BaseHTTPRequestHandler):
        def do_GET(self):
            received["target"].append({"method": self.command, "authorization": self.headers.get("Authorization")})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"choices":[{"message":{"role":"assistant","content":"fixture"}}]}')
        do_POST = do_GET
        def log_message(self, *args):
            pass
    class Source(BaseHTTPRequestHandler):
        def do_POST(self):
            received["source"].append({"method": self.command, "authorization": self.headers.get("Authorization")})
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(self.server.redirect_status)
            self.send_header("Location", self.server.redirect_target)
            self.send_header("Content-Length", "0")
            self.end_headers()
        def do_GET(self):
            received["source"].append({"method": self.command, "authorization": self.headers.get("Authorization")})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"choices":[{"message":{"role":"assistant","content":"fixture"}}]}')
        def log_message(self, *args):
            pass
    source = ThreadingHTTPServer(("127.0.0.1", 0), Source)
    target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in (source, target)]
    for thread in threads:
        thread.start()
    try:
        yield source, target, received
    finally:
        for server in (source, target):
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join()


class CC0WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.materials = self.root / "materials"
        self.manifest = prepare_materials(self.materials)
        self.bundle, self.work, self.runs = self.root / "task", self.root / "work", self.root / "runs"
        build(self.materials / "penguins-2007", self.bundle)
        reset(self.bundle, self.work)

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, mode="correct", **limits):
        return run_harness(self.bundle, self.work, self.runs, EcologyPolicy(mode), **limits)

    def test_two_cc0_projects_three_variants_and_group_disjoint_splits(self):
        self.assertEqual(len(self.manifest), 3)
        self.assertEqual({item["group"] for item in self.manifest}, {"penguins", "portal"})
        for item in self.manifest:
            spec = read_json(self.materials / item["material"] / "material.json")
            self.assertEqual(spec["source"]["license"], "CC0-1.0")
            self.assertIs(spec["source"]["redistribution_allowed"], True)
            self.assertIn("CC0 1.0 Universal", (self.materials / item["material"] / "workspace/provenance/LICENSE.txt").read_text())
        self.assertTrue(all(item["split"] == "development" for item in self.manifest if item["group"] == "penguins"))

    def test_source_checksum_mutation_is_refused_before_material_creation(self):
        copied = self.root / "source-copy"
        shutil.copytree(SOURCE_ROOT, copied)
        with (copied / "penguins/penguins.csv").open("a") as f:
            f.write("tampered\n")
        with patch("w2b.ecology.SOURCE_ROOT", copied), self.assertRaises(EnvironmentFault):
            prepare_materials(self.root / "bad-materials")
        self.assertFalse((self.root / "bad-materials").exists())

    def test_manifest_path_injection_is_refused(self):
        copied = self.root / "source-copy"
        shutil.copytree(SOURCE_ROOT, copied)
        metadata = read_json(copied / "sources.json")
        metadata["portal"]["files"]["../outside"] = {"sha256": "not-a-source"}
        write_json(copied / "sources.json", metadata)
        with patch("w2b.ecology.SOURCE_ROOT", copied), self.assertRaises(EnvironmentFault):
            prepare_materials(self.root / "bad-materials")

    def test_golden_cleaning_counts_cover_missing_values_and_taxonomy_join(self):
        counts = []
        for item in self.manifest:
            _, rows, quality = expected_rows(self.materials / item["material"] / "workspace")
            counts.append(len(rows))
            self.assertEqual(quality["raw_rows"], quality["retained_rows"] + quality["dropped_rows"])
            self.assertEqual(sum(quality["reasons"].values()), quality["dropped_rows"])
        self.assertEqual(counts, [109, 114, 8920])

    def test_full_multi_file_reset_restores_code_data_and_owner(self):
        before = {str(p.relative_to(self.work)): p.read_bytes() for p in self.work.rglob("*") if p.is_file()}
        repair(self.work)
        (self.work / "data/taxa.csv").write_text("changed")
        reset(self.bundle, self.work)
        reset(self.bundle, self.work)
        self.assertEqual(before, {str(p.relative_to(self.work)): p.read_bytes() for p in self.work.rglob("*") if p.is_file()})

    def test_reset_missing_original_table_preserves_current_workspace(self):
        (self.bundle / "initial/data/taxa.csv").unlink()
        (self.work / "keep.txt").write_text("keep")
        with self.assertRaises(EnvironmentFault):
            reset(self.bundle, self.work)
        self.assertTrue((self.work / "keep.txt").exists())

    def test_source_repairs_really_execute_and_preserve_scripted_identity(self):
        result = self.execute()
        self.assertEqual((result["result"]["outcome"], result["result"]["score"]), ("success", 100))
        self.assertEqual((result["tool_calls"], result["model_calls"]), (10, 11))
        self.assertEqual(result["role"], "scripted_baseline")
        self.assertIsNone(result["token_usage"])
        _, events = verify_archive(Path(result["archive"]))
        pipeline = next(e for e in events if e["event"] == "tool_result" and e["tool"] == "run_pipeline")
        self.assertEqual(pipeline["result"]["value"]["returncode"], 0)
        self.assertIn('"retained_rows": 109', pipeline["result"]["value"]["stdout"])
        self.assertTrue((Path(result["archive"]) / "artifacts/submitted_src/model.py").exists())

    def test_equivalent_centered_solution_and_row_order_are_accepted(self):
        result = self.execute("equivalent")
        archive = Path(result["archive"])
        self.assertEqual(result["result"]["score"], 100)
        models = read_json(archive / "artifacts/model.json")["models"]
        self.assertTrue(all(m["kind"] == "centered" for m in models.values()))
        rows = (archive / "artifacts/cleaned.csv").read_text().splitlines()
        (archive / "artifacts/cleaned.csv").write_text("\n".join(rows[:1] + rows[:0:-1]) + "\n")
        self.assertEqual(grade(self.bundle, archive / "artifacts/model.json")["score"], 100)

    def test_wrong_units_and_through_origin_model_are_real_failures(self):
        for mode in ("wrong_unit", "wrong_model", "unrepaired"):
            with self.subTest(mode=mode):
                reset(self.bundle, self.work)
                result = self.execute(mode)
                self.assertEqual(result["result"]["outcome"], "agent_error")
                self.assertLess(result["result"]["score"], 100)
                verify_archive(Path(result["archive"]))

    def test_actual_pipeline_failure_is_observed_and_recovered(self):
        result = self.execute("recover_tool_error")
        _, events = verify_archive(Path(result["archive"]))
        failures = [e for e in events if e["event"] == "tool_result" and not e["result"]["ok"]]
        self.assertEqual(len(failures), 1)
        self.assertIn("pipeline exit", failures[0]["result"]["error"])
        self.assertEqual(result["result"]["score"], 100)

    def test_arbitrary_executable_changes_are_refused_and_rolled_back(self):
        tools = EcologyTools(self.work)
        before = (self.work / "src/clean.py").read_text()
        with self.assertRaises(PolicyViolation):
            tools.call("replace_text", {"path": "src/clean.py", "old": "import math", "new": "import math\nimport os"})
        self.assertEqual(before, (self.work / "src/clean.py").read_text())
        (self.work / "pipeline.py").write_text((self.work / "pipeline.py").read_text() + "\nprint('unapproved')\n")
        with patch("w2b.ecology.subprocess.run", side_effect=AssertionError("must not execute")), self.assertRaises(PolicyViolation):
            tools.call("run_pipeline", {})

    def test_source_encoding_cookie_cannot_hide_executable_changes(self):
        tools = EcologyTools(self.work)
        before = (self.work / "src/clean.py").read_text()
        disguised = "# coding: unicode_escape\n" + before + "\n#\\u000aimport os\n"
        with self.assertRaises(PolicyViolation):
            tools.call("replace_text", {"path": "src/clean.py", "old": before, "new": disguised})
        self.assertEqual((self.work / "src/clean.py").read_text(), before)

    def test_unvalidated_package_initializer_is_not_executed(self):
        (self.work / "src/__init__.py").write_text("print('unapproved initializer')\n")
        with patch("w2b.ecology.subprocess.run", side_effect=AssertionError("must not execute")), self.assertRaises(PolicyViolation):
            EcologyTools(self.work).call("run_pipeline", {})

    def test_unvalidated_compiled_import_entries_are_refused(self):
        for path in (self.work / "src/clean.so", self.work / "src/clean.pyc", self.work / "src.so"):
            path.write_bytes(b"not-an-approved-module")
            with patch("w2b.ecology.subprocess.run", side_effect=AssertionError("must not execute")), self.assertRaises(PolicyViolation):
                EcologyTools(self.work).call("run_pipeline", {})
            path.unlink()

    def test_data_config_and_outside_paths_cannot_be_patched(self):
        tools = EcologyTools(self.work)
        for path in ("config.json", "data/observations.csv", "../outside.py"):
            with self.subTest(path=path), self.assertRaises(PolicyViolation):
                tools.call("replace_text", {"path": path, "old": "x", "new": "y"})
        result = self.execute("path_escape")
        self.assertEqual(result["result"]["score"], 0)
        verify_archive(Path(result["archive"]))

    def test_missing_initial_data_is_unscored_environment_failure(self):
        (self.work / "data/taxa.csv").unlink()
        result = self.execute()
        self.assertEqual(result["result"]["outcome"], "environment_error")
        self.assertIsNone(result["result"]["score"])
        self.assertEqual(result["model_calls"], 0)
        verify_archive(Path(result["archive"]))

    def test_calibration_covers_forged_metrics_lookup_missing_report_and_code(self):
        result = calibration(self.bundle, self.root / "calibration")
        self.assertEqual((result["cases"], result["matched"]), (10, 10))
        expected = {r["case"]: r["actual"]["outcome"] for r in result["results"]}
        self.assertEqual(expected["unrepaired_code"], "agent_error")
        self.assertEqual(expected["forged_metrics"], "agent_error")
        self.assertEqual(expected["reordered_cleaning"], "success")

    def test_export_keeps_open_source_license_role_and_actual_failure(self):
        self.execute()
        reset(self.bundle, self.work)
        self.execute("wrong_model")
        result = export_dataflow(self.runs, self.root / "dataset")
        self.assertEqual((result["records"], result["training_eligible"]), (2, 0))
        card = (self.root / "dataset/README.md").read_text()
        self.assertIn("CC0-1.0", card)
        self.assertNotIn("do not publish", card)
        rows = [json.loads(s) for s in (self.root / "dataset/records.jsonl").read_text().splitlines()]
        self.assertEqual({r["outcome"] for r in rows}, {"success", "agent_error"})
        self.assertTrue(all(r["reported_models"] == [] and r["timing"]["api_request_seconds"] == [] for r in rows))

    def test_same_source_variant_cannot_leak_into_heldout_export(self):
        self.execute()
        spec = read_json(self.materials / "penguins-2008/material.json")
        spec["split"] = "heldout"
        write_json(self.materials / "penguins-2008/material.json", spec)
        other_bundle, other_work = self.root / "other-task", self.root / "other-work"
        build(self.materials / "penguins-2008", other_bundle)
        reset(other_bundle, other_work)
        run_harness(other_bundle, other_work, self.runs, EcologyPolicy())
        with self.assertRaises(EnvironmentFault):
            export_dataflow(self.runs, self.root / "dataset")
        self.assertFalse((self.root / "dataset").exists())

    def test_posthoc_output_change_is_refused_by_archive_regrading(self):
        result = self.execute()
        archive = Path(result["archive"])
        (archive / "artifacts/metrics.json").write_text("{}")
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_script_relabel_exploit_is_rejected_without_optional_nist_data(self):
        result = self.execute()
        archive = Path(result["archive"])
        meta = read_json(archive / "run.json")
        meta.update(role="agent", backend="openai_compatible_http", model_id="fixture-not-a-model")
        write_json(archive / "run.json", meta)
        events = [json.loads(s) for s in (archive / "trace.jsonl").read_text().splitlines()]
        for key in ("role", "backend", "model_id"):
            del events[0]["metadata"][key]
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        with self.assertRaises(EnvironmentFault):
            export_dataflow(self.runs, self.root / "dataset")
        self.assertFalse((self.root / "dataset").exists())

    def test_removed_completion_round_is_rejected_without_optional_nist_data(self):
        result = self.execute()
        archive = Path(result["archive"])
        meta = read_json(archive / "run.json")
        events = [json.loads(s) for s in (archive / "trace.jsonl").read_text().splitlines()]
        del events[-5:-3]
        meta["messages"].pop()
        meta["model_calls"] -= 1
        events[-1]["metrics"]["model_calls"] -= 1
        for index, event in enumerate(events, 1):
            event["seq"] = index
        write_json(archive / "run.json", meta)
        (archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        with self.assertRaises(EnvironmentFault):
            verify_archive(archive)

    def test_agent_cli_missing_remote_key_fails_before_creating_archive(self):
        proc = subprocess.run([sys.executable, "-m", "w2b", "agent-run", str(self.bundle), str(self.work),
                               str(self.runs), "--model", "fixture-model", "--api-key-env", "UNIT_TEST_ABSENT_KEY"],
                              cwd=Path(__file__).resolve().parents[1], env={"PATH": os.defpath},
                              capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no request was sent", proc.stdout)
        self.assertFalse(self.runs.exists())

    def test_modelscope_and_openai_configuration_do_not_send_requests(self):
        with patch.dict(os.environ, {"UNIT_TEST_TOKEN": "fixture-not-a-secret"}, clear=True), patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("no request")):
            provider = backend("modelscope", "fixture-model", key_env="UNIT_TEST_TOKEN")
            self.assertEqual(provider.endpoint, "https://api-inference.modelscope.cn/v1/chat/completions")
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(EnvironmentFault):
            backend("modelscope", "fixture-model", key_env="ABSENT_UNIT_TEST_KEY")
        with self.assertRaises(ValueError):
            backend("openai", "fixture-model", "https://example.com/not-v1")

    def test_http_provider_protocol_tokens_and_latency_are_real_mock_measurements(self):
        policy = EcologyPolicy()
        received = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(inner):
                request = json.loads(inner.rfile.read(int(inner.headers["Content-Length"])))
                received.append(request)
                response = policy.complete(request["messages"], request["tools"])
                message = {**response["message"], "reasoning_content": "must not be retained"}
                payload = {"model": "fixture-reported-model", "usage": {"total_tokens": 7}, "choices": [{"message": message}]}
                inner.send_response(200)
                inner.end_headers()
                inner.wfile.write(json.dumps(payload).encode())
            def log_message(inner, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            provider = backend("openai", "fixture-requested-model", "http://127.0.0.1:{}/v1".format(server.server_port), "NO_KEY_FOR_LOCAL_FIXTURE")
            result = run_harness(self.bundle, self.work, self.runs, provider)
            self.assertEqual(result["result"]["score"], 100)
            self.assertEqual(result["token_usage"], 7 * len(received))
            meta, events = verify_archive(Path(result["archive"]))
            responses = [e["response"] for e in events if e["event"] == "model_result"]
            self.assertEqual({r["reported_model"] for r in responses}, {"fixture-reported-model"})
            self.assertTrue(all(r["request_seconds"] >= 0 for r in responses))
            self.assertNotIn("reasoning_content", json.dumps(meta))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_http_failure_does_not_leak_keys_and_is_unscored(self):
        provider = OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture-model", "fixture-private-token")
        with patch("urllib.request.OpenerDirector.open", side_effect=urllib.error.URLError("fixture-private-token")):
            result = run_harness(self.bundle, self.work, self.runs, provider)
        self.assertEqual(result["result"]["outcome"], "environment_error")
        self.assertIsNone(result["result"]["score"])
        _, events = verify_archive(Path(result["archive"]))
        self.assertGreaterEqual(events[-3]["failed_api_request_seconds"], 0)
        self.assertNotIn("fixture-private-token", (Path(result["archive"]) / "trace.jsonl").read_text())

    def test_http_status_is_reported_without_response_body_or_credentials(self):
        provider = OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture-model", "fixture-private-token")
        error = urllib.error.HTTPError(provider.endpoint, 429, "rate limited", {}, io.BytesIO(b"fixture-private-token"))
        with patch("urllib.request.OpenerDirector.open", side_effect=error), self.assertRaisesRegex(EnvironmentFault, "HTTP 429") as caught:
            provider.complete([], [])
        self.assertNotIn("fixture-private-token", str(caught.exception))

    def test_bounded_completion_parameters_and_finish_reason_are_preserved(self):
        provider = OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture-model",
                                   max_completion_tokens=2048, reasoning_effort="low")
        payload = {"model": "fixture-model", "choices": [{"finish_reason": "stop",
                    "message": {"role": "assistant", "content": "fixture"}}]}
        with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(json.dumps(payload).encode())) as opened:
            result = provider.complete([], [])
        sent = json.loads(opened.call_args.args[0].data)
        self.assertEqual((sent["max_completion_tokens"], sent["reasoning_effort"]), (2048, "low"))
        self.assertNotIn("max_tokens", sent)
        self.assertEqual(result["request_settings"], {"max_completion_tokens": 2048, "reasoning_effort": "low"})
        self.assertEqual(result["finish_reason"], "stop")

    def test_invalid_completion_caps_are_rejected_without_network(self):
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("must not request")):
            for limit in (0, -1, True, "2048"):
                with self.assertRaises(ValueError):
                    OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture", max_completion_tokens=limit)

    def test_two_services_never_forward_auth_on_any_supported_redirect(self):
        fake_key = "fake-redirect-test-only"
        with redirect_services() as (source, target, received):
            endpoint = "http://127.0.0.1:{}/v1/chat/completions".format(source.server_port)
            provider = OpenAICompatible(endpoint, "fixture-not-a-model", fake_key)
            destinations = ["http://127.0.0.1:{}/destination".format(target.server_port),
                            "http://localhost:{}/destination".format(target.server_port),
                            "https://127.0.0.1:{}/destination".format(target.server_port),
                            "http://127.0.0.1:{}/destination".format(source.server_port), "/destination"]
            for status in (301, 302, 303, 307, 308):
                for destination in destinations:
                    with self.subTest(status=status, destination=destination):
                        source.redirect_status, source.redirect_target = status, destination
                        received["source"].clear()
                        with self.assertRaisesRegex(EnvironmentFault, "redirect refused.*HTTP " + str(status)):
                            provider.complete([{"role": "user", "content": "fixture"}], [])
                        self.assertEqual(received["target"], [])
                        self.assertEqual(received["source"], [{"method": "POST", "authorization": "Bearer " + fake_key}])

    def test_https_downgrade_policy_refuses_before_any_followup_request(self):
        request = urllib.request.Request(
            "https://source.example/v1/chat/completions", data=b"{}", headers={"Authorization": "Bearer fake-policy-test"})
        for status in (301, 302, 303, 307, 308):
            for destination in ("http://source.example/destination", "http://other.example/destination",
                                "https://source.example/destination", "https://source.example:444/destination"):
                with self.subTest(status=status, destination=destination):
                    response = io.BytesIO(b"fixture response")
                    with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("must not follow")), self.assertRaises(urllib.error.HTTPError):
                        RejectRedirects().redirect_request(request, response, status, "redirect", {"Location": destination}, destination)
                    self.assertTrue(response.closed)

    def test_redirect_failure_is_unscored_preserved_and_does_not_record_key(self):
        fake_key = "fake-redirect-harness-only"
        with redirect_services() as (source, target, received):
            source.redirect_status = 302
            source.redirect_target = "http://127.0.0.1:{}/destination".format(target.server_port)
            provider = OpenAICompatible("http://127.0.0.1:{}/v1/chat/completions".format(source.server_port), "fixture-not-a-model", fake_key)
            result = run_harness(self.bundle, self.work, self.runs, provider)
            self.assertEqual(result["result"]["outcome"], "environment_error")
            self.assertIsNone(result["result"]["score"])
            self.assertEqual(received["target"], [])
        archive = Path(result["archive"])
        verify_archive(archive)
        self.assertNotIn(fake_key, (archive / "trace.jsonl").read_text())
        self.assertNotIn(fake_key, (archive / "run.json").read_text())
        self.assertIn("redirect refused", result["result"]["error"])

    def test_malformed_quality_and_csv_are_scored_agent_errors(self):
        repair(self.work)
        original_quality = (self.work / "output/quality.json").read_bytes()
        quality = read_json(self.work / "output/quality.json")
        quality["reasons"] = []
        write_json(self.work / "output/quality.json", quality)
        self.assertEqual(grade(self.bundle, self.work / "output/model.json")["outcome"], "agent_error")
        (self.work / "output/quality.json").write_bytes(original_quality)
        for data in [b"\xffinvalid", b"record_id,group,x_mm,y_g\n" + b"x" * 140000 + b",Adelie,1,1\n"]:
            (self.work / "output/cleaned.csv").write_bytes(data)
            self.assertEqual(grade(self.bundle, self.work / "output/model.json")["outcome"], "agent_error")

    def test_malformed_provider_responses_preserve_unscored_failures(self):
        provider = OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture-model")
        for message in ["bad", {"role": "system", "content": "bad"},
                        {"role": "assistant", "tool_calls": {}},
                        {"role": "assistant", "tool_calls": {"id": "not-a-list"}},
                        {"role": "assistant", "tool_calls": [{"id": "a", "type": "function", "function": {"name": "x", "arguments": {}}}]}]:
            payload = {"choices": [{"message": message}]}
            with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(json.dumps(payload).encode())):
                result = run_harness(self.bundle, self.work, self.runs, provider)
            self.assertEqual(result["result"]["outcome"], "environment_error")
            self.assertIsNone(result["result"]["score"])
            verify_archive(Path(result["archive"]))

    def test_provider_nested_private_fields_are_not_captured(self):
        provider = OpenAICompatible("http://127.0.0.1:9/v1/chat/completions", "fixture-model")
        payload = {"model": "fixture-model", "choices": [{"message": {"role": "assistant", "content": None,
            "tool_calls": [{"id": "a", "type": "function", "private": "private_nested_fixture",
                "function": {"name": "list_files", "arguments": "{}", "reasoning_content": "private_nested_fixture"}}]}}]}
        with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(json.dumps(payload).encode())):
            response = provider.complete([], [])
        self.assertNotIn("private_nested_fixture", json.dumps(response))

    def test_cc0_release_contains_licenses_tasks_and_no_nist_or_runs(self):
        result = package_cc0(self.root / "release.zip")
        self.assertEqual((result["tasks"], result["upstream_projects"]), (3, 2))
        with zipfile.ZipFile(self.root / "release.zip") as archive:
            names = archive.namelist()
        self.assertIn("materials/open/portal/LICENSE.txt", names)
        self.assertIn("tasks/portal-1977-1985/initial/data/observations.csv", names)
        self.assertFalse(any(n.startswith("runs/") or n.endswith("source.dat") for n in names))
        self.assertEqual([n for n in names if n.startswith("materials/nist/")], ["materials/nist/README.md"])

    def test_clean_reproduction_has_no_nist_cache_or_external_model(self):
        report = reproduce_clean(self.root / "clean")
        self.assertEqual((report["returncode"], report["tasks"], report["runs"], report["llm_runs"]), (0, 3, 15, 0))
        self.assertFalse(report["nist_sources_present"])
        self.assertTrue(report["site_packages_disabled"])
        self.assertTrue(all(c["matched"] == 10 for c in report["calibration"].values()))


if __name__ == "__main__":
    unittest.main()
