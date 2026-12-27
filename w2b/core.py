"""Task packaging, owned-workspace reset, execution and evidence-based scoring."""

import csv
import json
import math
import os
import signal
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__


class EnvironmentFault(Exception):
    pass


class ScoringFault(Exception):
    pass


class AgentFault(Exception):
    pass


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key: " + key)
        obj[key] = value
    return obj


def decode_json(text):
    def invalid_constant(value):
        raise ValueError("non-finite JSON constant: " + value)

    return json.loads(text,
                      object_pairs_hook=_unique_object,
                      parse_constant=invalid_constant)


def read_json(path):
    return decode_json(Path(path).read_text(encoding="utf-8"))


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2,
                                    allow_nan=False) + "\n", encoding="utf-8")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a finite number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError("number out of range") from exc
    if not math.isfinite(value):
        raise ValueError("expected a finite number")
    return value


def read_points(path):
    try:
        if Path(path).is_symlink():
            raise ValueError("CSV symlinks are not supported")
        with Path(path).open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != ["x", "y"]:
                raise ValueError("CSV header must be x,y")
            points = []
            for row in reader:
                if None in row or row["x"] is None or row["y"] is None:
                    raise ValueError("CSV row has missing or extra cells")
                x, y = float(row["x"]), float(row["y"])
                if not math.isfinite(x) or not math.isfinite(y):
                    raise ValueError("CSV contains non-finite values")
                points.append((x, y))
        if len(points) < 2 or len({x for x, _ in points}) < 2:
            raise ValueError("need at least two distinct x values")
        return points
    except (OSError, UnicodeError, csv.Error, TypeError, ValueError) as exc:
        raise EnvironmentFault(str(exc)) from exc


def _no_links(root):
    root = Path(root)
    if root.is_symlink():
        raise EnvironmentFault("symlink paths are not supported: " + str(root))
    if root.exists():
        for path in root.rglob("*"):
            if path.is_symlink():
                raise EnvironmentFault("symlink in managed tree: " + str(path))


def load_task(bundle):
    bundle = Path(bundle)
    _no_links(bundle)
    try:
        task = read_json(bundle / "task.json")
    except (OSError, UnicodeError, ValueError) as exc:
        raise EnvironmentFault("cannot read task.json: " + str(exc)) from exc
    try:
        if task["schema_version"] != 1:
            raise ValueError("unsupported task schema")
        if not isinstance(task["task_id"], str) or not task["task_id"]:
            raise ValueError("missing task id")
        rules = task["rubric"]
        if task.get("workspace_format") == 4:
            from .geophysical import validate_rubric
            validate_rubric(task)
        elif task.get("workspace_format") == 3:
            from .ecology import validate_rubric
            validate_rubric(task)
        elif task.get("workspace_format") == 2:
            from .science import validate_rubric
            validate_rubric(task)
        else:
            limit = number(rules["max_validation_rmse"])
            low, high = [number(x) for x in rules["slope_bounds"]]
            if limit <= 0 or low >= high:
                raise ValueError("invalid scoring limits")
        if not isinstance(task["source"], dict) or not task["source"].get("license"):
            raise ValueError("source license required")
    except (KeyError, TypeError, ValueError) as exc:
        raise ScoringFault("invalid task/rubric: " + str(exc)) from exc
    return task


