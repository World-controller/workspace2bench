"""Original JSONL adapter for DataFlow FileStorage's records-oriented input."""

import json
from pathlib import Path

from .core import EnvironmentFault, discover_archives, read_json, verify_archive, write_json


def export_dataflow(run_root, destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise EnvironmentFault("DataFlow export directory already exists")
    rows, groups = [], {}
    for archive in discover_archives(run_root):
        meta, events = verify_archive(archive)
        task = read_json(archive / "task_snapshot/task.json")
        group = task.get("source_group", task["task_id"])
        split = task.get("split", "unspecified")
        if split not in ("development", "heldout", "unspecified"):
            raise EnvironmentFault("unrecognized dataset split")
        if group in groups and groups[group] != split:
            raise EnvironmentFault("one source group appears in multiple splits")
        groups[group] = split
        success = meta["result"]["outcome"] == "success"
        messages = meta.get("messages", [])
        rows.append({"raw_content": json.dumps({"task": task["title"], "messages": messages,
                                                "events": events}, ensure_ascii=False, allow_nan=False),
                     "messages": messages, "task_id": task["task_id"], "run_id": meta["run_id"],
                     "source_group": group, "split": split, "source": task["source"],
                     "execution_role": meta["role"], "model_id": meta["model_id"],
                     "outcome": meta["result"]["outcome"], "score": meta["result"]["score"],
                     "verified_success": success,
                     "training_eligible": success and meta["role"] == "agent" and split == "development"
                                          and task["source"].get("redistribution_allowed", True),
                     "token_usage": meta.get("token_usage"), "checks": meta["result"]["checks"],
                     "reported_models": sorted({e["response"]["reported_model"] for e in events
                         if e["event"] == "model_result" and isinstance(e["response"].get("reported_model"), str)}),
                     "timing": {"harness_seconds": meta.get("elapsed_seconds"),
                                "failed_api_request_seconds": events[-3].get("failed_api_request_seconds") if meta.get("execution") == "tool_harness" else None,
                                "api_request_seconds": [e["response"]["request_seconds"] for e in events
                                    if e["event"] == "model_result" and "request_seconds" in e["response"]]}})
    destination.mkdir(parents=True)
    def write_rows(filename, subset):
        with (destination / filename).open("x", encoding="utf-8") as stream:
            for row in subset:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    write_rows("records.jsonl", rows)
    for split in sorted({r["split"] for r in rows}):
        write_rows(split + ".jsonl", [r for r in rows if r["split"] == split])
    summary = {"records": len(rows), "groups": groups,
               "training_eligible": sum(r["training_eligible"] for r in rows),
               "roles": {role: sum(r["execution_role"] == role for r in rows)
                         for role in sorted({r["execution_role"] for r in rows})}}
    write_json(destination / "summary.json", summary)
    restricted = any(r["source"].get("redistribution_allowed") is False for r in rows)
    licenses = sorted({r["source"]["license"] for r in rows})
    license_header = ("license: other\nlicense_name: source-specific-permission-required\n" if restricted else
                      "license:\n- apache-2.0\n" + ("- cc0-1.0\n" if "CC0-1.0" in licenses else ""))
    license_notice = (
        "Original harness/code: Apache-2.0. NIST observations belong to Standard Reference Database 140, "
        "https://www.itl.nist.gov/div898/strd/ . Redistribution permission has not been established; "
        "do not publish NIST source files, copied tasks or these trajectories. "
        "See https://www.nist.gov/open/license and THIRD_PARTY_DATA.md. "
        "This is a local evaluation export, not an openly licensed NIST dataset.\n\n"
        if restricted else
        "Original harness, scripts and code excerpts: Apache-2.0. Observation licenses: " + ", ".join(licenses) +
        ". CC0 observations may be redistributed; retain source URLs, checksums, original license texts and attribution. "
        "See THIRD_PARTY_DATA.md and each task's provenance/source.json.\n\n")
    if "LicenseRef-USGS-Public-Domain" in licenses:
        license_header = "license: other\nlicense_name: apache-2.0-code-cc0-and-usgs-public-domain-observations\n"
        license_notice += ("USGS observations are U.S. Government public-domain data, not relicensed as CC0; "
                           "retain the original USGS notice and source-producer restrictions.\n\n")
    (destination / "README.md").write_text(
        "---\nlanguage:\n- en\n- zh\ntask_categories:\n- text-generation\n"
        + license_header + "---\n\n"
        "# Workspace2Bench scientific tool trajectories\n\n"
        + license_notice +
        "records.jsonl contains raw_content (string), messages, execution_role, source_group, split, "
        "outcome, score and grading evidence. It is JSON Lines input for DataFlow FileStorage; "
        "use input_key='raw_content' for text operators. There is no universal schema for all DataFlow operators.\n"
        "The actual DataFlow package is an optional dependency; full pipeline integration is not claimed here.\n\n"
        "Source-study groups never cross splits. Heldout records are never training-eligible. "
        "Scripted policies are controlled baselines, not LLM runs. A successful baseline is not Agent training data. "
        "Null token usage means unmeasured, not zero. Private reasoning/provider reasoning fields are not exported.\n\n"
        "The tasks use public benchmark observations that may occur in model pretraining data. "
        "Sources in all declared splits were inspected during development. This group split is a workflow-transfer "
        "and data-organization check, not a blind or broad unseen-domain evaluation.\n\n"
        "Summary:\n\n```json\n" + json.dumps(summary, indent=2) + "\n```\n", encoding="utf-8")
    return summary


def open_in_dataflow(jsonl_path, cache_path):
    """Optional adapter using the official FileStorage constructor/read contract."""
    from dataflow.utils.storage import FileStorage
    storage = FileStorage(first_entry_file_name=str(jsonl_path), cache_path=str(cache_path),
                          file_name_prefix="workspace2bench", cache_type="jsonl")
    return storage.step().read(output_type="dataframe")
