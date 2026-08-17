#!/usr/bin/env python3
"""Build a labeled contact sheet from canonical per-AOV EXR outputs."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


CANONICAL_AOVS = [
    "RGBcolor",
    "Raw Lighting",
    "Diffuse",
    "Global Illumination",
    "Reflection",
    "Specular",
    "Refraction",
    "SSS2",
    "Self Illumination",
    "Caustics",
    "Atmosphere",
    "Background",
    "Back to Beauty",
]
BLACK_FALLBACK_AOVS: set[str] = set()
LOG_PREVIEW_AOVS = {"Atmosphere", "Reflection", "Refraction", "Specular"}
BACK_TO_BEAUTY_TERMS = [
    "global_illumination",
    "reflection",
    "specular",
    "refraction",
    "self_illumination",
    "caustics",
    "atmosphere",
    "sss2",
    "background",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--tile-size", type=int, default=256)
    return parser.parse_args()


def safe_name(name: str) -> str:
    return name.lower().replace(" ", "_")


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    ]
    font_path = next((path for path in candidates if Path(path).exists()), None)
    return ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()


def ensure_black_exr(path: Path, size: int) -> None:
    if path.exists():
        return
    subprocess.run(
        [
            "magick",
            "-size",
            f"{size}x{size}",
            "xc:black",
            "-define",
            "exr:color-type=RGB",
            str(path),
        ],
        check=True,
    )


def exr_to_png(exr: Path, png: Path, size: int, *, log_preview: bool = False) -> None:
    command = ["magick", str(exr), "-colorspace", "sRGB"]
    if log_preview:
        command += ["-evaluate", "log", "8"]
    command += ["-auto-level", "-resize", f"{size}x{size}", str(png)]
    subprocess.run(command, check=True)


def build_back_to_beauty(run_dir: Path) -> Path:
    aov_dir = run_dir / "exr" / "aovs"
    recon_dir = run_dir / "reconstruction"
    recon_dir.mkdir(parents=True, exist_ok=True)

    product = recon_dir / "raw_lighting_times_diffuse.exr"
    subprocess.run(
        [
            "magick",
            str(aov_dir / "raw_lighting.exr"),
            str(aov_dir / "diffuse.exr"),
            "-compose",
            "Multiply",
            "-composite",
            str(product),
        ],
        check=True,
    )

    current = product
    for index, term in enumerate(BACK_TO_BEAUTY_TERMS):
        next_path = recon_dir / f"back_to_beauty_step_{index:02d}.exr"
        subprocess.run(
            [
                "magick",
                str(current),
                str(aov_dir / f"{term}.exr"),
                "-compose",
                "Plus",
                "-composite",
                str(next_path),
            ],
            check=True,
        )
        current = next_path

    final_path = recon_dir / "back_to_beauty.exr"
    if final_path.exists():
        final_path.unlink()
    current.rename(final_path)
    return final_path


def beauty_to_png(beauty: Path, png: Path, size: int) -> bool:
    if not beauty.exists():
        return False
    image = Image.open(beauty).convert("RGB")
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (size, size), (0, 0, 0))
    canvas.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    canvas.save(png)
    return True


def update_manifest(run_dir: Path, sheet_path: Path, preview_dir: Path, reconstruction_exr: Path | None) -> None:
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.exists():
        return
    with manifest_path.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    files = manifest.setdefault("files", {})
    files["contact_sheet"] = sheet_path.relative_to(run_dir).as_posix()
    files["contact_sheet_preview_dir"] = preview_dir.relative_to(run_dir).as_posix()
    if reconstruction_exr is not None:
        files["back_to_beauty_exr"] = reconstruction_exr.relative_to(run_dir).as_posix()
    with manifest_path.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")


def main() -> None:
    args = parse_args()
    run_dir = args.run_dir
    aov_dir = run_dir / "exr" / "aovs"
    preview_dir = run_dir / "contact-sheet-previews"
    preview_dir.mkdir(parents=True, exist_ok=True)

    title_font = font(20)
    label_font = font(20)
    note_font = font(13)
    tile_size = args.tile_size
    tile_w = tile_size + 32
    tile_h = tile_size + 70

    tiles = []
    reconstruction_exr = build_back_to_beauty(run_dir)
    for aov in CANONICAL_AOVS:
        exr = aov_dir / f"{safe_name(aov)}.exr"
        if aov == "Back to Beauty":
            exr = reconstruction_exr
        if aov in BLACK_FALLBACK_AOVS:
            ensure_black_exr(exr, 512)
        if aov != "RGBcolor" and not exr.exists():
            raise SystemExit(f"missing EXR for {aov}: {exr}")

        png = preview_dir / f"{safe_name(aov)}.png"
        if aov == "RGBcolor" and (run_dir / "beauty" / "rgb_color.exr").exists():
            exr_to_png(run_dir / "beauty" / "rgb_color.exr", png, tile_size)
        elif aov == "RGBcolor" and beauty_to_png(run_dir / "beauty" / "rgb_color.png", png, tile_size):
            pass
        else:
            exr_to_png(exr, png, tile_size, log_preview=aov in LOG_PREVIEW_AOVS)
        image = Image.open(png).convert("RGB")

        tile = Image.new("RGB", (tile_w, tile_h), (24, 26, 30))
        tile.paste(image, (16, 16))
        draw = ImageDraw.Draw(tile)
        draw.text((16, tile_size + 26), aov, fill=(240, 240, 235), font=label_font)
        if aov in BLACK_FALLBACK_AOVS:
            draw.text(
                (16, tile_size + 50),
                "black fallback in Cycles smoke test",
                fill=(180, 180, 170),
                font=note_font,
            )
        tiles.append(tile)

    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    header_h = 54
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h + header_h), (15, 17, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (16, 14),
        "Synthetic Dataset AOV Smoke Test - vfx_beauty_aov_v2",
        fill=(245, 245, 240),
        font=title_font,
    )
    draw.text(
        (16, 38),
        "Per-AOV EXR previews from Blender/Cycles test scene",
        fill=(185, 188, 190),
        font=note_font,
    )
    for index, tile in enumerate(tiles):
        x = (index % cols) * tile_w
        y = header_h + (index // cols) * tile_h
        sheet.paste(tile, (x, y))

    sheet_path = run_dir / "aov_contact_sheet.png"
    sheet.save(sheet_path)
    update_manifest(run_dir, sheet_path, preview_dir, reconstruction_exr)
    print(sheet_path)


if __name__ == "__main__":
    main()
