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

### AutoCAD 2024 Core Console probe

Generate the synthetic fixture under `.venv/<job>/fixture.dxf` in the CAD checkout and use that job directory as the process working directory. Run `accoreconsole.exe /i "<fixture.dxf>" /s "<checkout>/cad/t11_core_probe.scr"` in the normal Windows user session. Keep the output log and compare the fixture hash before and after. The probe reports `SV_HOST`, `SV_COMMAND` and, after successful loading, `SV_BOUNDARY`. The script discards changes on exit. Interpret a missing marker or a canceled load using the log even when the process exits successfully.

The AutoCAD 2024 U.61.0.0 engine opened the synthetic DXF and reported ACADVER 24.3 and INSUNITS 4. With SECURELOAD at 1, Core Console canceled loading the adapter from the checkout. The source file hash matched before and after. Use the normal desktop load approval for this project file to proceed with the interactive check.

### AutoCAD 2024 desktop results

On the generated fixture, load the adapter once and configure the three paths above. Run `t11_desktop_probe.scr` through SCRIPT. The script supplies the same entity picks and readings to the public commands. After Python writes the response, zoom out if necessary and run `SVPREVIEW`.

In the Simplified Chinese AutoCAD 2024 desktop, the complete job recorded 3000, 2400, 120, 240, 80 and 173 mm. The candidate measured 3000 × 2400 mm, and SVPREVIEW drew eight unconfirmed edges. The adapter's source check returned true and six model-space entities remained. Removing the Y clear reading from the in-memory test session and running a second job produced an underdetermined result with two preview edges. The fixture was closed without saving and its SHA-256 matched the pre-run hash. Formal export stayed disabled in both jobs.

The desktop run found two AutoLISP type errors. SVS and SVPREVIEW now preserve path strings and the parsed TSV header instead of using the boolean result of AND as data.

### T12 read-only DXF topology

From the integration checkout, run `python -m survey_solver.cad_topology_dxf fixture.dxf --wall-layer SKETCH_INNER --wall-layer SKETCH_OUTER --opening-layer OPENINGS --tolerance-mm 0`. Specify each sketch wall layer separately. The tool reads model-space entities and returns candidates with stable DXF handles. The T11 fixture produced two boundary candidates and eight segments. Repair and confirmation remain separate steps.

### T12 desktop selection and rectangle confirmation

After configuring the checkout and job paths, load `topology_review.lsp` after `survey_solver.lsp`. Run `SVTOPO`, select the relevant model-space entities, and enter the dedicated opening layer and repair suggestion tolerance. Run `SVTOPCHECK` after the bridge completes. The job holds the selection capture and a JSON review report. Boundary numbers are the one-based order of `boundary_candidates` in that report.

To use two reviewed rectangular boundaries, explicitly supply the inner and outer numbers and a JSON file of field measurements. The command verifies the recorded report against its selection capture, saves the chosen CAD segment IDs and creates a new solver project. The supplied measurements determine the candidate dimensions.

~~~text
python cad/run_topology.py JOB_DIR --confirm-rectangle 1 2 --measurements FIELD_PROJECT.json
python cad/run_bridge.py JOB_DIR
~~~

The AutoCAD 2024 desktop check selected all six fixture entities and returned nine segments, two proposed boundaries and one unsupported-slope diagnostic for the deliberately unrelated diagonal. Explicitly confirming boundaries 1 and 2 and reusing the six T11 field readings produced a 3000 × 2400 mm candidate. The selection capture remained byte-identical. This confirmation path handles observed, nested rectangles. General layouts and applying repair suggestions still need their own workflow.

For a reviewed multi-room layout, use `--confirm-layout PLAN.json --measurements FIELD.json`. The plan contains the existing solver `datum` and `layout`, plus `cad_points` mapping each solver P ID to its explicitly chosen source vertex IDs. If the plan has openings, `cad_openings` maps each O ID to its reviewed source handle. A gap decision contains `suggestion` (one-based report index) and `decision` (`accept` or `reject`). To accept a gap with a proposed junction, add `endpoints` with one vertex ID per affected segment in report order. Other suggestions remain available for manual review. Approved endpoint moves apply only to the solver's sketch copy.

An AutoCAD 2024 three-room selection captured 20 lines and one gap suggestion. Rejecting the gap blocked project creation. Accepting its specified endpoints produced a three-room candidate with a 5000 mm measured span, even though the sketch span was 10000 mm. The DXF and selection capture hashes were unchanged.

## T13 editor prototype

Load `measurement_editor.lsp` after the rectangle adapter. `SVM` then offers confidence per reading. `SVE` corrects, disables, logically deletes, restores or changes the confidence of a stable M ID. `SVLOCK` locks a reading or restores its prior confidence. `SVNOTE` redraws yellow viewport-only R marks for active field readings. Editing invalidates the currently selected preview.

