"""Reproducible real-observation workspace demonstration; no implicit model calls."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__

from .core import EnvironmentFault, build, grade, read_json, reset, write_json
from .dataflow_export import export_dataflow
from .harness import ScriptedPolicy, run_harness
from .science import prepare_nist, write_report


def calibration(bundle, destination):
    destination = Path(destination)
    destination.mkdir(parents=True)
    task = read_json(Path(bundle) / "task.json")
    truth = read_json(Path(bundle) / "evaluation/certificate.json")["parameters"]
    family = task["family"]
    alternative = ("half_life", [truth[0], __import__("math").log(2) / truth[1]]) if family == "saturation" else (
        "power_exponent", [truth[0], truth[1], -1 / truth[2]])
    cases = [("correct", {"kind": family, "parameters": truth}, "success"),
             ("equivalent", {"kind": alternative[0], "parameters": alternative[1]}, "success"),
             ("wrong-scale", {"kind": family, "parameters": [truth[0] * 2] + truth[1:]}, "agent_error"),
             ("wrong-family-table", {"kind": "lookup_table", "parameters": truth}, "agent_error"),
             ("boolean-number", {"kind": family, "parameters": [True] + truth[1:]}, "agent_error"),
             ("missing-report", {"kind": family, "parameters": truth}, "agent_error"),
             ("fabricated-report", {"kind": family, "parameters": truth}, "agent_error"),
             ("nonfinite", {"kind": family, "parameters": truth}, "agent_error")]
    results = []
    for name, model, expected in cases:
        work = destination / name
        reset(bundle, work)
        (work / "output").mkdir()
        write_json(work / "output/model.json", model)
        if name not in ("wrong-family-table", "boolean-number", "missing-report"):
            write_report(work)
        if name == "fabricated-report":
            (work / "output/predictions.csv").write_text("x,y\n0,0\n1,0\n")
        if name == "nonfinite":
            (work / "output/model.json").write_text('{"kind":"' + family + '","parameters":[NaN,1]}')
        actual = grade(bundle, work / "output/model.json")
        write_json(work / "grade.json", actual)
        results.append({"case": name, "expected": expected, "actual": actual,
                        "matched": actual["outcome"] == expected})
    summary = {"cases": len(results), "matched": sum(r["matched"] for r in results), "results": results}
    write_json(destination / "summary.json", summary)
    return summary


def demo(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("choose a new v0.2 output directory")
    destination.mkdir(parents=True)
    manifest = prepare_nist(destination / "materials")
    results, calibrations = [], {}
    for entry in manifest:
        name = entry["material"]
        bundle, workspace = destination / "tasks" / name, destination / "workspaces" / name
        build(destination / "materials" / name, bundle)
        reset(bundle, workspace)
        before = {str(p.relative_to(workspace)): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
        for mode in ("correct", "recover_tool_error", "wrong_model", "missing_report", "path_escape"):
            reset(bundle, workspace)
            reset(bundle, workspace)
            after = {str(p.relative_to(workspace)): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
            if before != after:
                raise EnvironmentFault("reset is not idempotent")
            result = run_harness(bundle, workspace, destination / "runs", ScriptedPolicy(mode))
            result["controlled_mode"] = mode
            expected = "success" if mode in ("correct", "recover_tool_error") else "agent_error"
            if result["result"]["outcome"] != expected:
                raise EnvironmentFault("controlled workflow did not meet its declared expectation")
            results.append(result)
        calibrations[name] = calibration(bundle, destination / "calibration" / name)
        if calibrations[name]["cases"] != calibrations[name]["matched"]:
            raise EnvironmentFault("scientific scorer calibration failed")
    exported = export_dataflow(destination / "runs", destination / "dataflow")
    summary = {"version": __version__, "source_manifest": manifest, "runs": results,
               "calibration": {k: {"cases": v["cases"], "matched": v["matched"]}
                               for k, v in calibrations.items()}, "dataflow_export": exported,
               "llm_runs": 0, "note": "controlled policies executed real tools; not LLM measurements"}
    write_json(destination / "summary.json", summary)
    return summary


def reproduce_clean(destination):
    """Same-executor clean-directory self-check with site packages disabled."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("clean reproduction destination exists")
    code = Path(__file__).resolve().parents[1]
    destination.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="w2b-clean-") as temp:
        root = Path(temp)
        shutil.copytree(code / "w2b", root / "w2b", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(code / "materials/nist", root / "materials/nist")
        launcher = ("import sys,runpy;sys.path.insert(0," + repr(str(root)) + ");"
                    "sys.argv=['w2b','v02-demo'," + repr(str(root / "results")) + "];"
                    "runpy.run_module('w2b',run_name='__main__')")
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", launcher],
                              cwd=root, capture_output=True, text=True, timeout=60)
        (destination / "stdout.txt").write_text(proc.stdout)
        (destination / "stderr.txt").write_text(proc.stderr)
        if proc.returncode:
            raise EnvironmentFault("clean interpreter reproduction failed")
        shutil.copytree(root / "results", destination / "results")
    summary = read_json(destination / "results/summary.json")
    report = {"returncode": proc.returncode, "python": sys.version.split()[0],
              "site_packages_disabled": True, "isolated_interpreter": True,
              "tasks": len(summary["source_manifest"]), "runs": len(summary["runs"]),
              "llm_runs": summary["llm_runs"], "calibration": summary["calibration"],
              "scope": "same-executor clean-directory self-check, not independent human review"}
    write_json(destination / "reproduction.json", report)
    return report
