"""Refusal regressions for AUDIT_V02 and SRD code-only release policy."""
import copy
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from w2b.acquire_nist import acquire, validate_source
from w2b.core import EnvironmentFault, build, export, read_json, reset, verify_archive, write_json
from w2b.dataflow_export import export_dataflow
from w2b.harness import ScriptedPolicy, run_harness
from w2b.release import package
from w2b.science import prepare_nist


@unittest.skipUnless((Path(__file__).resolve().parents[1] / "materials/nist/misra1a/source.dat").exists(),
                     "optional legacy NIST source cache is not redistributed")
class V021AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        prepare_nist(self.root / "materials")
        build(self.root / "materials/misra1a", self.root / "task")
        reset(self.root / "task", self.root / "workspace")
        result = run_harness(self.root / "task", self.root / "workspace", self.root / "runs", ScriptedPolicy())
        self.archive = Path(result["archive"])
        self.meta = read_json(self.archive / "run.json")
        self.events = [json.loads(s) for s in (self.archive / "trace.jsonl").read_text().splitlines()]

    def tearDown(self):
        self.temp.cleanup()

    def save(self, meta, events):
        write_json(self.archive / "run.json", meta)
        for index, event in enumerate(events, 1):
            event["seq"] = index
        (self.archive / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    def refused(self):
        with self.assertRaises(EnvironmentFault):
            verify_archive(self.archive)
        for function, destination in [(export_dataflow, self.root / "dataset"), (export, self.root / "records.jsonl")]:
            with self.assertRaises(EnvironmentFault):
                function(self.root / "runs", destination)
            self.assertFalse(destination.exists())

    def test_original_script_relabel_reproducer_is_refused(self):
        meta, events = copy.deepcopy(self.meta), copy.deepcopy(self.events)
        meta.update(role="agent", backend="openai_compatible_http", model_id="audit-not-an-llm")
        for key in ("role", "backend", "model_id"):
            del events[0]["metadata"][key]
        self.save(meta, events)
        self.refused()

    def test_every_required_start_key_and_combined_identity_are_mandatory(self):
        for keys in [(key,) for key in self.events[0]["metadata"]] + [("role", "backend", "model_id")]:
            with self.subTest(keys=keys):
                events = copy.deepcopy(self.events)
                for key in keys:
                    del events[0]["metadata"][key]
                self.save(self.meta, events)
                self.refused()

    def test_every_terminal_metric_is_mandatory(self):
        for key in self.events[-1]["metrics"]:
            with self.subTest(key=key):
                events = copy.deepcopy(self.events)
                del events[-1]["metrics"][key]
                self.save(self.meta, events)
                self.refused()

    def test_identity_is_required_and_consistent_at_every_event(self):
        for index in range(len(self.events)):
            for mutation in ("missing", "role", "backend", "model_id"):
                with self.subTest(index=index, mutation=mutation):
                    events = copy.deepcopy(self.events)
                    if mutation == "missing":
                        del events[index]["identity"]
                    else:
                        events[index]["identity"][mutation] = "changed"
                    self.save(self.meta, events)
                    self.refused()

    def test_matching_start_and_end_relabel_cannot_override_other_events(self):
        meta, events = copy.deepcopy(self.meta), copy.deepcopy(self.events)
        changed = dict(role="agent", backend="openai_compatible_http", model_id="audit-not-an-llm")
        meta.update(changed)
        events[0]["metadata"].update(changed)
        events[0]["identity"] = changed
        events[-1]["identity"] = changed
        self.save(meta, events)
        self.refused()

    def test_original_missing_final_assistant_reproducer_is_refused(self):
        meta, events = copy.deepcopy(self.meta), copy.deepcopy(self.events)
        self.assertEqual(events[-4]["event"], "model_result")
        self.assertFalse(events[-4]["response"]["message"].get("tool_calls"))
        del events[-5:-3]
        meta["messages"] = meta["messages"][:-1]
        meta["model_calls"] -= 1
        events[-1]["metrics"]["model_calls"] -= 1
        self.save(meta, events)
        self.refused()

    def test_final_response_must_be_assistant(self):
        meta, events = copy.deepcopy(self.meta), copy.deepcopy(self.events)
        events[-4]["response"]["message"]["role"] = "user"
        meta["messages"][-1]["role"] = "user"
        self.save(meta, events)
        self.refused()

    def test_invalid_start_types_and_execution_limits_are_refused(self):
        for key, value in [("schema_version", True), ("tool_version", None), ("limits", {}),
                           ("limits", {"max_turns": True, "max_tool_calls": 32}),
                           ("limits", {"max_turns": 1, "max_tool_calls": 1})]:
            with self.subTest(key=key, value=value):
                meta, events = copy.deepcopy(self.meta), copy.deepcopy(self.events)
                meta[key] = events[0]["metadata"][key] = value
                self.save(meta, events)
                self.refused()

    def test_valid_controlled_and_interrupted_traces_still_verify(self):
        verify_archive(self.archive)
        for mode, limits in [("recover_tool_error", {}), ("correct", {"max_tool_calls": 1}),
                             ("correct", {"max_turns": 1})]:
            reset(self.root / "task", self.root / "workspace")
            result = run_harness(self.root / "task", self.root / "workspace", self.root / "runs", ScriptedPolicy(mode), **limits)
            verify_archive(Path(result["archive"]))

    def test_srd_metadata_and_local_card_do_not_claim_open_redistribution(self):
        source = read_json(self.root / "task/task.json")["source"]
        self.assertEqual(source["license"], "LicenseRef-NIST-SRD140-Permission-Unverified")
        self.assertIs(source["redistribution_allowed"], False)
        export_dataflow(self.root / "runs", self.root / "dataset")
        card = (self.root / "dataset/README.md").read_text()
        self.assertIn("Standard Reference Database 140", card)
        self.assertIn("do not publish", card)
        self.assertNotIn("non-SRD", card)

    def test_code_release_excludes_raw_data_copies_and_trajectories(self):
        package(self.root / "code.zip")
        with zipfile.ZipFile(self.root / "code.zip") as archive:
            names = archive.namelist()
        self.assertIn("w2b/acquire_nist.py", names)
        self.assertIn("materials/nist/README.md", names)
        self.assertFalse(any(n.startswith(("runs/", "dist/")) or n.endswith("source.dat") for n in names))
        self.assertFalse(any(n.startswith("materials/nist/") and n != "materials/nist/README.md" for n in names))

    def test_explicit_import_and_source_validation(self):
        root = Path(__file__).resolve().parents[1]
        incoming = self.root / "incoming"
        incoming.mkdir()
        for short, name in [("misra1a", "Misra1a"), ("bennett5", "Bennett5")]:
            (incoming / (name + ".dat")).write_text((root / "materials/nist" / short / "source.dat").read_text())
        with patch("urllib.request.urlopen", side_effect=AssertionError("must remain offline")):
            result = acquire(self.root / "imported", incoming)
        self.assertEqual(result["observations"], [14, 154])
        with self.assertRaises(EnvironmentFault):
            acquire(self.root / "imported", incoming)
        for text in ["<html>blocked</html>", (incoming / "Misra1a.dat").read_text().replace("10.07E0", "NaN")]:
            with self.assertRaises(EnvironmentFault):
                validate_source(text, "Misra1a", 14)

    def test_bad_second_import_does_not_write_partial_cache(self):
        incoming = self.root / "incoming"
        incoming.mkdir()
        source = Path(__file__).resolve().parents[1] / "materials/nist/misra1a/source.dat"
        (incoming / "Misra1a.dat").write_text(source.read_text())
        (incoming / "Bennett5.dat").write_text("not data")
        with self.assertRaises(EnvironmentFault):
            acquire(self.root / "imported", incoming)
        self.assertFalse((self.root / "imported").exists())

    def test_http_acquisition_uses_official_sources_and_validates_before_write(self):
        sources = Path(__file__).resolve().parents[1] / "materials/nist"
        bodies = [io.BytesIO((sources / short / "source.dat").read_bytes()) for short in ("misra1a", "bennett5")]
        with patch("urllib.request.urlopen", side_effect=bodies) as request:
            self.assertEqual(acquire(self.root / "downloaded")["sources"], 2)
        self.assertEqual([c.args[0] for c in request.call_args_list], [
            "https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/Misra1a.dat",
            "https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/Bennett5.dat"])

    def test_non_data_http_response_is_not_saved_or_bypassed(self):
        with patch("urllib.request.urlopen", return_value=io.BytesIO(b"<html>verify access</html>")) as request:
            with self.assertRaises(EnvironmentFault):
                acquire(self.root / "downloaded")
        self.assertEqual(request.call_count, 1)
        self.assertFalse((self.root / "downloaded").exists())
