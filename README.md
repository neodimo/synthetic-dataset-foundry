# Synthetic Dataset Foundry

An autonomous Blender pipeline for producing reproducible, labeled synthetic
datasets for computer-vision and graphics experiments.

## Output

Dataset runs can produce:

- RGB images;
- depth and surface normals;
- semantic and instance masks;
- object coordinates and motion vectors;
- camera and lighting metadata;
- train, validation, and test manifests;
- quality reports and dataset cards.

## Autonomous Loop

1. Resolve a versioned scene specification.
2. Fetch or generate license-compatible assets.
3. Randomize geometry, materials, lighting, cameras, and environment parameters.
4. Render synchronized ground-truth passes in Blender.
5. Validate labels, distributions, missing files, and visual corruption.
6. Package a deterministic dataset release with provenance and checksums.

The foundry is intended to generate evidence and training fixtures, not merely
large folders of attractive pictures.

## Status

Bootstrap phase. The first milestone is a small deterministic dataset with
automated validation and a complete dataset card.

## Minimal Blender Run

The first recipe targets Cycles EXR output with a VFX-style AOV contract that
can be used for back-to-beauty reconstruction checks.

```bash
blender -b --python scripts/render_recipe.py -- \
  --recipe recipes/minimal_object_surface.json \
  --out outputs/minimal-object-surface

python3 scripts/validate_manifest.py outputs/minimal-object-surface/manifest.json

blender -b --python scripts/validate_back_to_beauty.py -- \
  outputs/minimal-object-surface/manifest.json
```

To verify deterministic decoded pixels across two independently rendered runs:

```bash
blender -b --python scripts/verify_rerender.py -- \
  outputs/run-a/manifest.json outputs/run-b/manifest.json
```

See [docs/blender-back-to-beauty.md](docs/blender-back-to-beauty.md) for the
current AOV contract and reconstruction caveats.
