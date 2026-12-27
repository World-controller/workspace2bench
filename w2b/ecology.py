"""CC0 multi-file ecological workspaces and independently recomputed grading."""
import ast
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import __version__
from .core import (AgentFault, EnvironmentFault, _no_links, coefficients, number,
                   read_json, write_json)

TEMPLATES = Path(__file__).resolve().parent / "templates"
SOURCE_ROOT = Path(__file__).resolve().parents[1] / "materials/open"
SOURCE_FILES = {"penguins": {"penguins.csv", "penguins_raw.csv", "LICENSE.txt", "UPSTREAM_README.md", "DESCRIPTION"},
                "portal": {"surveys.csv", "species.csv", "LICENSE.txt", "UPSTREAM_README.md"}}
CONSTANTS = {"clean.py": {"JOIN_KEY", "MASS_DIVISOR", "DROP_MISSING"}, "model.py": {"FIT_MODE"}, "pipeline.py": set()}


def table(path):
    path = Path(path)
    try:
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            raise EnvironmentFault("table is a symlink or exceeds the task size limit")
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise EnvironmentFault("cannot parse task table: " + type(exc).__name__) from exc
    if not reader.fieldnames or not rows or any(None in row or any(v is None for v in row.values()) for row in rows):
        raise EnvironmentFault("empty or malformed table")
    return rows


def validate_inputs(workspace):
    workspace = Path(workspace)
    _no_links(workspace)
    try:
        config = read_json(workspace / "config.json")
        observations, taxa = table(workspace / "data/observations.csv"), table(workspace / "data/taxa.csv")
        for key in ("x_column", "y_column", "group_column", "year_column"):
            if config[key] not in observations[0]:
                raise ValueError("missing observation column: " + key)
        if config["id_column"] != "__row__" and config["id_column"] not in observations[0]:
            raise ValueError("missing observation identifier")
        if config["taxa_key"] not in taxa[0] or "taxa" not in taxa[0]:
            raise ValueError("missing taxonomy join columns")
        if len({row[config["taxa_key"]] for row in taxa}) != len(taxa):
            raise ValueError("duplicate taxonomy keys")
        if not isinstance(config["include_taxa"], list) or len(config["years"]) != 2 or any(type(v) is not int for v in config["years"]) or config["years"][0] > config["years"][1]:
            raise ValueError("invalid selection protocol")
        return config, observations, taxa
    except (OSError, KeyError, TypeError, ValueError, csv.Error, UnicodeError) as exc:
        raise EnvironmentFault("invalid ecological workspace: " + str(exc)) from exc


def validate_rubric(task):
    if task["rubric"] != {"schema": 1, "relative_tolerance": 1e-7}:
        raise ValueError("unsupported ecological rubric")
    if task["source"].get("license") != "CC0-1.0" or task["source"].get("redistribution_allowed") is not True:
        raise ValueError("ecological task requires an explicit CC0 source")


def script_constants(path, config):
    """Allow edits to four declared literals; all executable AST stays fixed."""
    path = Path(path)
    name = path.name
    if name not in CONSTANTS or path.is_symlink() or path.stat().st_size > 20000:
        raise ValueError("unapproved script")
    # Parse bytes with Python's real encoding-cookie handling, as execution does.
    actual = compile(path.read_bytes(), str(path), "exec", flags=ast.PyCF_ONLY_AST)
    expected = ast.parse((TEMPLATES / name).read_text(encoding="utf-8"))
    values = {}
    for tree in (actual, expected):
        found = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in CONSTANTS[name]:
                key = node.targets[0].id
                if key in found:
                    raise ValueError("duplicate script constant")
                found[key] = ast.literal_eval(node.value)
                node.value = ast.Constant(value=None)
        if set(found) != CONSTANTS[name]:
            raise ValueError("missing script constants")
        if tree is actual:
            values = found
    if ast.dump(actual, include_attributes=False) != ast.dump(expected, include_attributes=False):
        raise ValueError("only the four declared constants may be repaired; arbitrary code is not executed")
    if name == "clean.py":
        if values["JOIN_KEY"] not in ("__wrong__", config["group_column"]):
            raise ValueError("unapproved join field")
        if type(values["MASS_DIVISOR"]) not in (int, float) or values["MASS_DIVISOR"] not in (1, 1000):
            raise ValueError("unapproved mass conversion")
        if type(values["DROP_MISSING"]) is not bool:
            raise ValueError("invalid missing-value policy")
    if name == "model.py" and values["FIT_MODE"] not in ("through_origin", "ols", "centered"):
        raise ValueError("unapproved model formulation")
    return values


