# Blender 5.1 Back-to-Beauty Research

This note records the Blender 5.1.2 findings for making the canonical VFX AOV
contract reconstruct the default beauty image without extra grading.

## Target Equation

```text
RGBcolor =
  (Raw Lighting * Diffuse)
+ Global Illumination
+ Reflection
+ Specular
+ Refraction
+ Self Illumination
+ Caustics
+ Atmosphere
+ SSS2
+ Background
```

`RGBcolor` is the default `RGBA` layer in the multichannel EXR. It should not be
duplicated as a named `RGBcolor` AOV in the same multichannel file.

## Blender 5.1.2 Runtime Facts

- Host Blender: `5.1.2`.
- OCIO is available: `2.5.0`.
- The bundled OCIO config includes `Linear Rec.709`, `ACEScg`, and
  `ACES2065-1`.
- The runtime default scene view transform is `AgX`, but the scripts set
  `Standard`, exposure `0`, gamma `1`.
- Compositor `File Output` nodes default to `save_as_render=True`.
- Compositor `File Output` nodes and slots can be pinned to
  `Linear Rec.709`.
- Blender's scene render output accepts regular `OPEN_EXR`; the compositor
  `File Output` node accepts `OPEN_EXR_MULTILAYER`.

## Correct Color Handling for Math Validation

Back-to-beauty checks must happen in scene-linear EXR data. PNG contact sheets
are display previews only.

For reconstruction outputs:

- Use OpenEXR, preferably half float or full float.
- Set compositor File Output node `save_as_render = False`.
- Set each File Output slot `save_as_render = False`.
- Pin `linear_colorspace_settings.name = "Linear Rec.709"` for the current
  workflow.
- Do not evaluate numerical reconstruction from PNGs or auto-leveled previews.

ACEScg is supported by this Blender build, but switching only the view transform
will not fix reconstruction math. An ACEScg workflow should be a deliberate
pipeline switch: scene-linear render space, texture/input roles, generated
colors, previews, and validation tools all need to agree. For the current smoke
test, `Linear Rec.709` is less confusing and is adequate for proving the math.

## Cycles Pass Mapping

Cycles native component passes are not already the VFX contract layers. Several
Cycles sockets are raw lighting/color-filter pairs. The exported contract layers
must therefore be normalized before the user equation is applied.

Recommended mapping for the current contract:

- `RGBcolor`: Cycles `Image` / Combined, written as default `RGBA`.
- `Raw Lighting`: Cycles `Diffuse Direct`.
- `Diffuse`: Cycles `Diffuse Color`.
- `Global Illumination`: `Diffuse Indirect * Diffuse Color`.
- `Reflection`: `Glossy Indirect * Glossy Color`.
- `Specular`: `Glossy Direct * Glossy Color`.
- `Refraction`: `(Transmission Direct + Transmission Indirect) *
  Transmission Color`, with the manifest recording if one side is empty.
- `Self Illumination`: Cycles `Emission`.
- `Background`: Cycles `Environment`.

This keeps the only exposed multiplication in the final user equation as
`Raw Lighting * Diffuse`. The other exported layers are already final scene
contributions.

## Current Smoke-Test Limitation

The present test scene wires `SSS2`, `Caustics`, and `Atmosphere` from isolated
Cycles scenes into the compositor. That is useful for checking visibility and
labeling, but it is not empirical same-render truth. Those layers cannot exactly
sum back to the main `RGBcolor` unless the default beauty is assembled from the
same isolated components, or Blender/Cycles exposes equivalent same-render
component contributions.

For exact validation, one of these must happen:

- render native Cycles passes and synthesize only mathematically valid contract
  layers from those same pixels;
- build a controlled decomposition renderer where the beauty is explicitly
  assembled from the same component images;
- accept `SSS2`, `Caustics`, and `Atmosphere` as visual smoke-test channels
  until the renderer can expose same-render component truth for them.

## Validation Procedure

1. Render default `RGBA` beauty to the multichannel EXR and a standalone
   scene-linear beauty EXR.
2. Build contract AOV layers in scene-linear EXR space.
3. Reconstruct with the exact target equation.
4. Subtract reconstruction from `RGBcolor`.
5. Report max error, mean absolute error, and RMSE per channel.
6. Generate the labeled contact sheet only after the numeric check is complete.

The contact sheet should include `RGBcolor` first and `Back to Beauty` last, but
it is not the authority for whether the math is correct.
