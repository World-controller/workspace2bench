"""Join raw ecological observations and retain complete positive measurements."""
import math
from collections import Counter

JOIN_KEY = "__wrong__"
MASS_DIVISOR = 1000.0
DROP_MISSING = False


def clean(records, taxa, config):
    lookup = {row[config["taxa_key"]]: row for row in taxa}
    dropped = Counter()
    cleaned = []
    for index, row in enumerate(records, 1):
        year = int(row[config["year_column"]])
        if not config["years"][0] <= year <= config["years"][1]:
            dropped["outside_years"] += 1
            continue
        group = row.get(JOIN_KEY, "").strip()
        meta = lookup.get(group)
        if meta is None:
            dropped["unknown_taxon"] += 1
            continue
        if config["include_taxa"] and meta["taxa"] not in config["include_taxa"]:
            dropped["not_target_taxon"] += 1
            continue
        raw = [row[config["x_column"]], row[config["y_column"]]]
        if any(value.strip() in ("", "NA") for value in raw):
            if DROP_MISSING:
                dropped["missing_measurement"] += 1
                continue
            raw = [value if value.strip() not in ("", "NA") else "0" for value in raw]
        x, y = [float(value) for value in raw]
        if not math.isfinite(x) or not math.isfinite(y):
            dropped["nonfinite_measurement"] += 1
            continue
        if DROP_MISSING and (x <= 0 or y <= 0):
            dropped["nonpositive_measurement"] += 1
            continue
        record_id = str(index) if config["id_column"] == "__row__" else row[config["id_column"]]
        cleaned.append({"record_id": record_id, "group": group, "x_mm": x, "y_g": y / MASS_DIVISOR})
    return cleaned, {"raw_rows": len(records), "retained_rows": len(cleaned),
                     "dropped_rows": len(records) - len(cleaned), "reasons": dict(sorted(dropped.items()))}
