# FY28 account carve tool

Engine, settings and page-data scripts for the FY28 account book carve. Process, rules and run steps live in the SOP:
"Account Book Carve: SOP and Reference (FY28 edition)" (Google Doc). Parts A and B: the process. Part D (proposed): recovery and rebuild.

Not in this repo (kept out on purpose): DBX and Book Index CSV exports, run outputs (runs/), page data folders, workbooks.
Re-fetch inputs from the "FY28 Fullcast_ Custom Field Prep" Google Sheet.

Main entry points: build_carve.py (engine; --method fullcast|engine), make_page_data.py, set_stage.py, check_book_index.py,
make_mm_us_settings.py. Settings per segment: segments/*.json. golden/ holds frozen replay checks.


## Ranking Matrix test: standing steps (Nov 12, Adam)
When the saved plan for an iteration has the Ranking Matrix test on: (1) build the 10 combinations (ranking_matrix_test.py; builds can run 3 to 4 at a time, same results), (2) score them, (3) merge the segment's rows into test_runs/ranking_matrix_rows.json (replacing that segment's old rows) and publish it to the dashboard dataset `ranking_matrix`, without waiting for a request in chat. No winner is flagged; a recommendation only when Adam asks.

## Intake settings check (standing steps, Nov 12, Adam)
Every iteration: (1) Claude copies the saved plan to plan_form.json and runs `plan_to_build.py pre` (stops on an unknown plan field, a wrong hard-lock column, or a Book Index that fails check_book_index.py); (2) the build uses the `set_args` it prints; (3) `plan_to_build.py post <run_folder> <pre.json>` compares every saved setting with run_meta.json and writes settings_check.json; a MISMATCH blocks publishing until Adam accepts it; (4) `plan_to_build.py rows` adds the saved-vs-used rows to the dashboard Inputs tab (dataset run_inputs). The Ranking Matrix test takes `--plan plan_form.json` (same translator) and `--jobs 4`.

## Alignment basis (Nov 12)
Two ways to count geo and vertical alignment, both reported on every engine run (engine_book_summary.csv): **Total accounts** (`geo_aligned_pct`, `vertical_aligned_pct`: share of the book's accounts that match; each account is checked on its OWN geography and its OWN vertical. Nov 12: vertical was the ultimate parent's value applied to every account in the family; it is now the account's own, like geography) and **Aggregated family** (`geo_aligned_fam_pct`, `vertical_aligned_fam_pct`, `geo_vert_aligned_fam_pct`: share of the book's families whose ULTIMATE PARENT matches the book's vertical and region; each family counts once, whatever its account count; denominator is the book's hierarchies. Nov 12: changed from the proposal sheet's any-account-matches rule). The intake field "Alignment basis" (plan field `align_basis`: accounts | families, default accounts) sets which pair the goal-met flags and the Proposal Review flags/summary use; the Proposal Review tile can also switch it on the page. The chosen basis also drives trade gating in the engine (families on the aggregated-family basis, accounts otherwise); the other pair is recorded but ignored, and the intake greys out its fields. The Ranking Matrix reports both pairs.

## Starting a run from the saved plan (Nov 12)
Copy the dashboard's saved plan to `plan_form.json`, then run ONE command (it builds, checks the saved plan against what the run used, and writes the check rows):
`python3 plan_to_build.py run plan_form.json "<DBX csv path>" --defaults-from-meta runs/<seg>/<previous run>/run_meta.json`
It stops with MISMATCH if the run did not use the saved plan; never register or publish a run that fails that check. Do not assemble `build_carve.py` commands by hand. If you must, put every setting after ONE `--set` (repeated `--set` flags now accumulate, but older copies of the engine kept only the last).

## Ranking Matrix test: keeping the dashboard tab current (Nov 12)
- Each matrix build now carries `matrix_inputs.json` (DBX, engine, segment file and settings fingerprints). A finished build is reused only if the fingerprint matches today's plan; otherwise it is moved aside as `*_stale_<time>` and rebuilt.
- When all 10 builds are scored, the script merges them into `test_runs/ranking_matrix_rows.json` itself (replacing that segment's rows).
- `plan_to_build.py run` starts the matrix on the same saved plan when the plan has the test on.
- The last step is the dashboard: publish `test_runs/ranking_matrix_rows.json` to the dataset `ranking_matrix` (Claude does this; it cannot run from the Mac). Check: the segment's rows in the dataset show the plan's settings string (basis, goals) and a built_at after the run.

## Dashboard page: master copy and Intake checks (Nov 17, Adam approved)
- The page is published with the leading indentation stripped (saves about 10 KB). The READABLE MASTER is `page/index_formatted.html`: edit it, strip leading spaces (`re.sub(r'(?m)^[ ]+','',text)`), publish to doc `files/index.html`. Never edit the live copy by hand; before each publish confirm the stripped master equals the live page. Size limit: 262,144 bytes JSON-escaped, any trim or limit change needs Adam's approval first.
- `build_intake_lists.py` rebuilds `../intake_lists.json` (DBX and Book Index files with times, Hard Lock header names and letters for the newest 4 DBX files, each segment's lock-column list and settings values). Run it and publish to dataset `intake_lists` before every new iteration; the Intake checks are only as fresh as its refreshed stamp.
- Intake checks (warnings do not block Save; errors do): newer DBX or Book Index file in the folder; file differs from the previous run's; settings file differs from the previous run; hard-lock column name and letter match the DBX header and the segment's lock list.
