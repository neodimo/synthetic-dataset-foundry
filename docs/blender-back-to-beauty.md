# Back-to-Beauty AOV Contract

The dataset-facing beauty stack should use industry-standard VFX AOV names,
independent of the renderer used to generate them. Reference images may label
these as V-Ray elements; for this project, ignore the renderer prefix and keep
the AOV name itself.

## Renderer Choice

Use Cycles for the first Blender implementation. Eevee is useful for fast
previews, but it does not expose the same physically based component passes and
is a poor fit for reconstruction-grade AOVs.

## Core AOV Contract

For each rendered frame, the pipeline should write EXR AOV data containing these
default beauty layer and component layers:

- default RGBA / beauty: `RGBcolor`
- `Raw Lighting`
- `Diffuse`
- `Global Illumination`
- `Reflection`
- `Specular`
- `Refraction`
- `SSS2`
- `Self Illumination`
- `Caustics`
- `Atmosphere`
- `Background`

The beauty reconstruction target is:

```text
RGBcolor =
  (raw_lighting * diffuse)
+ global_illumination
+ reflection
+ specular
+ refraction
+ self_illumination
+ caustics
+ atmosphere
+ sss2
+ background
```

No other math should be applied. The reconstructed result must match the default
`RGBcolor` RGBA layer exactly for a valid back-to-beauty check.

## Blender Implementation Notes

Blender/Cycles does not expose this exact VFX stack as native pass names. The
implementation should map, synthesize, or leave-black the canonical layers
deliberately, and record how each layer was produced in the manifest. The
initial Cycles bridge can use these sources:

- `RGBcolor`: default RGBA beauty layer, sourced from Cycles `Combined`; this
  should be the default layer viewed when opening the multichannel EXR, not an
  additional named AOV layer.
- `Raw Lighting`: direct diffuse lighting contribution before applying the
  `Diffuse` filter when the renderer exposes it. If Blender cannot expose a true
  raw-light layer, record the approximation in the manifest.
- `Diffuse`: diffuse material color/filter contribution. Renderer-specific names
  such as `DiffuseFilter` or `Albedo` should be normalized to `Diffuse`.
- `Global Illumination`: indirect diffuse contribution, exported as a final
  contribution layer. In Cycles this means `Diffuse Indirect * Diffuse Color`.
- `Reflection`: glossy reflection contribution, exported as a final
  contribution layer. In Cycles this means `Glossy Indirect * Glossy Color`.
- `Specular`: direct glossy/specular highlight contribution when separable,
  exported as a final contribution layer. In Cycles this means
  `Glossy Direct * Glossy Color`.
- `Refraction`: transmission/refraction contribution, exported as a final
  contribution layer. In Cycles this means transmission lighting multiplied by
  `Transmission Color`.
- `SSS2`: subsurface contribution when the shader graph provides it.
- `Self Illumination`: emission contribution.
- `Caustics`: caustic contribution if enabled and exposed; otherwise black.
- `Atmosphere`: volume/world atmosphere contribution when present.
- `Background`: environment/background contribution.

Auxiliary ground-truth passes remain useful for ML and validation, but they are
not part of the beauty sum:

- `Depth` / `Z`
- `Normal`
- `Vector`
- `IndexOB`
- `IndexMA`
- `CryptoObject`
- `CryptoMaterial`
- `CryptoAsset`

## Known Gaps

- Cycles pass names and availability can change across Blender versions.
- Some shader closures do not map cleanly to the canonical VFX buckets.
- Volumetrics, transparency, holdouts, denoising, color management, and
  compositor nodes can complicate exact reconstruction.
- Cryptomatte and index passes are better for labels than visible mask colors.
- Use `Standard` view transform and linear EXR data when measuring numerical
  reconstruction error.
- On Blender 5.1.2 compositor File Output nodes and slots default to
  `save_as_render=True`; reconstruction EXRs should set this to `False` and pin
  the linear colorspace explicitly.
- Current smoke-test-only `SSS2`, `Caustics`, and `Atmosphere` channels are
  isolated render-layer outputs. They are useful for visual AOV tests but are
  not exact same-render beauty contributions until the renderer exposes or
  synthesizes them from the same pixels as `RGBcolor`.

## Minimal Dataset Implementation

`scripts/render_recipe.py` now exports the normalized Cycles components used by
the contract and a compositor-built `back_to_beauty.exr` for every dataset
frame. Components absent from the minimal recipe (`SSS2`, `Caustics`, and
`Atmosphere`) are explicitly mapped to black in the manifest. The standalone
validator measures RGB channels in decoded scene-linear EXR pixels with a
default maximum-error tolerance of `0.002`, appropriate for half-float output.

Reproducibility is measured from decoded pixel arrays. Raw EXR file hashes are
retained for artifact integrity, but are not used as cross-run identity because
container metadata can change between otherwise identical renders.

## Dataset Policy

The first dataset framework should treat EXR AOV data as the canonical render
artifact, with PNG/JPEG previews generated only for inspection. Multilayer EXR
is preferred when the active Blender build allows it; per-AOV EXR files are the
fallback. Per-frame metadata should record the recipe version, seed, camera
matrix, object IDs, material IDs, AOV contract version, Blender version, and the
source/mapping used for each canonical AOV.

On the current Blender 5.1.2 host, `OPEN_EXR_MULTILAYER` appears in RNA enum
metadata but is rejected when assigned in a headless render script. Keep that as
a known implementation issue until the output writer is hardened.
