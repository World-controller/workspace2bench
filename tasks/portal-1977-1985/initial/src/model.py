"""Per-taxon OLS with equivalent affine or centered output representations."""
import math
from collections import defaultdict

FIT_MODE = "through_origin"


def fit(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append((row["x_mm"], row["y_g"]))
    models, metrics = {}, {}
    for group, points in sorted(groups.items()):
        if len(points) < 3:
            continue
        x0 = math.fsum(x for x, _ in points) / len(points)
        y0 = math.fsum(y for _, y in points) / len(points)
        denominator = math.fsum((x - x0) ** 2 for x, _ in points)
        if denominator == 0:
            continue
        if FIT_MODE == "through_origin":
            slope = math.fsum(x * y for x, y in points) / math.fsum(x * x for x, _ in points)
            intercept = 0.0
        else:
            slope = math.fsum((x - x0) * (y - y0) for x, y in points) / denominator
            intercept = y0 - slope * x0
        model = {"kind": "affine", "slope": slope, "intercept": intercept}
        if FIT_MODE == "centered":
            model = {"kind": "centered", "slope": slope, "x0": x0, "y0": y0}
        models[group] = model
        sse = math.fsum((slope * x + intercept - y) ** 2 for x, y in points)
        metrics[group] = {"n": len(points), "sse": sse, "rmse": math.sqrt(sse / len(points))}
    if not models:
        raise ValueError("no group has three usable observations and variable predictor")
    return {"models": models}, metrics