def build(material, bundle):
    """Create a task from a material directory; never overwrite a bundle."""
    material, bundle = Path(material), Path(bundle)
    _no_links(material)
    if material.resolve() in bundle.resolve().parents:
        raise EnvironmentFault("bundle must not modify the material tree")
    if bundle.exists() or bundle.is_symlink():
        raise EnvironmentFault("bundle destination already exists")
    try:
        spec = read_json(material / "material.json")
        task_id = spec["id"]
        if (not isinstance(task_id, str) or not task_id or
                any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in task_id)):
            raise ValueError("material id must be lowercase letters, numbers, - or _")
        task = {"schema_version": 1, "tool_version": __version__,
                "task_id": task_id, "title": spec["title"],
                "source": spec["source"], "units": spec["units"],
                "rubric": spec["rubric"]}
    except (OSError, UnicodeError, KeyError, TypeError, ValueError) as exc:
        raise EnvironmentFault("invalid material: " + str(exc)) from exc
    if spec.get("workspace_format") == 4:
        from .geophysical import build_workspace
        return build_workspace(material, bundle, spec)
    if spec.get("workspace_format") == 3:
        from .ecology import build_workspace
        return build_workspace(material, bundle, spec)
    if spec.get("workspace_format") == 2:
        from .science import build_workspace
        return build_workspace(material, bundle, spec)
    train = read_points(material / "train.csv")
    validation = read_points(material / "validation.csv")
    if set(x for x, _ in train) & set(x for x, _ in validation):
        raise EnvironmentFault("train and validation x values must be disjoint")
    bundle.mkdir(parents=True)
    try:
        (bundle / "initial" / "input").mkdir(parents=True)
        (bundle / "evaluation").mkdir()
        shutil.copyfile(material / "train.csv", bundle / "initial/input/train.csv")
        shutil.copyfile(material / "validation.csv", bundle / "evaluation/validation.csv")
        write_json(bundle / "task.json", task)
        load_task(bundle)
        (bundle / "initial/TASK.md").write_text(
            "# " + task["title"] + "\n\n"
            "Fit y = slope*x + intercept from input/train.csv.\n"
            "Write output/model.json using one of these representations:\n"
            '- {"kind":"affine","slope":a,"intercept":b}\n'
            '- {"kind":"centered","slope":a,"x0":c,"y0":d}: y=a*(x-c)+d\n'
            '- {"kind":"polynomial","coefficients":[b,a]} (ascending powers).\n'
            "Trailing zero polynomial coefficients are accepted.\n\n"
            "Units: " + json.dumps(task["units"], ensure_ascii=False) + "\n"
            "Rubric: " + json.dumps(task["rubric"], ensure_ascii=False) + "\n"
            "Score: valid model 20 + physical slope bounds 20 + validation RMSE 60.\n"
            "All checks must pass for task success; partial points are retained.\n"
            "Validation observations are outside the initial workspace.\n",
            encoding="utf-8")
        (bundle / "initial/solution.py").write_text(
            '"""Implement your solver; use only the supplied training observations."""\n'
            'raise SystemExit("TODO: read input/train.csv and write output/model.json")\n',
            encoding="utf-8")
    except Exception:
        shutil.rmtree(bundle)
        raise
    return {"task_id": task_id, "train_rows": len(train),
            "validation_rows": len(validation), "source": task["source"]}


def reset(bundle, workspace):
    """Reset only an explicitly owned workspace. Existing unowned data is refused."""
    bundle, workspace = Path(bundle), Path(workspace)
    task = load_task(bundle)
    if task.get("workspace_format") == 4:
        from .geophysical import validate_inputs
        validate_inputs(bundle / "initial")
    elif task.get("workspace_format") == 3:
        from .ecology import validate_inputs
        validate_inputs(bundle / "initial")
    else:
        read_points(bundle / ("initial/input/observations.csv" if task.get("workspace_format") == 2 else "initial/input/train.csv"))
    _no_links(workspace)
    bp, wp = bundle.resolve(), workspace.resolve()
    if bp == wp or bp in wp.parents or wp in bp.parents:
        raise EnvironmentFault("bundle and workspace must be separate trees")
    owner = {"schema_version": 1, "task_id": task["task_id"], "owner": "workspace2bench"}
    if workspace.exists():
        if not workspace.is_dir():
            raise EnvironmentFault("workspace is not a directory")
        try:
            existing = read_json(workspace / ".w2b-owner.json")
        except (OSError, UnicodeError, ValueError) as exc:
            raise EnvironmentFault("refusing to reset unowned directory") from exc
        if existing != owner:
            raise EnvironmentFault("workspace owner/task mismatch")
    else:
        workspace.mkdir(parents=True)
        write_json(workspace / ".w2b-owner.json", owner)
    for child in workspace.iterdir():
        if child.name == ".w2b-owner.json":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(bundle / "initial", workspace, dirs_exist_ok=True)
    return {"task_id": task["task_id"], "workspace": str(workspace)}


