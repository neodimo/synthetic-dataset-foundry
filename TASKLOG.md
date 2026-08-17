# Task Log

## 2026-08-16 — Milestone 1 validation loop

- **What was done — evidence:** Unified the recipe, renderer, and validator on
  `vfx_beauty_aov_v2`; exported normalized Cycles AOV components and a computed
  back-to-beauty EXR per frame; added file-integrity checks, decoded-pixel
  checksums, camera/label validation, numeric reconstruction validation, and a
  two-run determinism verifier. Two independent four-frame Blender 5.1.2 runs
  passed manifest validation. All rerendered decoded pixels matched exactly
  (`max/mean/RMSE = 0`). Back-to-beauty max error was `0.0009765625`; worst RMSE
  was `0.00000762621184860853`, below the `0.002` half-float tolerance.
- **What was done — inference:** The changing raw EXR SHA-256 values are due to
  container-level data rather than render nondeterminism; decoded image arrays
  and all non-checksum manifest metadata were identical.
- **Artifacts:** Source and documentation are in this repository and intended
  to be committed/pushed. Validation runs are deliberate ignored scratch at
  `outputs/milestone1-validation-a/` and
  `outputs/milestone1-validation-b/`.
- **State:** Done for the minimal object-on-surface recipe. Unverified beyond
  this recipe: nonzero SSS, caustic, atmosphere, and transmission-heavy scenes.
- **Next owner + concrete artifact:** Gonzo/next dataset lane should extend
  `recipes/minimal_object_surface.json` or add a focused closure-coverage recipe,
  then run `scripts/validate_back_to_beauty.py` against it.
- **Failure mode:** The earlier renderer declared an AOV contract while writing
  only a beauty EXR, and raw file hashes were initially treated as the
  reproducibility authority. Validators must require actual AOV/reconstruction
  artifacts and compare decoded pixels across rerenders.
