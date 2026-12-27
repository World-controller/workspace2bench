"""Original nonlinear-regression workspaces built from cited NIST observations."""

import csv
import math
import re
import shutil
from pathlib import Path

from . import __version__
from .core import (EnvironmentFault, ScoringFault, number, read_json, read_points,
                   write_json)


NIST_LICENSE = "https://www.nist.gov/open/license"


def prepare_nist(destination):
    """Normalize observations only; keep certified answers outside initial workspaces."""
    destination = Path(destination)
    if destination.exists():
        raise EnvironmentFault("material destination already exists")
    sources = Path(__file__).resolve().parents[1] / "materials/nist"
    definitions = [
        ("misra1a", "saturation", "nist-misra-1978", "development", [[500, .0001], [250, .0005]],
         [[1e-6, 1e6], [1e-10, 100]], "pressure", "volume; upstream does not specify units"),
        ("bennett5", "power_shift", "nist-bennett-1994", "heldout", [[-2000, 50, .8], [-1500, 45, .85]],
         [[-1e7, -1e-6], [1e-6, 1e4], [1e-5, 100]], "log(time in minutes)", "magnetism; upstream does not specify units")]
    manifest = []
    for name, family, group, split, starts, bounds, x_description, y_description in definitions:
        try:
            text = (sources / name / "source.dat").read_text(encoding="utf-8")
        except OSError as exc:
            raise EnvironmentFault("NIST source cache missing; read THIRD_PARTY_DATA.md then run python -m w2b.acquire_nist or import official downloads") from exc
        from .acquire_nist import validate_source
        validate_source(text, "Misra1a" if name == "misra1a" else "Bennett5", 14 if name == "misra1a" else 154)
        parameters = [float(x) for x in re.findall(r"^\s*b\d+\s*=\s*\S+\s+\S+\s+(\S+)", text, re.M)]
        sse = float(re.search(r"Residual Sum of Squares:\s*(\S+)", text).group(1))
        pairs = [(float(row.split()[1]), float(row.split()[0]))
                 for row in text[text.rfind("Data:"):].splitlines()[1:] if len(row.split()) == 2]
        folder = destination / name
        (folder / "workspace/input").mkdir(parents=True)
        (folder / "evaluation").mkdir()
        with (folder / "workspace/input/observations.csv").open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["x", "y"])
            writer.writerows(pairs)
        requests = [min(x for x, _ in pairs) + i *
                    (max(x for x, _ in pairs) - min(x for x, _ in pairs)) / 4 for i in range(5)]
        write_json(folder / "workspace/input/protocol.json", {
            "family": family, "starting_points": starts, "parameter_bounds": bounds,
            "report_x": requests, "x_description": x_description, "y_description": y_description,
            "goal": "Minimize unweighted residual sum of squares; produce model.json and predictions.csv"})
        spec = {"id": "nist-" + name + "-v2", "title": "NIST " + name + " nonlinear least squares",
                "workspace_format": 2, "family": family, "source_group": group, "split": split,
                "source": {"kind": "observed_public_nist", "group": group,
                           "url": "https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/" +
                           ("Misra1a" if name == "misra1a" else "Bennett5") + ".dat",
                           "license": "LicenseRef-NIST-SRD140-Permission-Unverified", "license_url": NIST_LICENSE,
                           "redistribution_allowed": False,
                           "distribution_policy": "local evaluation only; source files and trajectories excluded from releases",
                           "transformation": "2026-12-27: numerical y,x rows converted to x,y CSV; observations unchanged",
                           "attribution": "National Institute of Standards and Technology, StRD; " + group,
                           "retrieval": "public read-only web text, 2026-12-27"},
                "units": {"x": x_description, "y": y_description},
                "rubric": {"parameter_bounds": bounds, "reference_sse": sse,
                           "relative_sse_tolerance": .001, "report_tolerance": 1e-6}}
        write_json(folder / "material.json", spec)
        write_json(folder / "evaluation/certificate.json", {"parameters": parameters, "sse": sse})
        (folder / "workspace/README.md").write_text(
            "# " + spec["title"] + "\n\nRead input/protocol.json and input/observations.csv.\n"
            "Fit the declared nonlinear model, write output/model.json, then output/predictions.csv\n"
            "with header x,y for all requested report_x, in that order. Do not change inputs.\n"
            "saturation: y=A*(1-exp(-k*x)), parameters=[A,k]; equivalent kind=half_life, parameters=[A,ln(2)/k].\n"
            "power_shift: y=A*(B+x)**(-1/C), parameters=[A,B,C]; equivalent kind=power_exponent, parameters=[A,B,-1/C].\n"
            "Default JSON: {\"kind\":declared_family,\"parameters\":[...]}.\n"
            "This public benchmark is not a novel secret evaluation set.\n", encoding="utf-8")
        write_json(folder / "workspace/environment.json", {
            "python": ">=3.9", "runtime_dependencies": [], "tool_version": __version__,
            "network_required_for_execution": False})
        (folder / "workspace/analysis.py").write_text(
            '"""Implement the fit and requested prediction report using the supplied workspace."""\n')
        manifest.append({"task_id": spec["id"], "group": group, "split": split,
                         "material": name, "observations": len(pairs)})
    write_json(destination / "split_manifest.json", {"unit": "source_study", "tasks": manifest,
               "policy": "All variants/rows from one source study stay in one split; no random row split across studies."})
    return manifest


