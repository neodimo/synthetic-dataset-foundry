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