At `SVS`, each job includes active solver `measurements`, the complete `measurement_records` catalog, inactive `measurement_status` entries and `measurement_history` with before/after values. The solver uses the active list. The prototype captures edits in the current drawing session and exports those edits to the job JSON. T15 owns reopening this state from disk.

For the physical T13 check, record duplicate observations, leave SVM with Enter and verify both IDs. Correct and disable the second, run SVS, then check the unchanged first input and the inactive second record in the job JSON. Restore the second and lock/unlock it. Verify the status and the solver on each new job, source drawing file hash and entity handles, and disappearance of the yellow marks on redraw.

The AutoCAD 2024 desktop scripts `t13_desktop_probe.scr` and `t13_desktop_restore.scr` exercised this on a fresh fixture. M7 was recorded as 3015 mm, corrected to 3020 mm, locked, unlocked, disabled, deleted and restored. Disabling retained seven catalog entries and used six observations, producing a 3000 mm candidate width. Restoring used all seven observations and produced 3015 mm. Yellow marks displayed the measured values, including the restored 3020 mm observation.

## T14 read-only review prototype

Load `candidate_review.lsp` after the rectangle adapter. Run `SVS` and allow the local launcher to write `review.tsv`. `SVR` displays solver-assigned severity colors as text with measurement references, original and candidate lengths, residuals, decisions and available reasons. The full response JSON remains available in the job directory. `SVVIEW` toggles between the source view and the unconfirmed candidate overlay with dotted marks locating measured reference pairs. The markings are transient and the source entities retain their original drawing properties.

Repeat on synthetic copies with a missing dimension, eligible medium discrepancy, and severe discrepancy. Compare the screen categories and values with `response.json`. Verify the source-view toggle does not delete or change drawing entities. This checkpoint covers read-only review preparation. The real confirmation workflow and AutoCAD viewport checks remain pending.

After a fresh solve, `SVA` offers explicit confirmation of the reviewed candidate. The local process rechecks the input and preview fingerprints, recomputes the candidate and writes a new `confirmed-state.json` only if it is review-ready. Older jobs without fingerprints require a fresh solve. Confirmation leaves formal export disabled. The review and confirmation handlers ran on the restored T13 observations in AutoCAD 2024. A fresh-session alias check and formal delivery acceptance remain pending.

## T15 project snapshot

A fresh rectangle selection records the original inner and outer entity handles. Confirmation stores those associations and the source drawing path with the project. Load `project_resume.lsp` after the rectangle adapter and measurement editor. Open the original drawing in Model space, use `SVOPEN` to select the saved JSON snapshot, then run `SVRESUME` after the local validator finishes. The command checks the saved handles and rectangle geometry before restoring the editor.

The session retains the datum, configuration, observation IDs, inactive observations, and measurement history. The confirmed snapshot remains on disk. Editing the restored readings clears the session's confirmation, and `SVS` creates a new candidate for review. AutoCAD 2024 exercised the file picker, validator, resume command and solve on the synthetic rectangle. Repeating the solve returned the same 3000 mm candidate. A separate restore of inactive M7 produced 3015 mm, with the source DXF unchanged.

For a topology-confirmed layout, the offline session tool reopens the same versioned snapshot, including wall and opening associations. Pass the source drawing to `run_bridge.py` and `confirm_review.py` with `--source` when initially creating that snapshot. The topology confirmation records a fingerprint of the observed selection before any virtual repairs. To check a newly captured selection, pass the original drawing path and the new capture to `verify-capture`. Capture the original entities using the same topology options. Entity selection order can vary.

```text
python -m survey_solver.project_session confirmed-state.json verify-capture original.dxf topology.tsv
python -m survey_solver.project_session confirmed-state.json show
python -m survey_solver.project_session confirmed-state.json solve
python -m survey_solver.project_session confirmed-state.json record field-observation.json
python -m survey_solver.project_session confirmed-state.json correct M1 3010
```

The last three commands save to the versioned state file. A correction or new observation preserves input history and requires review of the new candidate. The observation file contains one existing solver-format measurement object with an unused M ID.

For a multi-room session, also load `topology_review.lsp` before using `SVOPEN` and `SVRESUME`. New layout confirmations embed the original selection so the adapter can check each handle and vertex before restoring reviewed repairs. Older layout snapshots lacking the capture require a fresh reviewed binding. AutoCAD 2024 restored 20 source lines and 10 readings on a synthetic three-room drawing. Editing M1 changed the solved span from 3000 to 3005 mm.

## T16 revision comparison and recovery

Use the same versioned snapshot throughout the edit session. Compare the current candidate against its latest confirmed ancestor before restoring it.

```text
python -m survey_solver.project_session confirmed-state.json compare
python -m survey_solver.project_session confirmed-state.json restore-confirmed
```

The comparison lists changed points, walls, openings and readings by ID. Recovery saves a new revision and recomputes it. The intervening edits and earlier approved candidate remain in history. The restored result requires fresh review.
