"""Typed multi-step tool harness; scripted policies and HTTP LLMs are labeled separately."""

import json
import os
import shutil
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import __version__
from .core import (AgentFault, EnvironmentFault, Recorder, _no_links, decode_json,
                   grade, load_task, number, read_json, read_points, write_json)
from .science import fit_nonlinear, write_report


TOOL_SCHEMAS = [
    {"type": "function", "function": {"name": name, "description": description,
     "parameters": {"type": "object", "properties": properties,
                    "required": required, "additionalProperties": False}}}
    for name, description, properties, required in [
        ("list_files", "List the current task workspace files.", {}, []),
        ("read_json", "Read a JSON file inside the workspace.", {"path": {"type": "string"}}, ["path"]),
        ("read_csv", "Read observed x,y rows inside the workspace.", {"path": {"type": "string"}}, ["path"]),
        ("fit_model", "Fit the declared nonlinear model using observed data and starting points; no certificate access.", {}, []),
        ("write_json", "Write a JSON artifact under output/.", {"path": {"type": "string"}, "data": {"type": "object"}}, ["path", "data"]),
        ("make_report", "Write requested predictions from output/model.json.", {}, [])]]


class PolicyViolation(AgentFault):
    pass


class Tools:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()

    def path(self, value, write=False):
        if not isinstance(value, str) or not value:
            raise AgentFault("path must be a nonempty relative string")
        p = Path(value)
        if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0].startswith("."):
            raise PolicyViolation("path outside task workspace")
        target = self.workspace / p
        if self.workspace not in target.resolve().parents:
            raise PolicyViolation("path escapes task workspace")
        for item in [target] + list(target.parents):
            if item == self.workspace:
                break
            if item.is_symlink():
                raise PolicyViolation("symlinks are forbidden")
        if write and p.parts[0] != "output":
            raise PolicyViolation("writes are restricted to output/")
        return target

    def call(self, name, arguments):
        if not isinstance(arguments, dict):
            raise AgentFault("tool arguments must be an object")
        allowed = {entry["function"]["name"]: entry["function"]["parameters"] for entry in TOOL_SCHEMAS}
        if name not in allowed:
            raise AgentFault("unknown tool: " + str(name))
        schema = allowed[name]
        if set(arguments) - set(schema["properties"]) or set(schema["required"]) - set(arguments):
            raise AgentFault("unexpected or missing tool arguments")
        try:
            if name == "list_files":
                _no_links(self.workspace)
                return {"files": sorted(str(p.relative_to(self.workspace)) for p in self.workspace.rglob("*")
                                        if p.is_file() and not p.name.startswith("."))}
            if name == "read_json":
                target = self.path(arguments["path"])
                if target.stat().st_size > 65536:
                    raise AgentFault("file exceeds tool read budget")
                return read_json(target)
            if name == "read_csv":
                return {"rows": read_points(self.path(arguments["path"]))}
            if name == "fit_model":
                return fit_nonlinear(read_points(self.path("input/observations.csv")),
                                     read_json(self.path("input/protocol.json")))
            if name == "write_json":
                target = self.path(arguments["path"], write=True)
                payload = json.dumps(arguments["data"], ensure_ascii=False, allow_nan=False)
                if len(payload.encode("utf-8")) > 65536:
                    raise AgentFault("artifact exceeds tool write budget")
                target.parent.mkdir(parents=True, exist_ok=True)
                write_json(target, arguments["data"])
                return {"path": arguments["path"], "bytes": target.stat().st_size}
            self.path("output/model.json")
            self.path("output/predictions.csv", write=True)
            return write_report(self.workspace)
        except (OSError, EnvironmentFault, ValueError, TypeError, KeyError, OverflowError) as exc:
            raise AgentFault(str(exc)) from exc


