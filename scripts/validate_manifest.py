#!/usr/bin/env python3
"""Validate a rendered dataset manifest without Blender dependencies."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--allow-missing-files", action="store_true")
    return parser.parse_args()


def fail(message: str) -> None:
    raise SystemExit(f"manifest validation failed: {message}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    args = parse_args()
    with args.manifest.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    if manifest.get("schema_version") != 1:
        fail("schema_version must be 1")
    aov_contract = manifest.get("aov_contract")
    if aov_contract != "vfx_beauty_aov_v2":
        fail("aov_contract must be vfx_beauty_aov_v2")
    frames = manifest.get("frames")
    if not isinstance(frames, list) or not frames:
        fail("frames must be a non-empty list")

    root = args.manifest.parent
    seen = set()
    for frame in frames:
        index = frame.get("frame")
        if index in seen:
            fail(f"duplicate frame index {index}")
        seen.add(index)
        files = frame.get("files") or {}
        exr = files.get("render_exr") or files.get("multilayer_exr")
        if not exr:
            fail(f"frame {index} is missing files.render_exr")
        for required in ("rgbcolor_exr", "back_to_beauty_exr"):
            relative_path = files.get(required)
            if not relative_path:
                fail(f"frame {index} is missing files.{required}")
            if not args.allow_missing_files and not (root / relative_path).is_file():
                fail(f"frame {index} missing file {relative_path}")
        if not args.allow_missing_files and not (root / exr).is_file():
            fail(f"frame {index} missing file {exr}")
        expected_checksum = (frame.get("checksums") or {}).get("render_exr_sha256")
        if not expected_checksum:
            fail(f"frame {index} is missing checksums.render_exr_sha256")
        if not (frame.get("checksums") or {}).get("decoded_pixels_sha256"):
            fail(f"frame {index} is missing checksums.decoded_pixels_sha256")
        if not args.allow_missing_files and sha256_file(root / exr) != expected_checksum:
            fail(f"frame {index} checksum mismatch for {exr}")
        camera = frame.get("camera") or {}
        if not all(key in camera for key in ("location", "rotation_euler", "lens_mm")):
            fail(f"frame {index} has incomplete camera metadata")
        objects = frame.get("objects")
        if not isinstance(objects, list) or not objects:
            fail(f"frame {index} has no object records")
        for obj in objects:
            if "object_index" not in obj or "material_index" not in obj:
                fail(f"frame {index} object {obj.get('name')} missing index labels")

    status = manifest.get("aov_contract_status")
    print(f"ok: {len(frames)} frames, aov_contract={aov_contract}, status={status}")


if __name__ == "__main__":
    main()
