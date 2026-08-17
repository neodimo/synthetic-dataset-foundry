#!/usr/bin/env python3
"""Render a deterministic Blender dataset recipe.

Run with Blender:
  blender -b --python scripts/render_recipe.py -- \
    --recipe recipes/minimal_object_surface.json \
    --out outputs/minimal-object-surface
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import bpy
import OpenImageIO as oiio
from mathutils import Vector


AOV_CONTRACT = "vfx_beauty_aov_v2"
SCENE_LINEAR_COLORSPACE = "Linear Rec.709"
CANONICAL_BEAUTY_AOVS = [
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
]
AOV_ALIASES = {
    "Diffuse": ["DiffuseFilter", "Albedo"],
}
AUXILIARY_AOVS = [
    "Depth",
    "Normal",
    "Vector",
    "IndexOB",
    "IndexMA",
    "CryptoObject",
    "CryptoMaterial",
    "CryptoAsset",
]


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--recipe", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frames", type=int, default=None)
    return parser.parse_args(script_args)


def load_recipe(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_pixels(path: Path) -> str:
    image = oiio.ImageInput.open(str(path))
    if image is None:
        raise RuntimeError(f"could not open rendered image {path}")
    try:
        pixels = image.read_image()
    finally:
        image.close()
    return hashlib.sha256(pixels.tobytes(order="C")).hexdigest()


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def make_principled_material(name: str, spec: dict) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        set_input(bsdf, "Base Color", spec.get("base_color", [0.8, 0.8, 0.8, 1.0]))
        set_input(bsdf, "Roughness", spec.get("roughness", 0.5))
        set_input(bsdf, "Metallic", spec.get("metallic", 0.0))
    return mat


def set_input(node: bpy.types.Node, name: str, value) -> None:
    socket = node.inputs.get(name)
    if socket is not None:
        socket.default_value = value


def look_at(obj: bpy.types.Object, target: Vector) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def configure_render(scene: bpy.types.Scene, recipe: dict, out_dir: Path) -> None:
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1

    cycles = recipe.get("cycles", {})
    scene.cycles.samples = int(cycles.get("samples", 64))
    scene.cycles.use_denoising = False
    if cycles.get("device") == "GPU":
        scene.cycles.device = "GPU"

    resolution = recipe.get("resolution", {})
    scene.render.resolution_x = int(resolution.get("x", 512))
    scene.render.resolution_y = int(resolution.get("y", 512))
    scene.render.film_transparent = False

    # Blender 5.1.2 exposes OPEN_EXR_MULTILAYER in RNA but rejects assigning it
    # in headless runs on this host. Use regular EXR for the first smoke path
    # and keep the AOV contract explicit in the manifest/docs.
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "16"
    scene.render.image_settings.exr_codec = "ZIP"
    if hasattr(scene.render.image_settings, "linear_colorspace_settings"):
        scene.render.image_settings.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE
    scene.render.filepath = str(out_dir / "frames" / "frame_")


def enable_passes(view_layer: bpy.types.ViewLayer) -> list[str]:
    requested = {
        "use_pass_combined": True,
        "use_pass_z": True,
        "use_pass_normal": True,
        "use_pass_vector": True,
        "use_pass_diffuse_direct": True,
        "use_pass_diffuse_indirect": True,
        "use_pass_diffuse_color": True,
        "use_pass_glossy_direct": True,
        "use_pass_glossy_indirect": True,
        "use_pass_glossy_color": True,
        "use_pass_transmission_direct": True,
        "use_pass_transmission_indirect": True,
        "use_pass_transmission_color": True,
        "use_pass_emit": True,
        "use_pass_environment": True,
        "use_pass_shadow": True,
        "use_pass_ambient_occlusion": True,
        "use_pass_object_index": True,
        "use_pass_material_index": True,
        "use_pass_cryptomatte_object": True,
        "use_pass_cryptomatte_material": True,
        "use_pass_cryptomatte_asset": True,
    }
    enabled = []
    for attr, value in requested.items():
        if hasattr(view_layer, attr):
            setattr(view_layer, attr, value)
            enabled.append(attr)
    if hasattr(view_layer, "pass_cryptomatte_depth"):
        view_layer.pass_cryptomatte_depth = 6
    return enabled


def mix_node(tree, operation: str, first, second):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = operation
    node.inputs[0].default_value = 1.0
    color_inputs = [item for item in node.inputs if item.name in {"A", "B"} and item.type == "RGBA"]
    tree.links.new(first, color_inputs[0])
    tree.links.new(second, color_inputs[1])
    return next(item for item in node.outputs if item.type == "RGBA")


def configure_linear_exr_output(tree, source, directory: Path, file_name: str):
    node = tree.nodes.new("CompositorNodeOutputFile")
    node.directory = str(directory)
    node.file_name = file_name
    node.save_as_render = False
    node.format.file_format = "OPEN_EXR_MULTILAYER"
    node.format.color_mode = "RGBA"
    node.format.color_depth = "16"
    node.format.exr_codec = "ZIP"
    node.format.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE
    node.file_output_items.clear()
    node.file_output_items.new("RGBA", "Image")
    item = node.file_output_items["Image"]
    item.save_as_render = False
    item.format.file_format = "OPEN_EXR"
    item.format.color_depth = "16"
    item.format.exr_codec = "ZIP"
    item.format.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE
    tree.links.new(source, node.inputs["Image"])


def configure_aov_compositor(scene: bpy.types.Scene, out_dir: Path, frame_index: int) -> dict[str, str]:
    tree = bpy.data.node_groups.new(f"dataset_aovs_{frame_index:04d}", "CompositorNodeTree")
    scene.compositing_node_group = tree
    layers = tree.nodes.new("CompositorNodeRLayers")
    black = tree.nodes.new("CompositorNodeRGB")
    black.outputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    def socket(name: str):
        return layers.outputs[name] if name in layers.outputs else black.outputs["Color"]

    raw = socket("Diffuse Direct")
    diffuse = socket("Diffuse Color")
    components = {
        "Raw Lighting": raw,
        "Diffuse": diffuse,
        "Global Illumination": mix_node(tree, "MULTIPLY", socket("Diffuse Indirect"), diffuse),
        "Reflection": mix_node(tree, "MULTIPLY", socket("Glossy Indirect"), socket("Glossy Color")),
        "Specular": mix_node(tree, "MULTIPLY", socket("Glossy Direct"), socket("Glossy Color")),
        "Refraction": mix_node(
            tree,
            "MULTIPLY",
            mix_node(tree, "ADD", socket("Transmission Direct"), socket("Transmission Indirect")),
            socket("Transmission Color"),
        ),
        "SSS2": black.outputs["Color"],
        "Self Illumination": socket("Emission"),
        "Caustics": black.outputs["Color"],
        "Atmosphere": black.outputs["Color"],
        "Background": socket("Environment"),
    }
    reconstruction = mix_node(tree, "MULTIPLY", raw, diffuse)
    for name in CANONICAL_BEAUTY_AOVS:
        if name not in {"Raw Lighting", "Diffuse"}:
            reconstruction = mix_node(tree, "ADD", reconstruction, components[name])

    frame_dir = out_dir / "frames" / f"frame_{frame_index:04d}_aovs"
    frame_dir.mkdir(parents=True, exist_ok=True)
    configure_linear_exr_output(tree, layers.outputs["Image"], frame_dir, "rgbcolor")
    for name, source in components.items():
        configure_linear_exr_output(tree, source, frame_dir, name.lower().replace(" ", "_"))
    configure_linear_exr_output(tree, reconstruction, frame_dir, "back_to_beauty")
    return {
        "aov_dir": f"frames/frame_{frame_index:04d}_aovs",
        "rgbcolor_exr": f"frames/frame_{frame_index:04d}_aovs/rgbcolor.exr",
        "back_to_beauty_exr": f"frames/frame_{frame_index:04d}_aovs/back_to_beauty.exr",
    }


def build_scene(recipe: dict, frame_index: int) -> dict:
    rng = random.Random(int(recipe["seed"]) + frame_index)
    scene = bpy.context.scene

    surface_mat = make_principled_material("surface_mat", recipe["surface"]["material"])
    bpy.ops.mesh.primitive_plane_add(size=float(recipe["surface"].get("size", 7.0)), location=(0, 0, 0))
    surface = bpy.context.object
    surface.name = "surface"
    surface.pass_index = 1
    surface.data.materials.append(surface_mat)
    surface.active_material.pass_index = 1

    obj_spec = recipe["objects"][0]
    object_mat = make_principled_material(f"{obj_spec['label']}_mat", obj_spec["material"])
    scale = rng.uniform(*obj_spec.get("scale_range", [0.75, 1.0]))
    xy_range = obj_spec.get("location_xy_range", [-0.25, 0.25])
    loc = (rng.uniform(*xy_range), rng.uniform(*xy_range), scale / 2.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc, rotation=(0, 0, rng.uniform(0, math.tau)))
    primary = bpy.context.object
    primary.name = obj_spec["label"]
    primary.scale = (scale, scale, scale)
    primary.pass_index = 10
    primary.data.materials.append(object_mat)
    primary.active_material.pass_index = 10

    lighting = recipe.get("lighting", {})
    bpy.ops.object.light_add(type="SUN", location=(0, 0, 4))
    sun = bpy.context.object
    sun.name = "sun_key"
    sun.data.energy = float(lighting.get("sun_energy", 2.0))
    sun.rotation_euler = (math.radians(45), 0, math.radians(35))

    bpy.ops.object.light_add(type="AREA", location=(-2.5, -3.0, 4.0))
    area = bpy.context.object
    area.name = "area_fill"
    area.data.energy = float(lighting.get("area_energy", 450.0))
    area.data.size = float(lighting.get("area_size", 4.0))
    look_at(area, Vector((0, 0, 0)))

    camera_spec = recipe["camera"]
    target = Vector(camera_spec.get("target", [0, 0, 0.45]))
    angle = frame_index * math.tau / max(int(recipe.get("frames", 1)), 1)
    radius = float(camera_spec.get("radius", 4.5))
    height = float(camera_spec.get("height", 2.3))
    camera_location = Vector((math.cos(angle) * radius, math.sin(angle) * radius, height))
    bpy.ops.object.camera_add(location=camera_location)
    camera = bpy.context.object
    camera.name = "camera"
    camera.data.lens = float(camera_spec.get("lens_mm", 45))
    look_at(camera, target)
    scene.camera = camera

    return {
        "frame": frame_index,
        "seed": int(recipe["seed"]) + frame_index,
        "camera": {
            "name": camera.name,
            "location": list(camera.location),
            "rotation_euler": list(camera.rotation_euler),
            "lens_mm": camera.data.lens,
        },
        "objects": [
            {
                "name": surface.name,
                "class": "surface",
                "object_index": surface.pass_index,
                "material_index": surface.active_material.pass_index,
            },
            {
                "name": primary.name,
                "class": obj_spec["label"],
                "object_index": primary.pass_index,
                "material_index": primary.active_material.pass_index,
                "location": list(primary.location),
                "scale": list(primary.scale),
                "rotation_euler": list(primary.rotation_euler),
            },
        ],
    }


def render_frames(recipe: dict, recipe_path: Path, out_dir: Path, frame_count: int) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "frames").mkdir(exist_ok=True)
    frame_records = []
    enabled_passes = []

    for frame_index in range(frame_count):
        clear_scene()
        configure_render(bpy.context.scene, recipe, out_dir)
        enabled_passes = enable_passes(bpy.context.view_layer)
        frame_record = build_scene(recipe, frame_index)
        aov_files = configure_aov_compositor(bpy.context.scene, out_dir, frame_index)
        bpy.context.scene.frame_set(frame_index + 1)
        bpy.context.scene.render.filepath = str(out_dir / "frames" / f"frame_{frame_index:04d}.exr")
        bpy.ops.render.render(write_still=True)
        rendered_path = out_dir / "frames" / f"frame_{frame_index:04d}.exr"
        frame_record["files"] = {
            "render_exr": f"frames/frame_{frame_index:04d}.exr",
            **aov_files,
        }
        frame_record["checksums"] = {
            "render_exr_sha256": sha256_file(rendered_path),
            "decoded_pixels_sha256": sha256_pixels(rendered_path),
        }
        frame_records.append(frame_record)

    return {
        "schema_version": 1,
        "dataset": recipe["name"],
        "recipe": str(recipe_path.as_posix()),
        "aov_contract": AOV_CONTRACT,
        "aov_contract_status": "exported_pending_numeric_validation",
        "aov_source_mapping": {
            "Raw Lighting": "Cycles Diffuse Direct",
            "Diffuse": "Cycles Diffuse Color",
            "Global Illumination": "Cycles Diffuse Indirect * Diffuse Color",
            "Reflection": "Cycles Glossy Indirect * Glossy Color",
            "Specular": "Cycles Glossy Direct * Glossy Color",
            "Refraction": "(Cycles Transmission Direct + Transmission Indirect) * Transmission Color",
            "SSS2": "constant black: recipe has no subsurface closure",
            "Self Illumination": "Cycles Emission",
            "Caustics": "constant black: recipe has no caustic component",
            "Atmosphere": "constant black: recipe has no volume/atmosphere component",
            "Background": "Cycles Environment",
        },
        "canonical_beauty_aovs": CANONICAL_BEAUTY_AOVS,
        "aov_aliases": AOV_ALIASES,
        "auxiliary_aovs": AUXILIARY_AOVS,
        "blender_version": bpy.app.version_string,
        "enabled_pass_attributes": enabled_passes,
        "render_settings": {
            "engine": "CYCLES",
            "device": recipe.get("cycles", {}).get("device", "CPU"),
            "samples": int(recipe.get("cycles", {}).get("samples", 64)),
            "scene_linear_colorspace": SCENE_LINEAR_COLORSPACE,
        },
        "frames": frame_records,
    }


def main() -> None:
    args = parse_args()
    recipe = load_recipe(args.recipe)
    frame_count = int(args.frames or recipe.get("frames", 1))
    manifest = render_frames(recipe, args.recipe, args.out, frame_count)
    with (args.out / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
