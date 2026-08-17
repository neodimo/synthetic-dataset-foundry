# Current State

## 2026-08-16

Milestone 1's minimal four-frame dataset path is validated on Blender 5.1.2.
The manifest schema, canonical AOV mapping, scene-linear EXR reconstruction,
labels, camera metadata, checksums, and decoded-pixel determinism checks are in
place. The controlled recipe reconstructs beauty within half-float tolerance
and rerenders with bit-identical decoded pixels.

The next technical risk is closure coverage: `SSS2`, `Caustics`, and
`Atmosphere` are deliberately black for the minimal recipe, and more complex
transmission has not yet passed the same gate.
