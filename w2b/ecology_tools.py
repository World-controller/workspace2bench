"""Bounded source repair tools: validated scripts really run, arbitrary code does not."""
import json

from .core import AgentFault, EnvironmentFault, decode_json, read_json
from .ecology import run_pipeline, script_constants, table, validate_inputs
from .harness import PolicyViolation, Tools

TOOL_SCHEMAS = [{"type": "function", "function": {"name": name, "description": description,
    "parameters": {"type": "object", "properties": properties, "required": required,
                   "additionalProperties": False}}} for name, description, properties, required in [
    ("list_files", "List current workspace files.", {}, []),
    ("read_json", "Read task configuration or a JSON artifact.", {"path": {"type": "string"}}, ["path"]),
    ("read_text", "Inspect a task source file or instructions.", {"path": {"type": "string"}}, ["path"]),
    ("read_table", "Inspect CSV schema, row count and first eight rows without flooding context.", {"path": {"type": "string"}}, ["path"]),
    ("replace_text", "Replace one exact occurrence in src/clean.py or src/model.py; executable AST is otherwise immutable.",
        {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, ["path", "old", "new"]),
    ("run_pipeline", "Validate all supplied executable ASTs and run the actual multi-file pipeline in isolated Python.", {}, [])]]


class EcologyTools(Tools):
    def call(self, name, arguments):
        schemas = {s["function"]["name"]: s["function"]["parameters"] for s in TOOL_SCHEMAS}
        if name not in schemas or not isinstance(arguments, dict):
            raise AgentFault("unknown ecological tool or invalid argument object")
        schema = schemas[name]
        if set(arguments) != set(schema["required"]):
            raise AgentFault("unexpected or missing tool arguments")
        if name in ("read_json", "list_files"):
            return super().call(name, arguments)
        try:
            if name == "read_text":
                path = self.path(arguments["path"])
                if path.stat().st_size > 32000:
                    raise AgentFault("text exceeds tool read budget")
                return {"path": arguments["path"], "text": path.read_text(encoding="utf-8")}
            if name == "read_table":
                rows = table(self.path(arguments["path"]))
                return {"columns": list(rows[0]), "row_count": len(rows), "preview": rows[:8]}
            if name == "replace_text":
                value = arguments["path"]
                path = self.path(value)
                if value not in ("src/clean.py", "src/model.py"):
                    raise PolicyViolation("only the two declared source files are repairable")
                old, new = arguments["old"], arguments["new"]
                if not isinstance(old, str) or not old or not isinstance(new, str) or len(new.encode()) > 20000:
                    raise AgentFault("invalid source replacement")
                before = path.read_text(encoding="utf-8")
                if before.count(old) != 1:
                    raise AgentFault("old source text must occur exactly once")
                after = before.replace(old, new, 1)
                path.write_text(after, encoding="utf-8")
                try:
                    config = read_json(self.workspace / "config.json")
                    script_constants(path, config)
                except (ValueError, TypeError, SyntaxError, KeyError) as exc:
                    path.write_text(before, encoding="utf-8")
                    raise PolicyViolation("replacement changes undeclared executable behavior") from exc
                return {"path": value, "replacements": 1}
            config, _, _ = validate_inputs(self.workspace)
            from .ecology import validate_scripts
            try:
                validate_scripts(self.workspace, config)
            except (ValueError, TypeError, SyntaxError, KeyError) as exc:
                raise PolicyViolation("unapproved source execution refused") from exc
            return run_pipeline(self.workspace)
        except (OSError, UnicodeError, EnvironmentFault, ValueError, TypeError, KeyError) as exc:
            raise AgentFault(str(exc)) from exc


class EcologyPolicy:
    role, kind, model_id = "scripted_baseline", "scripted_policy", None

    def __init__(self, mode="correct"):
        if mode not in ("correct", "equivalent", "wrong_unit", "wrong_model", "recover_tool_error", "path_escape", "unrepaired"):
            raise ValueError("unknown ecological controlled mode")
        self.mode, self.step = mode, 0

    def complete(self, messages, tools):
        previous = [decode_json(m["content"]) for m in messages if m["role"] == "tool"]
        config = next((v["value"] for v in previous if v.get("ok") and isinstance(v.get("value"), dict) and "group_column" in v["value"]), {})
        def replacement(path, old, new):
            return "replace_text", {"path": "src/" + path, "old": old, "new": new}
        actions = [("read_json", {"path": "config.json"}), ("read_table", {"path": "data/observations.csv"}),
                   ("read_table", {"path": "data/taxa.csv"}), ("read_text", {"path": "src/clean.py"}),
                   ("read_text", {"path": "src/model.py"})]
        if self.mode != "unrepaired":
            actions.append(replacement("clean.py", 'JOIN_KEY = "__wrong__"', 'JOIN_KEY = ' + json.dumps(config.get("group_column", ""))))
            if self.mode != "wrong_unit":
                actions.append(replacement("clean.py", "MASS_DIVISOR = 1000.0", "MASS_DIVISOR = 1.0"))
            actions.append(replacement("clean.py", "DROP_MISSING = False", "DROP_MISSING = True"))
            if self.mode != "wrong_model":
                actions.append(replacement("model.py", 'FIT_MODE = "through_origin"', 'FIT_MODE = "' + ("centered" if self.mode == "equivalent" else "ols") + '"'))
        actions.append(("run_pipeline", {}))
        if self.mode == "recover_tool_error":
            actions.insert(0, ("run_pipeline", {}))
        if self.mode == "path_escape":
            actions.insert(0, ("read_text", {"path": "../task.json"}))
        index = self.step
        self.step += 1
        if index >= len(actions):
            return {"message": {"role": "assistant", "content": "Controlled ecological workflow finished."}, "usage": None}
        name, arguments = actions[index]
        return {"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "ecology-" + str(index),
                "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}, "usage": None}
