# Plan

## Milestone 1: Minimal Dataset

- Define scene and dataset manifest schemas.
- Define the VFX-style AOV contract for back-to-beauty checks.
- Render a small object-on-surface dataset.
- Produce RGB, depth, normals, masks, and camera metadata.
- Validate alignment, value ranges, file completeness, and reproducibility.

## Milestone 2: Domain Randomization

- Add bounded camera, lighting, material, and geometry variation.
- Record every sampled parameter.
- Add distribution summaries and duplicate detection.
- Add train, validation, and test partitioning.

## Milestone 3: Reusable Foundry

- Support versioned dataset recipes.
- Add optional Comfy Cloud generation for textures and backgrounds.
- Generate dataset cards, checksums, and release archives.
- Schedule bounded autonomous production and regression runs.