def coefficients(model):
    """Normalize algebraically equivalent affine forms without eval or code execution."""
    if not isinstance(model, dict):
        raise ValueError("model must be an object")
    kind = model.get("kind")
    if kind == "affine":
        a, b = number(model["slope"]), number(model["intercept"])
    elif kind == "centered":
        a = number(model["slope"])
        b = number(model["y0"]) - a * number(model["x0"])
    elif kind == "polynomial":
        c = model["coefficients"]
        if not isinstance(c, list) or not 2 <= len(c) <= 16:
            raise ValueError("polynomial needs 2..16 coefficients")
        c = [number(x) for x in c]
        if any(x != 0 for x in c[2:]):
            raise ValueError("only affine-equivalent polynomials are allowed")
        b, a = c[:2]
    else:
        raise ValueError("unknown model kind")
    return number(a), number(b)


def grade(bundle, artifact):
    """Return agent mistakes as scores, infrastructure/rubric faults as separate outcomes."""
    try:
        task = load_task(bundle)
        if task.get("workspace_format") == 4:
            from .geophysical import grade_workspace
            return grade_workspace(bundle, artifact, task)
        if task.get("workspace_format") == 3:
            from .ecology import grade_workspace
            return grade_workspace(bundle, artifact, task)
        if task.get("workspace_format") == 2:
            from .science import grade_workspace
            return grade_workspace(bundle, artifact, task)
        points = read_points(Path(bundle) / "evaluation/validation.csv")
    except (EnvironmentFault, ScoringFault) as exc:
        return {"outcome": "scoring_fault" if isinstance(exc, ScoringFault)
                else "environment_error", "score": None, "checks": [], "error": str(exc)}
    checks = []
    try:
        artifact = Path(artifact)
        if artifact.is_symlink():
            raise ValueError("model artifact must not be a symlink")
        if artifact.stat().st_size > 65536:
            raise ValueError("model artifact exceeds 64 KiB")
        a, b = coefficients(read_json(artifact))
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        return {"outcome": "agent_error", "score": 0,
                "checks": [{"name": "model_schema", "passed": False,
                            "points": 0, "evidence": str(exc)}]}
    checks.append({"name": "model_schema", "passed": True, "points": 20,
                   "evidence": {"normalized_slope": a, "normalized_intercept": b}})
    low, high = task["rubric"]["slope_bounds"]
    physical = low <= a <= high
    checks.append({"name": "physical_slope", "passed": physical,
                   "points": 20 if physical else 0,
                   "evidence": {"slope": a, "allowed": [low, high]}})
    try:
        errors = [a * x + b - y for x, y in points]
        if not all(math.isfinite(x) for x in errors):
            raise ValueError("prediction overflow")
        rmse = math.hypot(*errors) / math.sqrt(len(errors))
        if not math.isfinite(rmse):
            raise ValueError("RMSE overflow")
    except (ValueError, OverflowError) as exc:
        checks.append({"name": "validation_rmse", "passed": False,
                       "points": 0, "evidence": str(exc)})
    else:
        limit = task["rubric"]["max_validation_rmse"]
        passed = rmse <= limit
        checks.append({"name": "validation_rmse", "passed": passed,
                       "points": 60 if passed else 0,
                       "evidence": {"rmse": rmse, "limit": limit,
                                    "n": len(points), "residuals": errors}})
    return {"task_id": task["task_id"],
            "outcome": "success" if all(c["passed"] for c in checks) else "agent_error",
            "score": sum(c["points"] for c in checks), "checks": checks}


