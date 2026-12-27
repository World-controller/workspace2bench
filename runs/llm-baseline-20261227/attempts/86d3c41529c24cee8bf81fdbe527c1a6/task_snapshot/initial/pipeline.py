"""Run the supplied multi-file scientific workflow; standard library only."""
import csv
import json
import math
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from src.clean import clean
from src.model import fit


def read_csv(name):
    with (ROOT / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save_json(path, data):
    (ROOT / "output" / path).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    config = json.loads((ROOT / "config.json").read_text())
    rows, quality = clean(read_csv("data/observations.csv"), read_csv("data/taxa.csv"), config)
    model, metrics = fit(rows)
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    with (output / "cleaned.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, ["record_id", "group", "x_mm", "y_g"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    save_json("quality.json", quality)
    save_json("model.json", model)
    save_json("metrics.json", metrics)
    with (output / "predictions.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["group", "x_mm", "y_g"])
        for group, item in sorted(model["models"].items()):
            a = item["slope"]
            b = item["intercept"] if item["kind"] == "affine" else item["y0"] - a * item["x0"]
            xs = [row["x_mm"] for row in rows if row["group"] == group]
            for i in range(3):
                x = min(xs) + (max(xs) - min(xs)) * i / 2
                writer.writerow([group, x, a * x + b])
    shutil.copytree(ROOT / "src", output / "submitted_src", ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    print(json.dumps({"retained_rows": len(rows), "model_groups": len(model["models"])}))
