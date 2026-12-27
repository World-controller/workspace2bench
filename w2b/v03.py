"""Redistributable multi-file demonstration, scorer calibration and clean replay."""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .core import EnvironmentFault, build, grade, read_json, reset, write_json
from .dataflow_export import export_dataflow
from .ecology import prepare_materials, run_pipeline
from .ecology_tools import EcologyPolicy, EcologyTools
from .harness import run_harness


def repair(workspace, mode="correct"):
    tools = EcologyTools(workspace)
    config = read_json(Path(workspace) / "config.json")
    changes = [("clean.py", 'JOIN_KEY = "__wrong__"', 'JOIN_KEY = ' + json.dumps(config["group_column"])),
               ("clean.py", "DROP_MISSING = False", "DROP_MISSING = True")]
    if mode != "wrong_unit":
        changes.append(("clean.py", "MASS_DIVISOR = 1000.0", "MASS_DIVISOR = 1.0"))
    if mode != "wrong_model":
        changes.append(("model.py", 'FIT_MODE = "through_origin"', 'FIT_MODE = "' + ("centered" if mode == "equivalent" else "ols") + '"'))
    for filename, old, new in changes:
        tools.call("replace_text", {"path": "src/" + filename, "old": old, "new": new})
    return run_pipeline(workspace)


def calibration(bundle, destination):
    destination = Path(destination)
    if destination.exists():
        raise EnvironmentFault("calibration destination exists")
    baseline = destination / "reference-workspace"
    reset(bundle, baseline)
    repair(baseline)
    cases = ["correct", "equivalent", "reordered_cleaning", "wrong_unit", "wrong_model",
             "lookup_model", "forged_metrics", "missing_report", "unrepaired_code", "nonfinite_model"]
    results = []
    for case in cases:
        work = destination / case
        if case in ("equivalent", "wrong_unit", "wrong_model"):
            reset(bundle, work)
            repair(work, case)
        else:
            shutil.copytree(baseline / "output", work / "output")
        output = work / "output"
        if case == "reordered_cleaning":
            p = output / "cleaned.csv"
            rows = p.read_text().splitlines()
            p.write_text("\n".join(rows[:1] + rows[:0:-1]) + "\n")
        elif case == "lookup_model":
            write_json(output / "model.json", {"models": {"lookup": {"kind": "table", "rows": []}}})
        elif case == "forged_metrics":
            metrics = read_json(output / "metrics.json")
            metrics[next(iter(metrics))]["n"] = True
            write_json(output / "metrics.json", metrics)
        elif case == "missing_report":
            (output / "predictions.csv").unlink()
        elif case == "unrepaired_code":
            shutil.copyfile(Path(bundle) / "initial/src/clean.py", output / "submitted_src/clean.py")
        elif case == "nonfinite_model":
            (output / "model.json").write_text('{"models":{"bad":{"kind":"affine","slope":NaN,"intercept":0}}}')
        result = grade(bundle, output / "model.json")
        expected = "success" if case in ("correct", "equivalent", "reordered_cleaning") else "agent_error"
        write_json(work / "grade.json", result)
        results.append({"case": case, "expected": expected, "actual": result, "matched": result["outcome"] == expected})
    summary = {"cases": len(results), "matched": sum(r["matched"] for r in results), "results": results,
               "origin": "controlled scorer calibration, not model trajectories"}
    write_json(destination / "summary.json", summary)
    return summary


def demo(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("choose a new v0.3 output directory")
    manifest = prepare_materials(destination / "materials")
    runs, calibrations = [], {}
    for item in manifest:
        name = item["material"]
        bundle, work = destination / "tasks" / name, destination / "workspaces" / name
        build(destination / "materials" / name, bundle)
        reset(bundle, work)
        initial = {str(p.relative_to(work)): p.read_bytes() for p in work.rglob("*") if p.is_file()}
        for mode in ("correct", "equivalent", "recover_tool_error", "wrong_model", "path_escape"):
            reset(bundle, work)
            reset(bundle, work)
            if initial != {str(p.relative_to(work)): p.read_bytes() for p in work.rglob("*") if p.is_file()}:
                raise EnvironmentFault("full-workspace reset is not idempotent")
            result = run_harness(bundle, work, destination / "runs", EcologyPolicy(mode))
            result["controlled_mode"] = mode
            expected = "agent_error" if mode in ("wrong_model", "path_escape") else "success"
            if result["result"]["outcome"] != expected:
                raise EnvironmentFault("controlled ecological run does not match expectation")
            runs.append(result)
        calibrated = calibration(bundle, destination / "calibration" / name)
        if calibrated["matched"] != calibrated["cases"]:
            raise EnvironmentFault("ecological scorer calibration failed")
        calibrations[name] = {"cases": calibrated["cases"], "matched": calibrated["matched"]}
    dataset = export_dataflow(destination / "runs", destination / "dataflow")
    summary = {"version": __version__, "source_manifest": manifest, "runs": runs,
               "calibration": calibrations, "dataflow_export": dataset, "llm_runs": 0,
               "note": "CC0 observations; original scripts actually executed; all policies scripted and labeled"}
    write_json(destination / "summary.json", summary)
    return summary


def reproduce_clean(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("choose a new clean reproduction directory")
    code = Path(__file__).resolve().parents[1]
    destination.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="w2b-cc0-clean-") as temporary:
        root = Path(temporary)
        shutil.copytree(code / "w2b", root / "w2b", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(code / "materials/open", root / "materials/open", ignore=shutil.ignore_patterns("__pycache__"))
        nist_present = (root / "materials/nist").exists() or any(root.rglob("source.dat"))
        launcher = ("import sys,runpy;sys.path.insert(0," + repr(str(root)) + ");"
                    "sys.argv=['w2b','v03-demo'," + repr(str(root / "results")) + "];"
                    "runpy.run_module('w2b',run_name='__main__')")
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", launcher], cwd=root,
                              capture_output=True, text=True, timeout=120)
        (destination / "stdout.txt").write_text(proc.stdout)
        (destination / "stderr.txt").write_text(proc.stderr)
        if proc.returncode:
            raise EnvironmentFault("CC0 clean reproduction failed: " + proc.stderr[-1000:])
        shutil.copytree(root / "results", destination / "results")
    summary = read_json(destination / "results/summary.json")
    report = {"version": __version__, "returncode": proc.returncode, "python": sys.version.split()[0],
              "tasks": len(summary["source_manifest"]), "runs": len(summary["runs"]),
              "calibration": summary["calibration"], "llm_runs": 0, "nist_sources_present": nist_present,
              "isolated_interpreter": True, "site_packages_disabled": True,
              "scope": "same-executor clean-directory self-check; no NIST source or external model"}
    write_json(destination / "reproduction.json", report)
    return report
