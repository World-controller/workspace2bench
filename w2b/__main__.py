"""Small CLI for a reproducible Workspace2Bench lifecycle."""

import argparse
import json
import sys
from pathlib import Path

from .core import EnvironmentFault, ScoringFault, build, export, grade, reset, run
from .calibration import calibrate


def main(argv=None):
    parser = argparse.ArgumentParser(description="Workspace2Bench scientific calibration MVP")
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("build")
    p.add_argument("material")
    p.add_argument("bundle")
    p = commands.add_parser("reset")
    p.add_argument("bundle")
    p.add_argument("workspace")
    p = commands.add_parser("grade")
    p.add_argument("bundle")
    p.add_argument("artifact")
    p = commands.add_parser("run")
    p.add_argument("bundle")
    p.add_argument("workspace")
    p.add_argument("runs")
    p.add_argument("--role", choices=["reference", "scripted_baseline", "agent"], default="reference")
    p.add_argument("--model-id")
    p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--command", nargs=argparse.REMAINDER, required=True)
    p = commands.add_parser("export")
    p.add_argument("runs")
    p.add_argument("destination")
    p = commands.add_parser("calibrate")
    p.add_argument("bundle")
    p.add_argument("cases")
    p.add_argument("destination")
    p = commands.add_parser("demo")
    p.add_argument("destination", help="new output directory; never overwritten")
    for action in ("v02-demo", "v03-demo", "v04-demo", "reproduce-clean"):
        p = commands.add_parser(action)
        p.add_argument("destination")
        if action == "reproduce-clean":
            p.add_argument("--suite", choices=["cc0", "nist", "v04"], default="cc0")
    p = commands.add_parser("compare-models")
    p.add_argument("plan")
    p.add_argument("destination")
    p.add_argument("--allow-network", action="store_true")
    p = commands.add_parser("dataflow-prepare")
    p.add_argument("runs")
    p.add_argument("destination")
    p.add_argument("--official", action="store_true")
    p = commands.add_parser("agent-run")
    p.add_argument("bundle")
    p.add_argument("workspace")
    p.add_argument("runs")
    p.add_argument("--provider", choices=["modelscope", "openai"], default="modelscope")
    p.add_argument("--base-url")
    p.add_argument("--model", required=True)
    p.add_argument("--api-key-env")
    p.add_argument("--max-turns", type=int, default=24)
    p.add_argument("--max-tool-calls", type=int, default=48)
    p = commands.add_parser("export-dataflow")
    p.add_argument("runs")
    p.add_argument("destination")
    p = commands.add_parser("harness")
    p.add_argument("bundle")
    p.add_argument("workspace")
    p.add_argument("runs")
    p.add_argument("--endpoint")
    p.add_argument("--model")
    p.add_argument("--api-key-env", default="W2B_API_KEY")
    args = parser.parse_args(argv)
    try:
        if args.action == "build":
            result = build(args.material, args.bundle)
        elif args.action == "reset":
            result = reset(args.bundle, args.workspace)
        elif args.action == "grade":
            result = grade(args.bundle, args.artifact)
        elif args.action == "run":
            result = run(args.bundle, args.workspace, args.runs, args.command,
                         args.role, args.model_id, args.timeout)
        elif args.action == "export":
            result = export(args.runs, args.destination)
        elif args.action == "calibrate":
            result = calibrate(args.bundle, args.cases, args.destination)
        elif args.action == "v02-demo":
            from .v02 import demo
            result = demo(args.destination)
        elif args.action == "v03-demo":
            from .v03 import demo
            result = demo(args.destination)
        elif args.action == "v04-demo":
            from .v04 import demo
            result = demo(args.destination)
        elif args.action == "compare-models":
            from .benchmark import evaluate
            result = evaluate(args.plan, args.destination, args.allow_network)
        elif args.action == "dataflow-prepare":
            from .dataflow_pipeline import prepare
            result = prepare(args.runs, args.destination, args.official)
        elif args.action == "reproduce-clean":
            if args.suite == "nist":
                from .v02 import reproduce_clean
            elif args.suite == "v04":
                from .v04 import reproduce_clean
            else:
                from .v03 import reproduce_clean
            result = reproduce_clean(args.destination)
        elif args.action == "agent-run":
            from .llm import backend
            from .harness import run_harness
            provider = backend(args.provider, args.model, args.base_url, args.api_key_env)
            result = run_harness(args.bundle, args.workspace, args.runs, provider, args.max_turns, args.max_tool_calls)
        elif args.action == "export-dataflow":
            from .dataflow_export import export_dataflow
            result = export_dataflow(args.runs, args.destination)
        elif args.action == "harness":
            import os
            from .harness import ScriptedPolicy, OpenAICompatible, run_harness
            if bool(args.endpoint) != bool(args.model):
                raise ValueError("provide both --endpoint and --model")
            if args.endpoint:
                provider = OpenAICompatible(args.endpoint, args.model, os.environ.get(args.api_key_env))
            else:
                from .core import load_task
                if load_task(args.bundle).get("workspace_format") == 4:
                    from .geophysical_tools import GeophysicalPolicy
                    provider = GeophysicalPolicy()
                elif load_task(args.bundle).get("workspace_format") == 3:
                    from .ecology_tools import EcologyPolicy
                    provider = EcologyPolicy()
                else:
                    provider = ScriptedPolicy()
            result = run_harness(args.bundle, args.workspace, args.runs, provider)
        else:
            output = Path(args.destination)
            if output.exists() or output.is_symlink():
                raise EnvironmentFault("demo destination already exists; choose a new directory")
            output.mkdir(parents=True)
            materials = Path(__file__).resolve().parents[1] / "materials"
            results = []
            calibrations = {}
            for name in ("temperature", "force"):
                bundle, workspace = output / "tasks" / name, output / "workspaces" / name
                build(materials / name, bundle)
                reset(bundle, workspace)
                # A second reset checks idempotency without erasing archived runs.
                reset(bundle, workspace)
                results.append(run(bundle, workspace, output / "runs",
                                   [sys.executable, "-m", "w2b.reference"]))
                calibration = calibrate(bundle, materials / name / "calibration.json", output / "calibration" / name)
                calibrations[name] = {"cases": calibration["cases"], "matched": calibration["matched"]}
            exported = export(output / "runs", output / "trajectories.jsonl")
            result = {"runs": results, "export": exported, "calibration": calibrations,
                      "note": "two original synthetic materials; analytical reference runs; no Agent measurement"}
            from .core import write_json
            write_json(output / "summary.json", result)
        display = result
        if args.action in ("v02-demo", "v03-demo", "v04-demo"):
            display = {"version": result["version"], "tasks": len(result["source_manifest"]),
                       "runs": [{"archive": r["archive"], "mode": r["controlled_mode"],
                                 "role": r["role"], "outcome": r["result"]["outcome"],
                                 "score": r["result"]["score"]} for r in result["runs"]],
                       "calibration": result["calibration"], "dataflow_export": result["dataflow_export"],
                       "llm_runs": result["llm_runs"]}
        print(json.dumps(display, ensure_ascii=False, indent=2, allow_nan=False))
        outcomes = [r["result"]["outcome"] for r in result.get("runs", [])] if args.action == "demo" else []
        outcome = result.get("outcome", result.get("result", {}).get("outcome"))
        if outcome in ("environment_error", "scoring_fault") or any(x in ("environment_error", "scoring_fault") for x in outcomes):
            return 2
        if args.action == "calibrate" and result["matched"] != result["cases"]:
            return 1
        if args.action == "demo" and any(c["cases"] != c["matched"] for c in result["calibration"].values()):
            return 1
        return 1 if outcome == "agent_error" or "agent_error" in outcomes else 0
    except (EnvironmentFault, ScoringFault, ValueError, OSError) as exc:
        print(json.dumps({"outcome": "scoring_fault" if isinstance(exc, ScoringFault)
                          else "environment_error", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
