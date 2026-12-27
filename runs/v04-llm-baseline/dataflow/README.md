---
language:
- en
- zh
task_categories:
- text-generation
license: other
license_name: apache-2.0-code-cc0-and-usgs-public-domain-observations
---

# Workspace2Bench scientific tool trajectories

Original harness, scripts and code excerpts: Apache-2.0. Observation licenses: CC0-1.0, LicenseRef-USGS-Public-Domain. CC0 observations may be redistributed; retain source URLs, checksums, original license texts and attribution. See THIRD_PARTY_DATA.md and each task's provenance/source.json.

USGS observations are U.S. Government public-domain data, not relicensed as CC0; retain the original USGS notice and source-producer restrictions.

records.jsonl contains raw_content (string), messages, execution_role, source_group, split, outcome, score and grading evidence. It is JSON Lines input for DataFlow FileStorage; use input_key='raw_content' for text operators. There is no universal schema for all DataFlow operators.
The actual DataFlow package is an optional dependency; full pipeline integration is not claimed here.

Source-study groups never cross splits. Heldout records are never training-eligible. Scripted policies are controlled baselines, not LLM runs. A successful baseline is not Agent training data. Null token usage means unmeasured, not zero. Private reasoning/provider reasoning fields are not exported.

The tasks use public benchmark observations that may occur in model pretraining data. Sources in all declared splits were inspected during development. This group split is a workflow-transfer and data-organization check, not a blind or broad unseen-domain evaluation.

Summary:

```json
{
  "records": 18,
  "groups": {
    "usgs-nwis": "development",
    "usgs-neic": "heldout",
    "penguins": "development",
    "portal": "heldout"
  },
  "training_eligible": 2,
  "roles": {
    "agent": 18
  }
}
```