def validate_rubric(task):
    rules = task["rubric"]
    if task["family"] not in ("saturation", "power_shift"):
        raise ValueError("unsupported nonlinear family")
    expected = 2 if task["family"] == "saturation" else 3
    if len(rules["parameter_bounds"]) != expected:
        raise ValueError("wrong bounds shape")
    for bounds in rules["parameter_bounds"]:
        low, high = map(number, bounds)
        if low >= high:
            raise ValueError("invalid parameter bounds")
    if number(rules["reference_sse"]) <= 0 or not 0 < number(rules["relative_sse_tolerance"]) <= .01:
        raise ValueError("invalid objective tolerance")
    if not 0 < number(rules["report_tolerance"]) <= .001:
        raise ValueError("invalid report tolerance")


def build_workspace(material, bundle, spec):
    material, bundle = Path(material), Path(bundle)
    task = {"schema_version": 1, "tool_version": __version__, **{k: spec[k] for k in
            ["family", "source_group", "split", "source", "units", "rubric", "title"]},
            "task_id": spec["id"], "workspace_format": 2}
    try:
        validate_rubric(task)
        read_points(material / "workspace/input/observations.csv")
        protocol = read_json(material / "workspace/input/protocol.json")
        if protocol["family"] != task["family"]:
            raise ValueError("protocol family mismatch")
        bundle.mkdir(parents=True)
        shutil.copytree(material / "workspace", bundle / "initial")
        shutil.copytree(material / "evaluation", bundle / "evaluation")
        write_json(bundle / "task.json", task)
    except (ValueError, KeyError, TypeError) as exc:
        raise EnvironmentFault("invalid scientific workspace: " + str(exc)) from exc
    return {"task_id": task["task_id"], "group": task["source_group"], "split": task["split"]}


def normalize_model(model, family):
    if not isinstance(model, dict) or not isinstance(model.get("parameters"), list):
        raise ValueError("model must contain a parameters list")
    p = [number(x) for x in model["parameters"]]
    kind = model.get("kind")
    if kind == "half_life" and family == "saturation" and len(p) == 2:
        if p[1] <= 0:
            raise ValueError("half life must be positive")
        p[1] = math.log(2) / p[1]
    elif kind == "power_exponent" and family == "power_shift" and len(p) == 3:
        if p[2] >= 0:
            raise ValueError("exponent must be negative")
        p[2] = -1 / p[2]
    elif kind != family:
        raise ValueError("unapproved model family; tables and executable expressions are not models")
    if len(p) != (2 if family == "saturation" else 3):
        raise ValueError("wrong parameter count")
    return p


def predict(family, p, x):
    if family == "saturation":
        return number(p[0] * -math.expm1(-p[1] * x))
    return number(p[0] * math.exp(-math.log(p[1] + x) / p[2]))


def _solve(a, b):
    a = [row[:] + [rhs] for row, rhs in zip(a, b)]
    n = len(b)
    for k in range(n):
        pivot = max(range(k, n), key=lambda i: abs(a[i][k]))
        a[k], a[pivot] = a[pivot], a[k]
        if abs(a[k][k]) < 1e-30:
            raise ValueError("singular normal equations")
        scale = a[k][k]
        a[k] = [x / scale for x in a[k]]
        for i in range(n):
            if i != k:
                scale = a[i][k]
                a[i] = [x - scale * y for x, y in zip(a[i], a[k])]
    return [row[-1] for row in a]


