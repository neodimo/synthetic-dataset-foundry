#!/usr/bin/env python3
"""Measure reconstructed canonical AOV beauty against RGBcolor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import OpenImageIO as oiio


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--max-error", type=float, default=0.002)
    return parser.parse_args(script_args)


def read(path: Path) -> np.ndarray:
    image = oiio.ImageInput.open(str(path))
    if image is None:
        raise SystemExit(f"could not open {path}")
    try:
        return image.read_image().astype(np.float64)
    finally:
        image.close()


def main() -> None:
    args = parse_args()
    with args.manifest.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    reports = []
    for frame in manifest["frames"]:
        beauty = read(args.manifest.parent / frame["files"]["rgbcolor_exr"])[..., :3]
        rebuilt = read(args.manifest.parent / frame["files"]["back_to_beauty_exr"])[..., :3]
        delta = np.abs(beauty - rebuilt)
        report = {
            "frame": frame["frame"],
            "max_abs_error": float(delta.max()),
            "mean_abs_error": float(delta.mean()),
            "rmse": float(np.sqrt(np.mean(delta * delta))),
        }
        reports.append(report)
    result = {"aov_contract": manifest["aov_contract"], "frames": reports}
    print(json.dumps(result, indent=2))
    worst = max(report["max_abs_error"] for report in reports)
    if worst > args.max_error:
        raise SystemExit(f"back-to-beauty validation failed: max error {worst} > {args.max_error}")


if __name__ == "__main__":
    main()
