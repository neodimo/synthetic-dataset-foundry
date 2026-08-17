#!/usr/bin/env python3
"""Render a compact Blender scene for checking the canonical beauty AOV stack.

Run with Blender:
  blender -b --python scripts/render_aov_test_scene.py -- \
    --out outputs/aov-test-scene
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


AOV_CONTRACT = "vfx_beauty_aov_v2"
CANONICAL_AOVS = [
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
CUSTOM_AOVS: list[str] = []
AOV_SOURCE_PASSES = {
    "Raw Lighting": "Diffuse Direct",
    "Diffuse": "Diffuse Color",
    "Global Illumination": "Diffuse Indirect",
    "Reflection": "Glossy Indirect",
    "Specular": "Glossy Direct",
    "Refraction": "Transmission Indirect",
    "SSS2": "SSSOnly Image",
    "Self Illumination": "Emission",
    "Caustics": "CausticsOnly Image",
    "Atmosphere": "AtmosphereOnly Image",
    "Background": "Environment",
    "RGB Color": "Image",
}
SCENE_LINEAR_COLORSPACE = "Linear Rec.709"


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--samples", type=int, default=192)
    parser.add_argument("--resolution", type=int, default=640)
    return parser.parse_args(script_args)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def set_input(node: bpy.types.Node, name: str, value) -> None:
    socket = node.inputs.get(name)
    if socket is not None:
        socket.default_value = value


def make_principled(name: str, color, roughness=0.45, metallic=0.0, **extra) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        set_input(bsdf, "Base Color", color)
        set_input(bsdf, "Roughness", roughness)
        set_input(bsdf, "Metallic", metallic)
        for key, value in extra.items():
            set_input(bsdf, key, value)
    return mat


def make_emission(name: str, color, strength=2.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = color
    emission.inputs["Strength"].default_value = strength
    output = nodes.new("ShaderNodeOutputMaterial")
    mat.node_tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return mat


def make_glass(name: str, color=(0.88, 0.98, 1.0, 1.0), roughness=0.0, ior=1.45) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    glass = nodes.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = color
    glass.inputs["Roughness"].default_value = roughness
    glass.inputs["IOR"].default_value = ior
    output = nodes.new("ShaderNodeOutputMaterial")
    mat.node_tree.links.new(glass.outputs["BSDF"], output.inputs["Surface"])
    return mat


def add_constant_aov(mat: bpy.types.Material, aov_name: str, color) -> None:
    nodes = mat.node_tree.nodes
    color_node = nodes.new("ShaderNodeRGB")
    color_node.outputs["Color"].default_value = color
    aov_output = nodes.new("ShaderNodeOutputAOV")
    aov_output.aov_name = aov_name
    mat.node_tree.links.new(color_node.outputs["Color"], aov_output.inputs["Color"])


def make_atmosphere_material() -> bpy.types.Material:
    mat = bpy.data.materials.new("mat_textured_volumetric_atmosphere")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()

    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.7
    noise.inputs["Detail"].default_value = 15.0
    noise.inputs["Roughness"].default_value = 0.62

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.18, 0.68, 0.82, 1.0)

    density_scale = nodes.new("ShaderNodeMath")
    density_scale.operation = "MULTIPLY"
    density_scale.inputs[1].default_value = 0.055

    volume = nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (0.55, 0.82, 0.92, 1.0)
    volume.inputs["Density"].default_value = 0.055
    volume.inputs["Anisotropy"].default_value = 0.62
    output = nodes.new("ShaderNodeOutputMaterial")
    aov_output = nodes.new("ShaderNodeOutputAOV")
    aov_output.aov_name = "Atmosphere"

    links = mat.node_tree.links
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(noise.outputs["Fac"], density_scale.inputs[0])
    links.new(density_scale.outputs["Value"], volume.inputs["Density"])
    links.new(volume.outputs["Volume"], output.inputs["Volume"])
    links.new(ramp.outputs["Color"], aov_output.inputs["Color"])
    return mat


def make_caustics_aov_material() -> bpy.types.Material:
    mat = bpy.data.materials.new("mat_caustics_aov_receiver")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()

    wave = nodes.new("ShaderNodeTexWave")
    wave.inputs["Scale"].default_value = 18.0
    wave.inputs["Distortion"].default_value = 8.0

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.58
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.0, 0.92, 1.0, 1.0)

    transparent = nodes.new("ShaderNodeBsdfTransparent")
    output = nodes.new("ShaderNodeOutputMaterial")
    aov_output = nodes.new("ShaderNodeOutputAOV")
    aov_output.aov_name = "Caustics"

    links = mat.node_tree.links
    links.new(wave.outputs["Color"], ramp.inputs["Fac"])
    links.new(transparent.outputs["BSDF"], output.inputs["Surface"])
    links.new(ramp.outputs["Color"], aov_output.inputs["Color"])
    return mat


def look_at(obj: bpy.types.Object, target: Vector) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def configure_render(scene: bpy.types.Scene, args: argparse.Namespace) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = False
    scene.cycles.caustics_reflective = True
    scene.cycles.caustics_refractive = True
    scene.cycles.max_bounces = 10
    scene.cycles.transparent_max_bounces = 10
    scene.cycles.transmission_bounces = 8
    scene.cycles.volume_bounces = 4
    scene.render.resolution_x = args.resolution
    scene.render.resolution_y = args.resolution
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    if hasattr(scene.render.image_settings, "linear_colorspace_settings"):
        scene.render.image_settings.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE


def enable_passes(view_layer: bpy.types.ViewLayer) -> list[str]:
    requested = [
        "use_pass_combined",
        "use_pass_diffuse_direct",
        "use_pass_diffuse_indirect",
        "use_pass_diffuse_color",
        "use_pass_glossy_direct",
        "use_pass_glossy_indirect",
        "use_pass_glossy_color",
        "use_pass_transmission_direct",
        "use_pass_transmission_indirect",
        "use_pass_transmission_color",
        "use_pass_subsurface_direct",
        "use_pass_subsurface_indirect",
        "use_pass_subsurface_color",
        "use_pass_emit",
        "use_pass_environment",
        "use_pass_z",
        "use_pass_normal",
        "use_pass_vector",
        "use_pass_object_index",
        "use_pass_material_index",
    ]
    enabled = []
    for attr in requested:
        if hasattr(view_layer, attr):
            setattr(view_layer, attr, True)
            enabled.append(attr)
    return enabled


def enable_custom_aovs(view_layer: bpy.types.ViewLayer) -> list[str]:
    existing = {aov.name for aov in view_layer.aovs}
    enabled = []
    for name in CUSTOM_AOVS:
        if name not in existing:
            aov = view_layer.aovs.add()
            aov.name = name
            aov.type = "COLOR"
        enabled.append(name)
    return enabled


def build_scene() -> None:
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("aov_test_world")
    scene.world.color = (0.04, 0.06, 0.09)

    floor_mat = make_principled("mat_floor_diffuse", (0.55, 0.55, 0.50, 1), roughness=0.65)
    red_mat = make_principled("mat_red_diffuse", (0.9, 0.12, 0.07, 1), roughness=0.55)
    metal_mat = make_principled(
        "mat_blue_metal_reflection",
        (0.18, 0.35, 0.85, 1),
        roughness=0.18,
        metallic=1.0,
    )
    glass_mat = make_glass("mat_glass_refraction", roughness=0.0, ior=1.45)
    sss_mat = make_principled(
        "mat_baby_skin_sss",
        (1.0, 0.56, 0.42, 1),
        roughness=0.34,
        **{
            "Subsurface Weight": 1.0,
            "Subsurface Radius": (1.0, 0.48, 0.26),
            "Subsurface Scale": 0.24,
            "Subsurface IOR": 1.36,
        },
    )
    add_constant_aov(sss_mat, "SSS2", (1.0, 0.46, 0.30, 1.0))
    emit_mat = make_emission("mat_self_illumination", (0.0, 0.9, 0.7, 1), strength=2.5)
    atmosphere_mat = make_atmosphere_material()
    caustics_aov_mat = make_caustics_aov_material()

    bpy.ops.mesh.primitive_plane_add(size=7.0, location=(0, 0, 0))
    floor = bpy.context.object
    floor.name = "aov_floor"
    floor.data.materials.append(floor_mat)

    bpy.ops.mesh.primitive_cube_add(size=0.9, location=(-1.35, -0.25, 0.45), rotation=(0, 0, 0.4))
    cube = bpy.context.object
    cube.name = "diffuse_cube"
    cube.data.materials.append(red_mat)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.52, location=(0.05, -0.35, 0.52))
    sphere = bpy.context.object
    sphere.name = "reflective_sphere"
    sphere.data.materials.append(metal_mat)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.48, location=(1.22, -0.2, 0.48))
    glass = bpy.context.object
    glass.name = "refractive_sphere"
    glass.data.materials.append(glass_mat)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.42, location=(-0.72, -1.12, 0.42))
    sss = bpy.context.object
    sss.name = "sss_sphere"
    sss.data.materials.append(sss_mat)

    bpy.ops.mesh.primitive_cube_add(size=4.8, location=(0.18, -0.72, 2.15))
    atmosphere = bpy.context.object
    atmosphere.name = "textured_volumetric_atmosphere"
    atmosphere.scale = (0.9, 0.78, 1.35)
    atmosphere.data.materials.append(atmosphere_mat)

    bpy.ops.mesh.primitive_plane_add(
        size=1.25,
        location=(1.04, -0.08, 0.018),
        rotation=(0, 0, math.radians(18)),
    )
    caustics_receiver = bpy.context.object
    caustics_receiver.name = "caustics_aov_receiver"
    caustics_receiver.scale = (1.25, 0.62, 1.0)
    caustics_receiver.data.materials.append(caustics_aov_mat)

    bpy.ops.mesh.primitive_cube_add(size=0.35, location=(0.85, 0.9, 0.55), rotation=(0.25, 0.15, 0.6))
    emitter = bpy.context.object
    emitter.name = "self_illumination_cube"
    emitter.data.materials.append(emit_mat)

    bpy.ops.object.light_add(type="AREA", location=(-2.4, -3.0, 4.2))
    key = bpy.context.object
    key.name = "large_softbox_key"
    key.data.energy = 460
    key.data.size = 4.0

    bpy.ops.object.light_add(type="POINT", location=(2.2, 1.7, 1.8))
    rim = bpy.context.object
    rim.name = "cyan_rim_light"
    rim.data.energy = 65
    rim.data.color = (0.55, 0.85, 1.0)

    bpy.ops.object.light_add(type="SPOT", location=(-1.8, -2.6, 2.45))
    atmosphere_spot = bpy.context.object
    atmosphere_spot.name = "atmosphere_texture_spot"
    atmosphere_spot.data.energy = 360
    atmosphere_spot.data.color = (0.5, 0.86, 1.0)
    atmosphere_spot.data.spot_size = math.radians(42)
    atmosphere_spot.data.spot_blend = 0.72
    look_at(atmosphere_spot, Vector((0.12, -0.58, 0.82)))

    bpy.ops.object.light_add(type="POINT", location=(-1.85, -2.45, 2.15))
    caustic_key = bpy.context.object
    caustic_key.name = "refractive_caustic_key"
    caustic_key.data.energy = 90
    caustic_key.data.shadow_soft_size = 0.045
    caustic_key.data.color = (0.78, 0.98, 1.0)

    bpy.ops.object.camera_add(location=(3.1, -4.2, 2.35))
    camera = bpy.context.object
    camera.data.lens = 48
    look_at(camera, Vector((0.0, 0.05, 0.55)))
    scene.camera = camera


def safe_name(name: str) -> str:
    return name.lower().replace(" ", "_")


def configure_linear_exr_output(node: bpy.types.Node, *, multilayer: bool = True) -> None:
    node.save_as_render = False
    node.format.file_format = "OPEN_EXR_MULTILAYER" if multilayer else "OPEN_EXR"
    node.format.color_depth = "16"
    node.format.exr_codec = "ZIP"
    node.format.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE


def add_linear_output_item(node: bpy.types.Node, name: str) -> None:
    node.file_output_items.new("RGBA", name)
    item = node.file_output_items[name]
    item.save_as_render = False
    item.format.file_format = "OPEN_EXR"
    item.format.color_depth = node.format.color_depth
    item.format.exr_codec = node.format.exr_codec
    item.format.linear_colorspace_settings.name = SCENE_LINEAR_COLORSPACE


def setup_isolated_scene(scene: bpy.types.Scene, name: str, mesh_names: set[str], light_names: set[str] | None = None) -> bpy.types.Scene:
    existing = bpy.data.scenes.get(name)
    if existing is not None:
        bpy.data.scenes.remove(existing)
    isolated = bpy.data.scenes.new(name)
    isolated.render.engine = scene.render.engine
    isolated.render.resolution_x = scene.render.resolution_x
    isolated.render.resolution_y = scene.render.resolution_y
    isolated.render.film_transparent = scene.render.film_transparent
    isolated.view_settings.view_transform = scene.view_settings.view_transform
    isolated.view_settings.look = scene.view_settings.look
    isolated.view_settings.exposure = scene.view_settings.exposure
    isolated.view_settings.gamma = scene.view_settings.gamma
    isolated.cycles.samples = scene.cycles.samples
    isolated.cycles.use_denoising = scene.cycles.use_denoising
    isolated.cycles.caustics_reflective = scene.cycles.caustics_reflective
    isolated.cycles.caustics_refractive = scene.cycles.caustics_refractive
    isolated.cycles.max_bounces = scene.cycles.max_bounces
    isolated.cycles.transparent_max_bounces = scene.cycles.transparent_max_bounces
    isolated.cycles.transmission_bounces = scene.cycles.transmission_bounces
    isolated.cycles.volume_bounces = scene.cycles.volume_bounces
    isolated.world = scene.world

    for obj in scene.objects:
        include_light = obj.type == "LIGHT" and (light_names is None or obj.name in light_names)
        if obj.type == "CAMERA" or include_light or obj.name in mesh_names:
            isolated.collection.objects.link(obj)
    isolated.camera = scene.camera
    return isolated


def setup_caustics_scene(scene: bpy.types.Scene, name: str, include_glass: bool) -> bpy.types.Scene:
    caustics_scene = setup_isolated_scene(scene, name, {"aov_floor"}, set())

    if include_glass:
        source_glass = scene.objects["refractive_sphere"]
        glass = source_glass.copy()
        glass.data = source_glass.data
        glass.animation_data_clear()
        glass.visible_camera = False
        caustics_scene.collection.objects.link(glass)

    light_data = bpy.data.lights.new("caustics_only_photon_key_data", "SPOT")
    light_data.energy = 2400
    light_data.shadow_soft_size = 0.025
    light_data.color = (0.75, 0.98, 1.0)
    light_data.spot_size = math.radians(12)
    light_data.spot_blend = 0.45
    light = bpy.data.objects.new("caustics_only_photon_key", light_data)
    light.location = (-1.85, -2.45, 2.15)
    look_at(light, source_glass.location if include_glass else Vector((1.22, -0.2, 0.48)))
    caustics_scene.collection.objects.link(light)
    return caustics_scene


def source_socket(render_layers: bpy.types.Node, black: bpy.types.Node, aov: str) -> bpy.types.NodeSocket:
    source_name = AOV_SOURCE_PASSES[aov]
    if source_name and source_name in render_layers.outputs:
        return render_layers.outputs[source_name]
    return black.outputs["Color"]


def configure_compositor(
    scene: bpy.types.Scene,
    isolated_scenes: dict[str, bpy.types.Scene],
    out_dir: Path,
) -> dict:
    tree = bpy.data.node_groups.new("canonical_aov_test_compositor", "CompositorNodeTree")
    scene.compositing_node_group = tree

    render_layers = tree.nodes.new("CompositorNodeRLayers")
    render_layers.location = (0, 0)

    isolated_layers = {}
    for offset, (aov, isolated_scene) in enumerate(isolated_scenes.items(), start=1):
        node = tree.nodes.new("CompositorNodeRLayers")
        node.scene = isolated_scene
        node.location = (0, -260 * offset)
        isolated_layers[aov] = node

    black = tree.nodes.new("CompositorNodeRGB")
    black.name = "Black Fallback"
    black.outputs["Color"].default_value = (0, 0, 0, 1)
    black.location = (0, -350)

    exr_node = tree.nodes.new("CompositorNodeOutputFile")
    exr_node.name = "Canonical Multilayer EXR"
    exr_node.directory = str(out_dir / "exr")
    exr_node.file_name = "canonical_aovs"
    configure_linear_exr_output(exr_node)
    exr_node.file_output_items.clear()
    exr_node.location = (520, 120)

    per_aov_dir = out_dir / "exr" / "aovs"
    layer_map = {}
    add_linear_output_item(exr_node, "RGBA")
    tree.links.new(render_layers.outputs["Image"], exr_node.inputs["RGBA"])
    layer_map["RGBcolor"] = "default RGBA beauty layer: Render Layers Image"

    beauty_exr_node = tree.nodes.new("CompositorNodeOutputFile")
    beauty_exr_node.name = "Scene Linear Beauty EXR"
    beauty_exr_node.directory = str(out_dir / "beauty")
    beauty_exr_node.file_name = "rgb_color"
    configure_linear_exr_output(beauty_exr_node)
    beauty_exr_node.file_output_items.clear()
    add_linear_output_item(beauty_exr_node, "RGBA")
    beauty_exr_node.location = (520, 10)
    tree.links.new(render_layers.outputs["Image"], beauty_exr_node.inputs["RGBA"])

    for index, aov in enumerate(CANONICAL_AOVS):
        if aov in isolated_layers:
            source = isolated_layers[aov].outputs["Image"]
        else:
            source = source_socket(render_layers, black, aov)

        add_linear_output_item(exr_node, aov)
        tree.links.new(source, exr_node.inputs[aov])

        single_exr_node = tree.nodes.new("CompositorNodeOutputFile")
        single_exr_node.name = f"{aov} EXR"
        single_exr_node.directory = str(per_aov_dir)
        single_exr_node.file_name = safe_name(aov)
        configure_linear_exr_output(single_exr_node)
        single_exr_node.file_output_items.clear()
        add_linear_output_item(single_exr_node, aov)
        single_exr_node.location = (520, -160 - index * 40)
        tree.links.new(source, single_exr_node.inputs[aov])

        layer_map[aov] = f"{source.node.name} {source.name}" if source.node != black else "black fallback"

    return layer_map


def main() -> None:
    args = parse_args()
    out_dir = args.out
    (out_dir / "exr").mkdir(parents=True, exist_ok=True)
    (out_dir / "exr" / "aovs").mkdir(parents=True, exist_ok=True)
    (out_dir / "beauty").mkdir(parents=True, exist_ok=True)

    clear_scene()
    configure_render(bpy.context.scene, args)
    enabled_passes = enable_passes(bpy.context.view_layer)
    enabled_custom_aovs = enable_custom_aovs(bpy.context.view_layer)
    build_scene()
    isolated_scenes = {
        "SSS2": setup_isolated_scene(
            bpy.context.scene,
            "SSSOnly",
            {"sss_sphere"},
            {"large_softbox_key", "atmosphere_texture_spot"},
        ),
        "Caustics": setup_caustics_scene(bpy.context.scene, "CausticsOnly", include_glass=True),
        "Atmosphere": setup_isolated_scene(
            bpy.context.scene,
            "AtmosphereOnly",
            {"textured_volumetric_atmosphere"},
            {"large_softbox_key", "atmosphere_texture_spot"},
        ),
    }
    layer_map = configure_compositor(bpy.context.scene, isolated_scenes, out_dir)

    blend_path = out_dir / "aov_test_scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    bpy.context.scene.frame_set(1)
    bpy.context.scene.render.filepath = str(out_dir / "beauty" / "rgb_color.png")
    bpy.ops.render.render(write_still=True)

    manifest = {
        "schema_version": 1,
        "aov_contract": AOV_CONTRACT,
        "component_mapping_status": "native_cycles_smoke_test_not_yet_contract_normalized",
        "beauty_formula": "RGBcolor = (Raw Lighting * Diffuse) + Global Illumination + Reflection + Specular + Refraction + Self Illumination + Caustics + Atmosphere + SSS2 + Background",
        "default_rgba_layer": "RGBcolor",
        "canonical_beauty_aovs": CANONICAL_AOVS,
        "aov_aliases": AOV_ALIASES,
        "aov_source_passes": layer_map,
        "enabled_pass_attributes": enabled_passes,
        "enabled_custom_aovs": enabled_custom_aovs,
        "color_management": {
            "view_transform": bpy.context.scene.view_settings.view_transform,
            "look": bpy.context.scene.view_settings.look,
            "exposure": bpy.context.scene.view_settings.exposure,
            "gamma": bpy.context.scene.view_settings.gamma,
            "scene_linear_colorspace": SCENE_LINEAR_COLORSPACE,
            "compositor_exr_save_as_render": False,
        },
        "files": {
            "blend": blend_path.relative_to(out_dir).as_posix(),
            "beauty_image": "beauty/rgb_color.png",
            "beauty_exr": "beauty/rgb_color.exr",
            "multilayer_exr": "exr/canonical_aovs.exr",
            "per_aov_exr_dir": "exr/aovs",
        },
        "notes": [
            "RGBcolor is the default RGBA beauty layer in the multichannel EXR and is also written as the primary non-AOV render.",
            "Back-to-beauty math is exactly RGBcolor = (Raw Lighting * Diffuse) + Global Illumination + Reflection + Specular + Refraction + Self Illumination + Caustics + Atmosphere + SSS2 + Background.",
            "This smoke script still writes several raw native Cycles sockets directly; docs/blender-5.1-back-to-beauty-research.md records the required normalization before exact validation.",
            "SSS2, Caustics, and Atmosphere are rendered from isolated Cycles scenes wired into the compositor.",
            "Atmosphere is rendered from a volume-only render layer with no emission shader contribution.",
            "Caustics are rendered from a refractive-glass-plus-receiver scene with a tight spot aimed through the glass.",
            "Diffuse is the canonical name; DiffuseFilter and Albedo are treated as renderer aliases.",
        ],
    }
    with (out_dir / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