class Recorder:
    def __init__(self, path, run_id):
        self.path, self.run_id = Path(path), run_id
        self.seq = 0
        if self.path.is_symlink():
            raise EnvironmentFault("trace path is a symlink")

    def emit(self, event, **fields):
        self.seq += 1
        row = {"seq": self.seq, "run_id": self.run_id, "event": event,
               "timestamp": datetime.now(timezone.utc).isoformat(), **fields}
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def run(bundle, workspace, run_root, command, role="reference", model_id=None, timeout=30):
    bundle, workspace, run_root = Path(bundle), Path(workspace), Path(run_root)
    task = load_task(bundle)
    if role not in ("reference", "scripted_baseline", "agent"):
        raise ValueError("invalid execution role")
    if role == "agent" and (not isinstance(model_id, str) or not model_id.strip()):
        raise ValueError("agent runs require a declared model_id")
    if not command or not all(isinstance(c, str) and c for c in command):
        raise ValueError("command must be a nonempty argv list")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if run_root.resolve() == workspace.resolve() or workspace.resolve() in run_root.resolve().parents:
        raise EnvironmentFault("run archives must be outside the resettable workspace")
    if run_root.resolve() == bundle.resolve() or bundle.resolve() in run_root.resolve().parents:
        raise EnvironmentFault("run archives must be outside the task bundle")
    _no_links(workspace)
    try:
        owner = read_json(workspace / ".w2b-owner.json")
        if owner != {"schema_version": 1, "task_id": task["task_id"], "owner": "workspace2bench"}:
            raise ValueError("workspace owner/task mismatch")
    except (OSError, UnicodeError, ValueError) as exc:
        raise EnvironmentFault("reset workspace before running: " + str(exc)) from exc
    # Do not grade a stale output left by an earlier execution.
    output = workspace / "output"
    if output.exists():
        if output.is_dir():
            shutil.rmtree(output)
        else:
            output.unlink()
    _no_links(run_root)
    run_id = uuid.uuid4().hex
    archive = run_root / run_id
    archive.mkdir(parents=True)
    shutil.copytree(bundle, archive / "task_snapshot")
    recorder = Recorder(archive / "trace.jsonl", run_id)
    meta = {"schema_version": 1, "tool_version": __version__, "run_id": run_id,
            "task_id": task["task_id"], "role": role, "model_id": model_id,
            "command": command, "timeout_seconds": timeout,
            "task_snapshot": "task_snapshot", "token_usage": None,
            "token_note": "not measured by harness; consult external Agent logs if applicable"}
    recorder.emit("run_start", **meta)
    env = os.environ.copy()
    code_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = code_root + os.pathsep + env.get("PYTHONPATH", "")
    started = time.monotonic()
    try:
        if task.get("workspace_format") == 4:
            from .geophysical import validate_inputs
            validate_inputs(workspace)
        elif task.get("workspace_format") == 3:
            from .ecology import validate_inputs
            validate_inputs(workspace)
        else:
            read_points(workspace / ("input/observations.csv" if task.get("workspace_format") == 2 else "input/train.csv"))
        recorder.emit("tool_call", tool="subprocess", arguments={"argv": command, "cwd": str(workspace.resolve())})
        with subprocess.Popen(command, cwd=workspace, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=os.name == "posix") as proc:
            try:
                raw_stdout, raw_stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                raw_stdout, raw_stderr = proc.communicate()
                raise subprocess.TimeoutExpired(command, timeout, output=raw_stdout, stderr=raw_stderr)
        stdout = raw_stdout.decode("utf-8", errors="replace")
        stderr = raw_stderr.decode("utf-8", errors="replace")
        recorder.emit("tool_result", tool="subprocess", returncode=proc.returncode,
                      stdout=stdout, stderr=stderr)
        (archive / "stdout.txt").write_text(stdout, encoding="utf-8")
        (archive / "stderr.txt").write_text(stderr, encoding="utf-8")
        if proc.returncode:
            result = {"outcome": "agent_error", "score": 0, "checks": [],
                      "error": "solver exited nonzero", "returncode": proc.returncode}
        else:
            try:
                _no_links(workspace)
                if output.exists():
                    if not output.is_dir():
                        raise AgentFault("output must be a directory")
                    shutil.copytree(output, archive / "artifacts")
                result = grade(archive / "task_snapshot", archive / "artifacts/model.json")
            except (EnvironmentFault, AgentFault) as exc:
                result = {"outcome": "agent_error", "score": 0, "checks": [], "error": str(exc)}
    except EnvironmentFault as exc:
        recorder.emit("preflight_error", error=str(exc))
        result = {"outcome": "environment_error", "score": None, "checks": [], "error": str(exc)}
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.output or b"").decode("utf-8", errors="replace")
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
        (archive / "stdout.txt").write_text(stdout, encoding="utf-8")
        (archive / "stderr.txt").write_text(stderr, encoding="utf-8")
        recorder.emit("tool_result", tool="subprocess", error="time budget exceeded",
                      stdout=stdout, stderr=stderr)
        result = {"outcome": "agent_error", "score": 0, "checks": [], "error": "time budget exceeded"}
    except OSError as exc:
        recorder.emit("tool_result", tool="subprocess", error=str(exc))
        result = {"outcome": "environment_error", "score": None, "checks": [], "error": str(exc)}
    elapsed = time.monotonic() - started
    write_json(archive / "grade.json", result)
    recorder.emit("grade", result=result)
    meta.update({"elapsed_seconds": elapsed, "result": result})
    write_json(archive / "run.json", meta)
    recorder.emit("run_end", outcome=result["outcome"], elapsed_seconds=elapsed)
    return {"archive": str(archive), **meta}


