#!/usr/bin/env python3
"""Verify that two dataset runs have identical metadata and decoded EXR pixels.

Run with Blender's Python so OpenImageIO is available:
  blender -b --python scripts/verify_rerender.py -- RUN_A/manifest.json RUN_B/manifest.json
"""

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
    parser.add_argument("manifest_a", type=Path)
    parser.add_argument("manifest_b", type=Path)
    return parser.parse_args(script_args)


def load(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def pixels(path: Path) -> np.ndarray:
    image = oiio.ImageInput.open(str(path))
    if image is None:
        raise SystemExit(f"could not open {path}")
    try:
        return image.read_image()
    finally:
        image.close()


def metadata_without_checksums(manifest: dict) -> dict:
    result = json.loads(json.dumps(manifest))
    for frame in result.get("frames", []):
        frame.pop("checksums", None)
    return result


def main() -> None:
    args = parse_args()
    first = load(args.manifest_a)
    second = load(args.manifest_b)
    if metadata_without_checksums(first) != metadata_without_checksums(second):
        raise SystemExit("rerender verification failed: manifest metadata differs")

    reports = []
    for frame_a, frame_b in zip(first["frames"], second["frames"], strict=True):
        path_a = args.manifest_a.parent / frame_a["files"]["render_exr"]
        path_b = args.manifest_b.parent / frame_b["files"]["render_exr"]
        image_a = pixels(path_a)
        image_b = pixels(path_b)
        if image_a.shape != image_b.shape:
            raise SystemExit(f"rerender verification failed: shape mismatch for frame {frame_a['frame']}")
        delta = np.abs(image_a.astype(np.float64) - image_b.astype(np.float64))
        report = {
            "frame": frame_a["frame"],
            "max_abs_error": float(delta.max()),
            "mean_abs_error": float(delta.mean()),
            "rmse": float(np.sqrt(np.mean(delta * delta))),
        }
        reports.append(report)
        if report["max_abs_error"] != 0.0:
            raise SystemExit(f"rerender verification failed: decoded pixels differ: {report}")

    print(json.dumps({"status": "ok", "frames": reports}, indent=2))


if __name__ == "__main__":
    main()
