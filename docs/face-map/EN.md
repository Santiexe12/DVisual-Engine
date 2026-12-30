# Face Map · Experimental Beta 0.31.0

## Paint a correction

Open **Motion → Face Map** or start from Character with a neutral project. Capture an unobstructed reference. **Assisted** flags missing or unusual landmarks with ! using geometry and comparable neutral views. **Automatic** hides the brush. **Manual** lets you choose the order.

Select a colored region. Hold one index finger briefly in the air over it, move along the feature, then withdraw your hand. Keep clear of your eyes and skin. With the camera stopped, drag on the reference photo. Click missing landmarks first if prompted. Check white points, then choose **Apply stroke** or **Retry**. Undo and redo operate on each stroke. Save to retain changes. Photo storage is optional. Treat saved geometry and stroke paths as personal data.

Complete the views, then choose **Character → Create and fit face** or open an existing neutral character. Inspect the comparison and toggle **Show corrected regions in 3D** before applying a new revision. These are visual guides. Fitting uses corrected neutral landmarks and available hm08 controls. The reference overlay follows visible landmarks near the captured angle. Individual controls remain under **Point editor and settings**.


[Español](../../FACE_MAP.md) · [QA](QA.md) · [Dependencies and targets](manifest.json)

![Synthetic head comparison, before on the left and after on the right](../assets/face-map-review.png)

## Quick start

Extract into a fresh directory. Use D’Visual’s Python 3.11 tracking environment with PySide6, Pillow, OpenCV, NumPy and jsonschema. Keep the pinned MPFB2 2.0.18 backend in Character Studio for Blender. See [development setup](../DEVELOPMENT.md). Run `python face_map_studio.py` from DVisualStudio_PORTABLE or select Face Map in Facial, Motion or Character. The source copy is separate from the published 0.30 installers. Avoid concurrent edits from the Character window. Reopen the project there after applying a revision.

For a camera-free trial, copy and open `multicam_mocap_core/examples/face_map_synthetic`. Its three annotated views contain synthetic coordinates only. Create a neutral Character project and fit. The two rows show front and profile. Rotate with the slider. Run `python face_map_studio.py --inspect multicam_mocap_core/examples/face_map_synthetic` for a headless check. Use `--fit SESSION --character PROJECT` to calculate metrics without applying changes.

## Authoring

1. Only use authorized references. Register official local face weights through Facial and hands through Motion. Select the face model folder containing model.json. Check licenses and hashes before use. Without models, import an image manually, confirm its angle and annotate at least six well-spaced landmarks per view. Use the source mirror option only for an already mirrored input. Preview mirroring is independent.
2. Choose a profile and a slot. Capture after two seconds, enable one-shot stable capture or import an image. Keep hands out of photos. Upgrade from 3 to 6 to 20 without redoing accepted views. Detailed mode reserves a frontal holdout and six expression slots. Keep lighting, distance and focal length consistent.
3. Select the accepted front view. Match the pose, start the camera, choose a region and arm one index, both indices or trace. Point without touching your face or eyes. Hold about 450 ms, finish any trace, remove hands and review before confirming with Ctrl+Enter. Esc cancels. Re-arm after losing the face. Stop the camera to edit by click or arrow keys. Ctrl+Z/Y undo and redo. Exclude hidden points. Mark ears, temples and hairline manually. Sides are anatomical. Coverage counts observations.
4. Open a neutral hm08 project or create a new one. Compare the fitted shape, adjust supported controls and apply to a new revision. Professional mode shows error and runtime metrics. NME measures normalized reprojection error. After manual changes, displayed metrics describe the original solve. Revert from Character. An optional private UV layer in detailed mode leaves unsupported pixels transparent. Inspect shadows, seams and occlusions before compositing.
5. In Motion, enable the live point-cloud monitor, restart the camera and record. Keep neutral with open hands for two seconds. Check L/R labels one hand at a time. Then smile, blink, move your head and fingers, make a fist and pinch. Save the take. Edit curves through its Facial subproject. Add finger motion to an existing time-aligned canonical Motion NPZ. Root and body are preserved. The direct animated GLB uses the last in-memory take. Export later curve edits through Facial Studio.
6. Choose whether to include head rotation and the take. Export the GLB, inspect performance.json and optionally register the result in Project Hub. Import the GLB in Godot 4 and play FaceMap in AnimationPlayer.

## Engineering and privacy

The face_mapping package separates the RGB coordinator, gesture state machine, view quality, revision store, solver, take and export layers. Camera coordinates are unmirrored pixels with x right, y down and positive camera depth. PnP and bounded robust optimization operate on the actual neutral mesh and pinned target deltas. Relative scale only. The optimizer estimates focal length unless K is supplied. The 45-column observations array follows anchors.json. Source codes 0–3 indicate missing, automatic, finger and manual observations. Hands use L/R order, wrist-local XYZ and image XY with validity masks and nanosecond timestamps. Facial v1 is unchanged. See the adjacent JSON schemas, [anchor catalog](anchors.json) and [test limitations](QA.md).

Photo persistence requires opt-in. Geometry, curves and textures can identify their subject. Old revisions retain prior photos. Close the app before deleting your own session directory or private exports. Ordinary deletion is not forensic erasure. Never share private sources or derived personal assets without permission.
