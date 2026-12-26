# T11 AutoCAD development adapter

The adapter reads a confirmed orthogonal rectangle from the current model tab. Each boundary may be one closed straight lightweight polyline or four connected LINE entities. The adapter records field readings separately and starts the offline Python bridge on a new job directory. Solver previews appear as transient viewport graphics. Use the job's JSON response to inspect the measurements and diagnostics.

## Setup

Load `survey_solver.lsp` in an authorized full AutoCAD test installation using the normal security settings and an already trusted location. Configure these variables at the AutoCAD command prompt with the actual paths.

```lisp
(setq *sv-cad-root* "C:/path/to/to-build")
(setq *sv-python* "C:/path/to/python.exe")
(setq *sv-job-root* "C:/path/to/local-survey-jobs")
```

Create the local job root before the test. It must be writable. The checkout provides `cad/run_bridge.py` and Python must be able to load the DXF dependency. A name conflict for any of `SVNEW`, `SVM`, `SVS`, or `SVPREVIEW` prevents command registration.

## Reproducible check

1. Create a disposable synthetic DXF with `python cad/make_t11_fixture.py fixture.dxf` and open it in AutoCAD. Verify millimetres and record `ACADVER` and the full product version. Record the file hash and the six model-space entity handles.
2. Run `SVNEW`. Select the inner polyline, then all four outer lines. The inner lower-left is P1, with P2, P3 and P4 counterclockwise. P5–P8 follow the same order on the outer ring.
3. Run `SVM` and select the reference corner pairs below with endpoint snapping. Use the specified axis, kind and reading. Press Enter at the first-corner prompt to finish.

| References | Axis | Kind | Field mm |
| --- | --- | --- | ---: |
| P1 P2 | X | Clear | 3000 |
| P1 P4 | Y | Clear | 2400 |
| P5 P1 | Y | Thickness | 120 |
| P2 P6 | X | Thickness | 240 |
| P4 P8 | Y | Thickness | 80 |
| P5 P1 | X | Thickness | 173 |

4. Run `SVS`, then `SVPREVIEW` after Python writes the response. Check that the candidate reports a 3000 by 2400 mm clear rectangle, with eight editable edges in the separate DXF and the expected source readings. The default dimension preferences can adjust nonstandard thickness within the existing policy. A viewport refresh can erase transient lines. Repeat `SVPREVIEW` to redraw the current resolved job.
5. Repeat with one field reading missing. Check the partial or blocked preview and the diagnostics in `response.json`. Try non-millimetre units or a diagonal boundary on a separate test copy. Check that a change to the selected source entities invalidates the captured references.
6. Compare entity handles and the file hash with the initial values. Keep the output and report in the local job folder, and close the fixture without saving.

## Evidence and current limits

This is the T11 rectangle prototype. T12 adds general CAD topology recognition, and T13 adds richer recording and history. This checkpoint requires a real interactive check for entity picking, command collisions, the external process launch, viewport graphics, and source protection. The fixture and bridge checks can run independently.