def fit_nonlinear(points, protocol):
    """Original damped Gauss-Newton in log parameters, selected only by observed SSE."""
    family = protocol["family"]
    sign = 1 if family == "saturation" else -1
    def params(z):
        return [sign * math.exp(z[0])] + [math.exp(v) for v in z[1:]]
    def evaluate(z, derivatives=False):
        p = params(z)
        residuals, jacobian = [], []
        for x, y in points:
            f = predict(family, p, x)
            residuals.append(f - y)
            if derivatives:
                if family == "saturation":
                    jacobian.append([f, p[0] * math.exp(-p[1] * x) * p[1] * x])
                else:
                    jacobian.append([f, -f * p[1] / (p[2] * (p[1] + x)),
                                     f * math.log(p[1] + x) / p[2]])
        return math.fsum(v * v for v in residuals), residuals, jacobian
    best = None
    for initial in protocol["starting_points"]:
        z = [math.log(abs(number(v))) for v in initial]
        damping = .001
        iterations = 0
        for iteration in range(1200):
            iterations = iteration + 1
            sse, residuals, j = evaluate(z, True)
            n = len(z)
            h = [[math.fsum(row[a] * row[b] for row in j) for b in range(n)] for a in range(n)]
            g = [math.fsum(row[a] * residual for row, residual in zip(j, residuals)) for a in range(n)]
            for i in range(n):
                h[i][i] += damping * max(h[i][i], 1e-15)
            try:
                step = _solve(h, [-v for v in g])
                candidate = [v + d for v, d in zip(z, step)]
                candidate_sse = evaluate(candidate)[0]
            except (ValueError, OverflowError, ZeroDivisionError):
                candidate_sse = math.inf
            if candidate_sse < sse:
                z = candidate
                damping = max(damping / 3, 1e-15)
                if max(abs(d) for d in step) < 1e-10:
                    break
            else:
                damping *= 10
                if damping > 1e18:
                    break
        sse = evaluate(z)[0]
        if best is None or sse < best["sse"]:
            best = {"kind": family, "parameters": params(z), "sse": sse, "iterations": iterations}
    return best


def write_report(workspace):
    workspace = Path(workspace)
    protocol = read_json(workspace / "input/protocol.json")
    model = read_json(workspace / "output/model.json")
    p = normalize_model(model, protocol["family"])
    with (workspace / "output/predictions.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["x", "y"])
        writer.writerows((x, predict(protocol["family"], p, x)) for x in protocol["report_x"])
    return {"path": "output/predictions.csv", "rows": len(protocol["report_x"])}


def grade_workspace(bundle, artifact, task):
    bundle, artifact = Path(bundle), Path(artifact)
    try:
        points = read_points(bundle / "initial/input/observations.csv")
        protocol = read_json(bundle / "initial/input/protocol.json")
    except (EnvironmentFault, OSError, ValueError, KeyError) as exc:
        return {"outcome": "environment_error", "score": None, "checks": [], "error": str(exc)}
    checks = []
    try:
        if artifact.is_symlink() or artifact.stat().st_size > 65536:
            raise ValueError("unsafe or oversized model artifact")
        p = normalize_model(read_json(artifact), task["family"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        return {"task_id": task["task_id"], "outcome": "agent_error", "score": 0,
                "checks": [{"name": "model_schema", "passed": False, "points": 0, "evidence": str(exc)}]}
    checks.append({"name": "model_schema", "passed": True, "points": 20, "evidence": p})
    physical = all(lo <= v <= hi for v, (lo, hi) in zip(p, task["rubric"]["parameter_bounds"]))
    checks.append({"name": "physical_parameters", "passed": physical, "points": 20 if physical else 0,
                   "evidence": {"parameters": p, "bounds": task["rubric"]["parameter_bounds"]}})
    try:
        residuals = [predict(task["family"], p, x) - y for x, y in points]
        sse = number(math.fsum(r * r for r in residuals))
        threshold = task["rubric"]["reference_sse"] * (1 + task["rubric"]["relative_sse_tolerance"])
        ok = sse <= threshold
        evidence = {"sse": sse, "threshold": threshold, "n": len(points)}
    except (ValueError, OverflowError, ZeroDivisionError) as exc:
        ok, evidence = False, str(exc)
    checks.append({"name": "certified_objective", "passed": ok, "points": 40 if ok else 0, "evidence": evidence})
    try:
        report = read_points(artifact.parent / "predictions.csv")
        tol = task["rubric"]["report_tolerance"]
        ok = len(report) == len(protocol["report_x"]) and all(
            x == expected_x and abs(y - predict(task["family"], p, x)) <= tol * max(1, abs(y))
            for (x, y), expected_x in zip(report, protocol["report_x"]))
        evidence = {"rows": len(report), "required_rows": len(protocol["report_x"])}
    except (EnvironmentFault, ValueError, OverflowError, ZeroDivisionError) as exc:
        ok, evidence = False, str(exc)
    checks.append({"name": "prediction_report", "passed": ok, "points": 20 if ok else 0, "evidence": evidence})
    return {"task_id": task["task_id"], "outcome": "success" if all(c["passed"] for c in checks) else "agent_error",
            "score": sum(c["points"] for c in checks), "checks": checks}


if __name__ == "__main__":
    protocol = read_json("input/protocol.json")
    model = fit_nonlinear(read_points("input/observations.csv"), protocol)
    Path("output").mkdir(exist_ok=True)
    write_json("output/model.json", model)
    write_report(Path.cwd())
    print("Fitted observed data and wrote model plus prediction report")
