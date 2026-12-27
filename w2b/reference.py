"""CPU reference solver; an analytical workflow, not an LLM Agent."""

from pathlib import Path

from .core import read_points, write_json


def fit(points):
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    variance = sum((x - mean_x) ** 2 for x, _ in points)
    if not variance:
        raise ValueError("constant x")
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / variance
    return {"kind": "affine", "slope": slope, "intercept": mean_y - slope * mean_x}


def main():
    points = read_points("input/train.csv")
    model = fit(points)
    Path("output").mkdir(exist_ok=True)
    write_json("output/model.json", model)
    print("read input/train.csv: {} rows; fitted affine least squares; wrote output/model.json".format(len(points)))


if __name__ == "__main__":
    main()