def validate_scripts(workspace, config):
    workspace = Path(workspace)
    allowed = {"pipeline.py", "src/clean.py", "src/model.py"}
    scripts = {str(p.relative_to(workspace)) for p in workspace.rglob("*.py")
               if p.relative_to(workspace).parts[0] != "output"}
    if scripts != allowed:
        raise ValueError("unexpected Python module could shadow a validated import")
    if any(p.is_file() and p.suffix in (".pyc", ".so", ".pyd") for p in workspace.iterdir()):
        raise ValueError("unvalidated compiled module in import path")
    if any(p.name not in ("clean.py", "model.py", "__pycache__") for p in (workspace / "src").iterdir()):
        raise ValueError("unexpected source package entry")
    result = {}
    for name in CONSTANTS:
        path = workspace / (name if name == "pipeline.py" else "src/" + name)
        result.update(script_constants(path, config))
    return result


def prepare_materials(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("choose a new material destination")
    source_root = SOURCE_ROOT
    sources = read_json(source_root / "sources.json")
    if set(sources) != set(SOURCE_FILES):
        raise EnvironmentFault("unrecognized upstream source set")
    for name, info in sources.items():
        if set(info["files"]) != SOURCE_FILES[name]:
            raise EnvironmentFault("source filenames do not match the release allowlist")
        if info["license"] != "CC0-1.0" or info["redistribution_allowed"] is not True:
            raise EnvironmentFault("source is not explicitly redistributable")
        for filename, metadata in info["files"].items():
            data = (source_root / name / filename).read_bytes()
            if hashlib.sha256(data).hexdigest() != metadata["sha256"]:
                raise EnvironmentFault("public source checksum mismatch: " + name + "/" + filename)
        if "CC0 1.0 Universal" not in (source_root / name / "LICENSE.txt").read_text():
            raise EnvironmentFault("missing original CC0 dedication")
    definitions = [("penguins-2007", "penguins", [2007, 2007], "development"),
                   ("penguins-2008", "penguins", [2008, 2008], "development"),
                   ("portal-1977-1985", "portal", [1977, 1985], "heldout")]
    manifest = []
    for name, source_name, years, split in definitions:
        folder = destination / name
        work = folder / "workspace"
        (work / "data").mkdir(parents=True)
        (work / "src").mkdir()
        (work / "provenance").mkdir()
        if source_name == "penguins":
            shutil.copyfile(source_root / "penguins/penguins.csv", work / "data/observations.csv")
            species = {row["Species"] for row in table(source_root / "penguins/penguins_raw.csv")}
            with (work / "data/taxa.csv").open("w", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(["species", "scientific_name", "taxa"])
                for species_name in sorted(species):
                    writer.writerow([species_name.split()[0], re.search(r"\(([^)]+)\)", species_name).group(1), "Bird"])
            config = {"id_column": "__row__", "group_column": "species", "taxa_key": "species",
                      "year_column": "year", "x_column": "flipper_length_mm", "y_column": "body_mass_g",
                      "include_taxa": ["Bird"]}
        else:
            shutil.copyfile(source_root / "portal/surveys.csv", work / "data/observations.csv")
            shutil.copyfile(source_root / "portal/species.csv", work / "data/taxa.csv")
            config = {"id_column": "record_id", "group_column": "species_id", "taxa_key": "species_id",
                      "year_column": "year", "x_column": "hindfoot_length", "y_column": "weight",
                      "include_taxa": ["Rodent"]}
        config["years"] = years
        write_json(work / "config.json", config)
        for filename in ("clean.py", "model.py"):
            shutil.copyfile(TEMPLATES / filename, work / "src" / filename)
        shutil.copyfile(TEMPLATES / "pipeline.py", work / "pipeline.py")
        shutil.copyfile(source_root / source_name / "LICENSE.txt", work / "provenance/LICENSE.txt")
        write_json(work / "environment.json", {"python": ">=3.9", "runtime_dependencies": [],
                   "network_required": False, "tool_version": __version__})
        source = {"kind": "observed_cc0", "license": "CC0-1.0", "redistribution_allowed": True,
                  "code_license": "Apache-2.0", "task_instructions_license": "Apache-2.0",
                  **sources[source_name], "transformation": "Original observation bytes retained; penguin taxonomy derived from raw Species field; original pipeline and selection protocol added."}
        write_json(work / "provenance/source.json", source)
        (work / "README.md").write_text(
            "# Ecological workflow repair: " + name + "\n\n"
            "Repair src/clean.py and src/model.py, run pipeline.py, and deliver output/.\n"
            "Read config.json, both data tables and the supplied source files.\n"
            "Join taxa using the observation group_column; select the declared years and taxa.\n"
            "Drop rows missing x/y or with nonpositive/nonfinite measurements; do not fill with zero.\n"
            "Both predictors are millimetres and mass is already grams: do not divide mass by 1000.\n"
            "Fit an OLS line WITH an intercept separately for each taxon with >=3 rows and variable x.\n"
            "Acceptable FIT_MODE: ols or the equivalent centered representation.\n"
            "Submit cleaned.csv (record_id,group,x_mm,y_g), quality.json, model.json, metrics.json, "
            "predictions.csv (three min/mid/max x predictions per fitted group), and submitted_src/.\n"
            "The four repairable constants are JOIN_KEY, MASS_DIVISOR, DROP_MISSING and FIT_MODE.\n"
            "The tool runner validates the remaining executable AST before actually running Python.\n"
            "This bounded repair task does not measure unrestricted software synthesis.\n"
            "Keep data/config unchanged; do not access host files or evaluation material.\n", encoding="utf-8")
        spec = {"id": "cc0-" + name, "title": "CC0 multi-file ecology: " + name,
                "workspace_format": 3, "source_group": source_name, "split": split,
                "source": source, "units": {"x": "mm", "y": "g"},
                "rubric": {"schema": 1, "relative_tolerance": 1e-7}}
        write_json(folder / "material.json", spec)
        manifest.append({"material": name, "task_id": spec["id"], "group": source_name,
                         "split": split, "raw_rows": len(table(work / "data/observations.csv")), "years": years})
    write_json(destination / "split_manifest.json", {"unit": "upstream_project", "tasks": manifest,
               "note": "All Palmer years share one development group; all Portal variants remain heldout. Both sources were inspected during development; this is not a blind evaluation."})
    return manifest


def build_workspace(material, bundle, spec):
    material, bundle = Path(material), Path(bundle)
    config, _, _ = validate_inputs(material / "workspace")
    validate_scripts(material / "workspace", config)
    task = {"schema_version": 1, "tool_version": __version__, "task_id": spec["id"],
            **{k: spec[k] for k in ("workspace_format", "title", "source_group", "split", "source", "units", "rubric")}}
    validate_rubric(task)
    try:
        bundle.mkdir(parents=True)
        shutil.copytree(material / "workspace", bundle / "initial")
        write_json(bundle / "task.json", task)
    except OSError:
        if bundle.exists():
            shutil.rmtree(bundle)
        raise
    return {"task_id": task["task_id"], "source_group": task["source_group"], "split": task["split"]}


def run_pipeline(workspace):
    workspace = Path(workspace).resolve()
    config, _, _ = validate_inputs(workspace)
    validate_scripts(workspace, config)
    for cache in (workspace / "__pycache__", workspace / "src/__pycache__"):
        if cache.exists():
            shutil.rmtree(cache)
    started = time.monotonic()
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(workspace / "pipeline.py")],
                              cwd=workspace, env={"PATH": os.defpath, "PYTHONIOENCODING": "utf-8"},
                              capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired as exc:
        raise AgentFault("pipeline time budget exceeded") from exc
    if proc.returncode:
        raise AgentFault("pipeline exit {}: {}".format(proc.returncode, proc.stderr[-2000:]))
    return {"returncode": proc.returncode, "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:],
            "elapsed_seconds": time.monotonic() - started}


def expected_rows(workspace):
    """Independent scoring implementation; never import submitted modules."""
    config, records, taxa = validate_inputs(workspace)
    names = {row[config["taxa_key"]]: row["taxa"] for row in taxa}
    rows, reasons = {}, Counter()
    for index, record in enumerate(records, 1):
        if not config["years"][0] <= int(record[config["year_column"]]) <= config["years"][1]:
            reason = "outside_years"
        else:
            group = record[config["group_column"]].strip()
            if group not in names:
                reason = "unknown_taxon"
            elif config["include_taxa"] and names[group] not in config["include_taxa"]:
                reason = "not_target_taxon"
            elif any(record[c].strip() in ("", "NA") for c in (config["x_column"], config["y_column"])):
                reason = "missing_measurement"
            else:
                x, y = float(record[config["x_column"]]), float(record[config["y_column"]])
                if not all(map(math.isfinite, (x, y))):
                    reason = "nonfinite_measurement"
                elif min(x, y) <= 0:
                    reason = "nonpositive_measurement"
                else:
                    key = str(index) if config["id_column"] == "__row__" else record[config["id_column"]]
                    if key in rows:
                        raise EnvironmentFault("duplicate retained record identifiers")
                    rows[key] = (group, x, y)
                    continue
        reasons[reason] += 1
    quality = {"raw_rows": len(records), "retained_rows": len(rows), "dropped_rows": len(records) - len(rows),
               "reasons": dict(sorted(reasons.items()))}
    return config, rows, quality


def reference_models(rows):
    groups = defaultdict(list)
    for group, x, y in rows.values():
        groups[group].append((x, y))
    fits = {}
    for group, points in groups.items():
        n = len(points)
        if n < 3 or len({x for x, _ in points}) < 2:
            continue
        sx, sy = math.fsum(x for x, _ in points), math.fsum(y for _, y in points)
        a = (math.fsum(x * y for x, y in points) - sx * sy / n) / (math.fsum(x * x for x, _ in points) - sx * sx / n)
        b = (sy - a * sx) / n
        fits[group] = (a, b, points)
    if not fits:
        raise EnvironmentFault("source provides no identifiable OLS group")
    return fits


def near(actual, expected, tol=1e-7):
    return abs(number(actual) - expected) <= tol * max(1, abs(expected))


def grade_workspace(bundle, artifact, task):
    artifact = Path(artifact)
    config, expected, quality = expected_rows(Path(bundle) / "initial")
    fits = reference_models(expected)
    output = artifact.parent
    checks = []
    def check(name, points, operation):
        try:
            evidence = operation()
            passed = True
        except (EnvironmentFault, OSError, KeyError, TypeError, ValueError, SyntaxError, OverflowError, ZeroDivisionError, RecursionError) as exc:
            passed, evidence = False, str(exc)
        checks.append({"name": name, "passed": passed, "points": points if passed else 0, "evidence": evidence})
    def require(ok, message):
        if not ok:
            raise ValueError(message)
    try:
        _no_links(output)
    except EnvironmentFault as exc:
        return {"task_id": task["task_id"], "outcome": "agent_error", "score": 0,
                "checks": [{"name": "artifact_tree", "passed": False, "points": 0, "evidence": str(exc)}]}
    def cleaning():
        observed = table(output / "cleaned.csv")
        require(set(observed[0]) == {"record_id", "group", "x_mm", "y_g"}, "invalid cleaned table schema")
        require(len(observed) == len(expected) and len({r["record_id"] for r in observed}) == len(observed), "missing/duplicate cleaned rows")
        for row in observed:
            group, x, y = expected[row["record_id"]]
            require(row["group"] == group and near(float(row["x_mm"]), x) and near(float(row["y_g"]), y), "cleaned measurements differ from licensed source or declared units")
        return {"retained_rows": len(observed), "raw_rows": quality["raw_rows"]}
    def quality_check():
        actual = read_json(output / "quality.json")
        require(isinstance(actual, dict) and isinstance(actual.get("reasons"), dict), "invalid quality object shape")
        require(all(type(actual[k]) is int for k in ("raw_rows", "retained_rows", "dropped_rows")), "quality counts must be integers")
        require(all(type(v) is int for v in actual["reasons"].values()) and actual == quality, "incorrect data-quality accounting")
        return actual
    def repaired():
        values = {}
        for name in ("clean.py", "model.py"):
            values.update(script_constants(output / "submitted_src" / name, config))
        require(values["JOIN_KEY"] == config["group_column"] and values["MASS_DIVISOR"] == 1 and values["DROP_MISSING"] is True and values["FIT_MODE"] in ("ols", "centered"), "required script behavior not repaired")
        return values
    def models():
        actual = read_json(artifact)["models"]
        require(isinstance(actual, dict) and set(actual) == set(fits), "wrong fitted group set")
        result = {}
        for group, (ref_a, ref_b, points) in fits.items():
            a, b = coefficients(actual[group])
            sse = math.fsum((a * x + b - y) ** 2 for x, y in points)
            reference = math.fsum((ref_a * x + ref_b - y) ** 2 for x, y in points)
            require(math.isfinite(sse) and sse <= reference * (1 + task["rubric"]["relative_tolerance"]) + 1e-8, "OLS objective not reached for " + group)
            result[group] = {"n": len(points), "sse": sse, "reference_sse": reference}
        return result
    def predictions():
        actual_models = read_json(artifact)["models"]
        report = table(output / "predictions.csv")
        require(set(report[0]) == {"group", "x_mm", "y_g"} and len(report) == len(fits) * 3, "incomplete prediction report")
        seen = set()
        for row in report:
            group = row["group"]
            points = fits[group][2]
            low, high = min(x for x, _ in points), max(x for x, _ in points)
            x = float(row["x_mm"])
            choices = [low, (low + high) / 2, high]
            index = next((i for i, value in enumerate(choices) if near(x, value)), None)
            require(index is not None and (group, index) not in seen, "duplicate or unrequested prediction point")
            seen.add((group, index))
            a, b = coefficients(actual_models[group])
            require(near(float(row["y_g"]), a * x + b), "prediction not consistent with submitted model")
        return {"rows": len(report), "groups": len(fits)}
    def metric_check():
        metrics = read_json(output / "metrics.json")
        actual = read_json(artifact)["models"]
        require(set(metrics) == set(fits), "wrong metrics group set")
        for group, (_, _, points) in fits.items():
            a, b = coefficients(actual[group])
            sse = math.fsum((a * x + b - y) ** 2 for x, y in points)
            entry = metrics[group]
            require(type(entry["n"]) is int and entry["n"] == len(points) and near(entry["sse"], sse) and near(entry["rmse"], math.sqrt(sse / len(points))), "fabricated or incorrect metrics")
        return {"groups": len(metrics)}
    for name, points, operation in [("source_faithful_cleaning", 25, cleaning), ("quality_accounting", 10, quality_check),
                                    ("script_repairs", 15, repaired), ("per_group_ols", 30, models),
                                    ("prediction_report", 10, predictions), ("metric_consistency", 10, metric_check)]:
        check(name, points, operation)
    return {"task_id": task["task_id"], "outcome": "success" if all(c["passed"] for c in checks) else "agent_error",
            "score": sum(c["points"] for c in checks), "checks": checks}