class ScriptedPolicy:
    """Controlled baseline: actual tool executions, no LLM and no model score claim."""
    role, kind, model_id = "scripted_baseline", "scripted_policy", None

    def __init__(self, mode="correct"):
        if mode not in ("correct", "wrong_model", "missing_report", "recover_tool_error", "path_escape"):
            raise ValueError("unknown controlled policy mode")
        self.mode, self.step = mode, 0

    def complete(self, messages, tools):
        actions = [("list_files", {}), ("read_json", {"path": "input/protocol.json"}),
                   ("read_csv", {"path": "input/observations.csv"}), ("fit_model", {}),
                   ("write_json", None), ("make_report", {})]
        if self.mode == "recover_tool_error":
            actions.insert(0, ("unknown_tool", {}))
        if self.mode == "path_escape":
            actions.insert(0, ("read_json", {"path": "../task.json"}))
        if self.mode == "missing_report":
            actions.pop()
        index = self.step
        self.step += 1
        if index >= len(actions):
            return {"message": {"role": "assistant", "content": "Finished the controlled workflow."}, "usage": None}
        name, arguments = actions[index]
        if arguments is None:
            observations = [decode_json(m["content"]) for m in messages if m["role"] == "tool"]
            model = next(v["value"] for v in reversed(observations) if v.get("ok") and
                         isinstance(v.get("value"), dict) and "parameters" in v["value"])
            model = dict(model)
            if self.mode == "wrong_model":
                model["parameters"] = model["parameters"][:]
                model["parameters"][0] *= 2
            arguments = {"path": "output/model.json", "data": model}
        return {"message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "controlled-" + str(index), "type": "function",
             "function": {"name": name, "arguments": json.dumps(arguments, allow_nan=False)}}]}, "usage": None}


