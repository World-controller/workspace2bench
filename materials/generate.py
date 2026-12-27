"""Reproduce the two original synthetic CSV materials offline into a NEW directory."""

import csv
import json
import random
import shutil
import sys
from pathlib import Path


def generate(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError("choose a new output directory")
    for name, xs in [("temperature", range(-20, 100, 10)), ("force", range(0, 60, 5))]:
        source = Path(__file__).resolve().parent / name
        target = destination / name
        target.mkdir(parents=True)
        spec = json.loads((source / "material.json").read_text(encoding="utf-8"))
        recipe = spec["source"]["generation"]
        rng = random.Random(recipe["seed"])
        rows = [(x, round(recipe["slope"] * x + recipe["intercept"] +
                          rng.uniform(-recipe["uniform_noise"], recipe["uniform_noise"]), 6)) for x in xs]
        for filename, select in [("train.csv", lambda i: i % 3 != 0),
                                 ("validation.csv", lambda i: i % 3 == 0)]:
            with (target / filename).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(["x", "y"])
                writer.writerows((x, format(y, ".6f")) for i, (x, y) in enumerate(rows) if select(i))
        shutil.copyfile(source / "material.json", target / "material.json")
        shutil.copyfile(source / "calibration.json", target / "calibration.json")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python materials/generate.py NEW_OUTPUT_DIRECTORY")
    generate(sys.argv[1])