def verify_archive(archive):
    """Check recorded evidence and independently regrade every claimed success.

    This detects incomplete or contradictory local records. It is not a signature
    or an authenticity guarantee against a process able to rewrite all evidence.
    """
    archive = Path(archive)
    try:
        meta = read_json(archive / "run.json")
        if isinstance(meta, dict) and meta.get("schema_version") == 2:
            from .harness import verify_harness_archive
            return verify_harness_archive(archive, meta)
        stored_grade = read_json(archive / "grade.json")
        events = [decode_json(line) for line in
                  (archive / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
        if not isinstance(meta, dict) or not isinstance(stored_grade, dict):
            raise ValueError("run and grade must be objects")
        run_id = meta["run_id"]
        if not isinstance(run_id, str) or run_id != archive.name:
            raise ValueError("run_id does not match archive directory")
        if meta["schema_version"] != 1 or meta["task_snapshot"] != "task_snapshot":
            raise ValueError("unsupported run schema or task snapshot path")
        if meta["role"] not in ("reference", "scripted_baseline", "agent"):
            raise ValueError("invalid recorded role")
        if meta["role"] == "agent" and (not isinstance(meta["model_id"], str) or
                                         not meta["model_id"].strip()):
            raise ValueError("Agent model identity is missing")
        if not isinstance(meta["command"], list) or not meta["command"] or not all(
                isinstance(x, str) and x for x in meta["command"]):
            raise ValueError("invalid recorded command")
        if number(meta["timeout_seconds"]) <= 0 or number(meta["elapsed_seconds"]) < 0:
            raise ValueError("invalid recorded timing")
        if not events or not all(isinstance(e, dict) for e in events):
            raise ValueError("trace is empty or malformed")
        for index, event in enumerate(events, 1):
            if type(event["seq"]) is not int or event["seq"] != index or event["run_id"] != run_id:
                raise ValueError("trace sequence or run_id mismatch")
        names = [e["event"] for e in events]
        normal = ["run_start", "tool_call", "tool_result", "grade", "run_end"]
        preflight = ["run_start", "preflight_error", "grade", "run_end"]
        if names not in (normal, preflight):
            raise ValueError("incomplete or invalid trace event chain")
        fields = ("schema_version", "tool_version", "run_id", "task_id", "role", "model_id",
                  "command", "timeout_seconds", "task_snapshot", "token_usage", "token_note")
        if any(events[0][field] != meta[field] for field in fields):
            raise ValueError("run_start metadata does not match run.json")
        if meta["result"] != stored_grade or events[-2]["result"] != stored_grade:
            raise ValueError("run, grade and trace results disagree")
        outcome = stored_grade["outcome"]
        if outcome not in ("success", "agent_error", "environment_error", "scoring_fault"):
            raise ValueError("unknown recorded outcome")
        if events[-1]["outcome"] != outcome or events[-1]["elapsed_seconds"] != meta["elapsed_seconds"]:
            raise ValueError("run_end does not match run.json")
        score = stored_grade["score"]
        if outcome in ("environment_error", "scoring_fault"):
            if score is not None:
                raise ValueError("infrastructure failures must have null scores")
        elif not 0 <= number(score) <= 100:
            raise ValueError("invalid recorded score")
        task = read_json(archive / "task_snapshot/task.json")
        if task["task_id"] != meta["task_id"]:
            raise ValueError("task snapshot and run task_id disagree")
        if "task_id" in stored_grade and stored_grade["task_id"] != meta["task_id"]:
            raise ValueError("grade task_id mismatch")
        if names == preflight:
            if outcome != "environment_error":
                raise ValueError("preflight failure cannot be a successful execution")
        else:
            call, returned = events[1], events[2]
            if call["tool"] != "subprocess" or returned["tool"] != "subprocess":
                raise ValueError("unexpected recorded tool")
            if call["arguments"]["argv"] != meta["command"]:
                raise ValueError("recorded tool command mismatch")
            if "returncode" in returned and type(returned["returncode"]) is not int:
                raise ValueError("invalid recorded return code")
            if "returncode" not in returned and not returned.get("error"):
                raise ValueError("tool result has no completion evidence")
            for channel in ("stdout", "stderr"):
                log = archive / (channel + ".txt")
                if channel in returned:
                    if log.read_text(encoding="utf-8") != returned[channel]:
                        raise ValueError(channel + " disagrees with trace")
                elif log.exists():
                    raise ValueError(channel + " file has no corresponding trace evidence")
            if outcome == "success" and (returned.get("returncode") != 0 or returned.get("error")):
                raise ValueError("failed tool execution cannot be declared successful")
        if outcome == "success":
            fresh = grade(archive / "task_snapshot", archive / "artifacts/model.json")
            if fresh["outcome"] != "success" or fresh != stored_grade:
                raise ValueError("archived artifact does not reproduce the claimed success")
        return meta, events
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise EnvironmentFault("unverified archive {}: {}".format(archive.name, exc)) from exc


def export(run_root, destination):
    """Fail closed on incomplete evidence; independently check successful artifacts."""
    run_root, destination = Path(run_root), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("export destination already exists")
    _no_links(run_root)
    records = []
    for archive in discover_archives(run_root):
        meta, events = verify_archive(archive)
        source = read_json(archive / "task_snapshot/task.json")["source"]
        records.append({"task_id": meta["task_id"], "run_id": meta["run_id"],
                        "role": meta["role"], "model_id": meta["model_id"],
                        "result": meta["result"], "events": events,
                        "verified_success": meta["result"]["outcome"] == "success",
                        "agent_training_eligible": meta["role"] == "agent" and
                        meta["result"]["outcome"] == "success" and
                        source.get("redistribution_allowed", True)})
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        for row in records:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    return {"records": len(records), "agent_training_eligible":
            sum(r["agent_training_eligible"] for r in records)}


def discover_archives(run_root):
    """Discover incomplete runs as well as complete metadata; never lose failures."""
    run_root = Path(run_root)
    if not run_root.is_dir():
        raise EnvironmentFault("run root must be an existing directory")
    _no_links(run_root)
    markers = {"run.json", "trace.jsonl", "grade.json", "task_snapshot", "artifacts"}
    archives = []
    for child in sorted(run_root.iterdir()):
        if not child.is_dir():
            continue
        names = {p.name for p in child.iterdir()}
        is_run_id = len(child.name) == 32 and all(c in "0123456789abcdef" for c in child.name)
        if not names.intersection(markers) and not is_run_id:
            continue
        if not (child / "run.json").is_file():
            raise EnvironmentFault("unverified archive {}: missing run.json".format(child.name))
        archives.append(child)
    return archives