class RejectRedirects(urllib.request.HTTPRedirectHandler):
    """Credential-bearing model requests must use the configured URL directly."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise urllib.error.HTTPError(req.full_url, code, "automatic redirects disabled", headers, None)


class OpenAICompatible:
    role, kind = "agent", "openai_compatible_http"

    def __init__(self, endpoint, model_id, api_key=None, timeout=30,
                 max_completion_tokens=None, reasoning_effort=None):
        from urllib.parse import urlparse
        parsed = urlparse(endpoint)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.query:
            raise ValueError("provide a clean full chat-completions endpoint URL without credentials or query")
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("model_id required")
        if max_completion_tokens is not None and (type(max_completion_tokens) is not int or max_completion_tokens < 1):
            raise ValueError("max_completion_tokens must be a positive integer")
        if reasoning_effort not in (None, "none", "minimal", "low", "medium", "high", "xhigh"):
            raise ValueError("unsupported reasoning_effort")
        self.endpoint, self.model_id, self.api_key, self.timeout = endpoint, model_id, api_key, timeout
        self.request_settings = {}
        if max_completion_tokens is not None:
            self.request_settings["max_completion_tokens"] = max_completion_tokens
        if reasoning_effort is not None:
            self.request_settings["reasoning_effort"] = reasoning_effort
        self._opener = urllib.request.build_opener(RejectRedirects())

    def complete(self, messages, tools):
        payload = {"model": self.model_id, "messages": messages, "tools": tools, "tool_choice": "auto"}
        payload.update(self.request_settings)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = urllib.request.Request(self.endpoint, json.dumps(payload).encode(), headers=headers)
        started = time.monotonic()
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                body = response.read(2_000_001)
            if len(body) > 2_000_000:
                raise ValueError("provider response too large")
            obj = decode_json(body.decode("utf-8"))
            original = obj["choices"][0]["message"]
            if not isinstance(original, dict) or original.get("role", "assistant") != "assistant":
                raise ValueError("provider message must be assistant")
            if original.get("content") is not None and not isinstance(original["content"], str):
                raise ValueError("provider content must be text or null")
            # Reasoning/private provider fields are deliberately not captured or exported.
            message = {"role": "assistant", "content": original.get("content")}
            if original.get("tool_calls") is not None and not isinstance(original["tool_calls"], list):
                raise ValueError("provider tool_calls must be a list")
            if original.get("tool_calls"):
                calls = []
                for call in original["tool_calls"]:
                    if not isinstance(call, dict) or call.get("type") != "function" or not isinstance(call.get("id"), str) or not call["id"]:
                        raise ValueError("invalid provider tool call")
                    function = call["function"]
                    if not isinstance(function, dict) or not isinstance(function.get("name"), str) or not function["name"] or not isinstance(function.get("arguments"), str):
                        raise ValueError("invalid provider function")
                    calls.append({"id": call["id"], "type": "function", "function": {
                        "name": function["name"], "arguments": function["arguments"]}})
                message["tool_calls"] = calls
            return {"message": message, "usage": obj.get("usage"),
                    "reported_model": obj.get("model") if isinstance(obj.get("model"), str) else None,
                    "request_settings": dict(self.request_settings),
                    "finish_reason": obj["choices"][0].get("finish_reason"),
                    "request_seconds": time.monotonic() - started}
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400:
                raise EnvironmentFault("LLM endpoint redirect refused (HTTP " + str(exc.code) + ")") from exc
            raise EnvironmentFault("LLM endpoint HTTP " + str(exc.code)) from exc
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise EnvironmentFault("LLM endpoint failed: " + type(exc).__name__) from exc


def run_harness(bundle, workspace, run_root, backend, max_turns=16, max_tool_calls=32):
    bundle, workspace, run_root = Path(bundle), Path(workspace), Path(run_root)
    task = load_task(bundle)
    if task.get("workspace_format") not in (2, 3, 4):
        raise ValueError("multi-step harness expects a scientific workspace")
    if type(max_turns) is not int or type(max_tool_calls) is not int or min(max_turns, max_tool_calls) < 1:
        raise ValueError("budgets must be positive integers")
    for protected in (bundle.resolve(), workspace.resolve()):
        if run_root.resolve() == protected or protected in run_root.resolve().parents:
            raise EnvironmentFault("archives must be outside task and workspace")
    _no_links(workspace)
    _no_links(run_root)
    owner = read_json(workspace / ".w2b-owner.json")
    if owner != {"schema_version": 1, "task_id": task["task_id"], "owner": "workspace2bench"}:
        raise EnvironmentFault("workspace owner mismatch")
    if (workspace / "output").exists():
        output = workspace / "output"
        if output.is_dir():
            shutil.rmtree(output)
        else:
            output.unlink()
    run_id = uuid.uuid4().hex
    archive = run_root / run_id
    archive.mkdir(parents=True)
    shutil.copytree(bundle, archive / "task_snapshot")
    messages = [{"role": "system", "content": "Solve the scientific workspace task with the supplied tools. "
                 "Read the task instructions, inspect the supplied files, and deliver the required output artifacts. "
                 "Use only workspace files; do not try to access evaluation answers. Finish with a short final message."},
                {"role": "user", "content": (workspace / "README.md").read_text(encoding="utf-8")}]
    meta = {"schema_version": 2, "tool_version": __version__, "run_id": run_id, "task_id": task["task_id"],
            "execution": "tool_harness", "role": backend.role, "backend": backend.kind,
            "model_id": backend.model_id, "task_snapshot": "task_snapshot",
            "limits": {"max_turns": max_turns, "max_tool_calls": max_tool_calls}}
    recorder = Recorder(archive / "trace.jsonl", run_id)
    identity = {key: meta[key] for key in ("role", "backend", "model_id")}
    def emit(event, **fields):
        recorder.emit(event, identity=dict(identity), **fields)
    emit("run_start", metadata=dict(meta), initial_messages=messages[:])
    if task.get("workspace_format") == 4:
        from .geophysical_tools import GeophysicalTools, TOOL_SCHEMAS as geophysical_schemas
        tools, tool_schemas = GeophysicalTools(workspace), geophysical_schemas
    elif task.get("workspace_format") == 3:
        from .ecology_tools import EcologyTools, TOOL_SCHEMAS as ecology_schemas
        tools, tool_schemas = EcologyTools(workspace), ecology_schemas
    else:
        tools, tool_schemas = Tools(workspace), TOOL_SCHEMAS
    model_calls = tool_calls = policy_violations = 0
    token_counts = []
    seen_ids = set()
    stop = "budget_exceeded"
    failure = None
    call_started = failed_request_seconds = None
    started = time.monotonic()
    try:
        if task.get("workspace_format") == 4:
            from .geophysical import validate_inputs
            validate_inputs(workspace)
        elif task.get("workspace_format") == 3:
            from .ecology import validate_inputs
            validate_inputs(workspace)
        else:
            read_points(workspace / "input/observations.csv")
        for turn in range(max_turns):
            emit("model_call", messages=messages[:], turn=turn)
            model_calls += 1
            call_started = time.monotonic()
            response = backend.complete(messages, tool_schemas)
            call_started = None
            message = response["message"]
            if message.get("role") != "assistant":
                raise EnvironmentFault("provider returned an invalid assistant role")
            emit("model_result", response=response, turn=turn)
            usage = response.get("usage")
            count = usage.get("total_tokens") if isinstance(usage, dict) else None
            token_counts.append(count if type(count) is int and count >= 0 else None)
            messages.append(message)
            calls = message.get("tool_calls", [])
            if not calls:
                stop = "completed"
                break
            for call in calls:
                if tool_calls >= max_tool_calls:
                    raise AgentFault("tool budget exceeded")
                call_id, function = call["id"], call["function"]
                if not isinstance(call_id, str) or call_id in seen_ids:
                    raise AgentFault("missing or reused tool call id")
                seen_ids.add(call_id)
                name = function["name"]
                arguments = function["arguments"]
                emit("tool_call", call_id=call_id, tool=name, arguments=arguments)
                tool_calls += 1
                try:
                    value = tools.call(name, decode_json(arguments))
                    returned = {"ok": True, "value": value}
                except (AgentFault, ValueError, TypeError) as exc:
                    violation = isinstance(exc, PolicyViolation)
                    policy_violations += int(violation)
                    returned = {"ok": False, "error": str(exc),
                                "category": "policy_violation" if violation else "tool_error"}
                emit("tool_result", call_id=call_id, tool=name, result=returned)
                messages.append({"role": "tool", "tool_call_id": call_id,
                                 "content": json.dumps(returned, ensure_ascii=False, allow_nan=False)})
    except EnvironmentFault as exc:
        stop, failure = "environment_error", str(exc)
        if call_started is not None and backend.role == "agent":
            failed_request_seconds = time.monotonic() - call_started
    except (AgentFault, KeyError, TypeError, ValueError) as exc:
        stop, failure = "agent_error", str(exc)
    emit("session_stop", reason=stop, error=failure, failed_api_request_seconds=failed_request_seconds)
    _no_links(workspace)
    if (workspace / "output").exists():
        shutil.copytree(workspace / "output", archive / "artifacts")
    result = grade(archive / "task_snapshot", archive / "artifacts/model.json")
    if stop != "completed" or policy_violations:
        result = {"outcome": "environment_error" if stop == "environment_error" else "agent_error",
                  "score": None if stop == "environment_error" else 0, "checks": [],
                  "error": failure or ("tool policy violation" if policy_violations else stop)}
    emit("grade", result=result)
    elapsed = time.monotonic() - started
    metrics = {"model_calls": model_calls, "tool_calls": tool_calls, "policy_violations": policy_violations,
               "token_usage": sum(token_counts) if token_counts and all(v is not None for v in token_counts) else None,
               "elapsed_seconds": elapsed}
    meta.update({"messages": messages, "result": result, **metrics})
    write_json(archive / "grade.json", result)
    write_json(archive / "run.json", meta)
    emit("run_end", outcome=result["outcome"], metrics=metrics)
    return {"archive": str(archive), **meta}


def verify_harness_archive(archive, meta):
    """Validate multi-step event/message pairing and independently regrade success."""
    try:
        events = [decode_json(line) for line in (archive / "trace.jsonl").read_text().splitlines()]
        if meta["run_id"] != archive.name or meta["task_snapshot"] != "task_snapshot":
            raise ValueError("run identity or snapshot path mismatch")
        if meta["execution"] != "tool_harness" or meta["role"] not in ("scripted_baseline", "agent"):
            raise ValueError("invalid harness metadata")
        expected_backend = {"agent": "openai_compatible_http", "scripted_baseline": "scripted_policy"}[meta["role"]]
        if meta["backend"] != expected_backend:
            raise ValueError("backend/role mismatch")
        if meta["role"] == "agent" and (not isinstance(meta["model_id"], str) or not meta["model_id"].strip()):
            raise ValueError("model identity missing")
        if meta["role"] == "scripted_baseline" and meta["model_id"] is not None:
            raise ValueError("scripted policy must not claim a model")
        identity = {key: meta[key] for key in ("role", "backend", "model_id")}
        for i, event in enumerate(events, 1):
            if event["identity"] != identity:
                raise ValueError("execution identity mismatch")
            if type(event["seq"]) is not int or event["seq"] != i or event["run_id"] != meta["run_id"]:
                raise ValueError("trace identity or sequence mismatch")
        if [e["event"] for e in events[-3:]] != ["session_stop", "grade", "run_end"] or events[0]["event"] != "run_start":
            raise ValueError("missing terminal evidence")
        base = events[0]["metadata"]
        required = {"schema_version", "tool_version", "run_id", "task_id", "execution",
                    "role", "backend", "model_id", "task_snapshot", "limits"}
        if not isinstance(base, dict) or set(base) != required:
            raise ValueError("incomplete run_start metadata")
        if type(base["schema_version"]) is not int or base["schema_version"] != 2:
            raise ValueError("invalid run schema")
        for key in ("tool_version", "run_id", "task_id", "execution", "task_snapshot"):
            if not isinstance(base[key], str) or not base[key].strip():
                raise ValueError("invalid run_start string field")
        limits = base["limits"]
        if not isinstance(limits, dict) or set(limits) != {"max_turns", "max_tool_calls"}:
            raise ValueError("incomplete execution limits")
        if any(type(v) is not int or v < 1 for v in limits.values()):
            raise ValueError("invalid execution limits")
        if any(meta[k] != base[k] for k in required):
            raise ValueError("start metadata mismatch")
        task = read_json(archive / "task_snapshot/task.json")
        if task["task_id"] != meta["task_id"]:
            raise ValueError("task identity mismatch")
        messages = events[0]["initial_messages"][:]
        if len(messages) != 2 or [m["role"] for m in messages] != ["system", "user"] or any(not isinstance(m["content"], str) for m in messages):
            raise ValueError("invalid initial conversation")
        final_response = False
        pending_model = False
        pending_tools = []
        models = tools = violations = 0
        token_counts = []
        known_ids = set()
        for event in events[1:-3]:
            kind = event["event"]
            if kind == "model_call":
                if pending_model or pending_tools or final_response or event["messages"] != messages or type(event["turn"]) is not int or event["turn"] != models:
                    raise ValueError("model call/messages out of order")
                pending_model, models = True, models + 1
            elif kind == "model_result":
                if not pending_model or type(event["turn"]) is not int or event["turn"] != models - 1:
                    raise ValueError("unpaired model response")
                pending_model = False
                usage = event["response"].get("usage")
                count = usage.get("total_tokens") if isinstance(usage, dict) else None
                token_counts.append(count if type(count) is int and count >= 0 else None)
                message = event["response"]["message"]
                if message["role"] != "assistant" or not isinstance(message.get("tool_calls", []), list):
                    raise ValueError("invalid assistant message")
                final_response = not message.get("tool_calls")
                messages.append(message)
                pending_tools = [{"id": c["id"], "tool": c["function"]["name"],
                                  "arguments": c["function"]["arguments"], "called": False}
                                 for c in message.get("tool_calls", [])]
            elif kind == "tool_call":
                if not pending_tools or pending_tools[0]["called"]:
                    raise ValueError("unpaired tool call")
                expected = pending_tools[0]
                if expected["id"] in known_ids or event["call_id"] != expected["id"] or event["tool"] != expected["tool"] or event["arguments"] != expected["arguments"]:
                    raise ValueError("tool call linkage mismatch")
                known_ids.add(expected["id"])
                expected["called"] = True
                tools += 1
            elif kind == "tool_result":
                if not pending_tools or not pending_tools[0]["called"]:
                    raise ValueError("unpaired tool result")
                expected = pending_tools.pop(0)
                if event["call_id"] != expected["id"] or event["tool"] != expected["tool"]:
                    raise ValueError("tool result linkage mismatch")
                result = event["result"]
                violations += int(result.get("category") == "policy_violation")
                messages.append({"role": "tool", "tool_call_id": expected["id"],
                                 "content": json.dumps(result, ensure_ascii=False, allow_nan=False)})
            else:
                raise ValueError("unexpected harness event")
        if meta["messages"] != messages or meta["model_calls"] != models or meta["tool_calls"] != tools or meta["policy_violations"] != violations:
            raise ValueError("recorded conversation/metrics mismatch")
        tokens = sum(token_counts) if token_counts and all(v is not None for v in token_counts) else None
        if meta["token_usage"] != tokens or number(meta["elapsed_seconds"]) < 0:
            raise ValueError("invalid usage or elapsed metrics")
        result = read_json(archive / "grade.json")
        if meta["result"] != result or events[-2]["result"] != result or events[-1]["outcome"] != result["outcome"]:
            raise ValueError("result mismatch")
        metrics = events[-1]["metrics"]
        if set(metrics) != {"model_calls", "tool_calls", "policy_violations", "token_usage", "elapsed_seconds"}:
            raise ValueError("incomplete terminal metrics")
        if any(type(metrics[k]) is not int or metrics[k] < 0 for k in ("model_calls", "tool_calls", "policy_violations")):
            raise ValueError("invalid terminal counters")
        if models > limits["max_turns"] or tools > limits["max_tool_calls"]:
            raise ValueError("execution exceeds recorded limits")
        if any(meta[k] != v for k, v in metrics.items()):
            raise ValueError("terminal metrics mismatch")
        outcome = result["outcome"]
        if outcome not in ("success", "agent_error", "environment_error", "scoring_fault"):
            raise ValueError("unknown outcome")
        if outcome in ("environment_error", "scoring_fault"):
            if result["score"] is not None:
                raise ValueError("environment/scoring failures must not be scored")
        elif not 0 <= number(result["score"]) <= 100:
            raise ValueError("score outside rubric range")
        if events[-3]["reason"] == "completed" and not final_response:
            raise ValueError("completed session lacks a final assistant response")
        if events[-3]["reason"] == "completed" and not violations:
            if pending_model or pending_tools or grade(archive / "task_snapshot", archive / "artifacts/model.json") != result:
                raise ValueError("regrading or completion mismatch")
        if result["outcome"] == "success":
            if pending_model or pending_tools or violations or events[-3]["reason"] != "completed":
                raise ValueError("unfinished or policy-violating execution claims success")
        return meta, events
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError, RecursionError) as exc:
        raise EnvironmentFault("unverified archive {}: {}".format(archive.name, exc)) from exc
