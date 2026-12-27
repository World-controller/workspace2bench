"""Persist a scorer calibration suite with independently authored expected labels."""

from pathlib import Path

from .core import EnvironmentFault, grade, read_json, write_json


def calibrate(bundle, cases_file, destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("calibration destination already exists")
    cases = read_json(cases_file)
    if not isinstance(cases, list) or not cases:
        raise ValueError("calibration cases must be a nonempty list")
    names = [case["id"] for case in cases]
    if len(set(names)) != len(names) or any(
            not isinstance(name, str) or not name or
            any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in name)
            for name in names):
        raise ValueError("invalid or duplicate calibration case id")
    destination.mkdir(parents=True)
    results = []
    for case in cases:
        artifact = destination / (case["id"] + ".json")
        write_json(artifact, case["model"])
        result = grade(bundle, artifact)
        write_json(destination / (case["id"] + ".grade.json"), result)
        matches = (result["outcome"] == case["expected_outcome"] and
                   result["score"] == case["expected_score"])
        results.append({"case": case["id"], "expected_outcome": case["expected_outcome"],
                        "expected_score": case["expected_score"], "actual": result,
                        "matches_expectation": matches})
    summary = {"cases": len(results), "matched": sum(r["matches_expectation"] for r in results),
               "results": results, "role": "scorer_calibration", "agent_runs": 0}
    write_json(destination / "summary.json", summary)
    return summary
