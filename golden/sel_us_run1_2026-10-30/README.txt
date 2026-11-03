Golden run for replay tests: SEL US run1 (built Oct 30, lock-rules-2026-10-30, no overrides).

Frozen files (do not edit; checksums in SHA256.txt):
  inputs/DBX_30Oct.csv     the export the run was built from
  inputs/sel_us.json       the segment settings used
  inputs/build_carve.py    the engine as it was BEFORE the input-hash change (Oct 30, 20:46)
  compare_replay.py        comparison script (added Oct 30 after replay test 2)
  inputs/data_gaps.py      helper module the engine imports (added Oct 30 after the first replay test; copy of carve_tool/data_gaps.py)
  expected/                the outputs of that build

Run every command below from inside this golden folder (cd into it first). <scratch_out> must be a NEW or empty folder; the engine refuses a non-empty one, so use a new name for each retry.
Rebuild with the frozen engine (matches expected/ exactly, apart from the items below):
  python3 inputs/build_carve.py inputs/DBX_30Oct.csv <scratch_out> --segment inputs/sel_us.json --iteration run1

Rebuild with the live engine (carve_tool/build_carve.py, which now records an inputs block):
  python3 ../../build_carve.py inputs/DBX_30Oct.csv <scratch_out> --segment inputs/sel_us.json --iteration run1
  Same results; run_meta.json gains one extra key, "inputs" (file names and SHA-256 hashes).
  The inputs hashes for DBX_30Oct.csv and sel_us.json equal the checksums in SHA256.txt.

To compare: python3 compare_replay.py <scratch_out>   (prints PASS or FAIL per file; applies the ignore rules below).
Ignore when comparing: fullcast_lock_upload.csv column iteration_date (stamps the build date);
stage.json (not compared); the "inputs" key in run_meta.json when using the live engine.
Compare everything else exactly.

Verified Oct 30: two fresh rebuilds matched each other and the saved run; the live engine rebuild also matched.
The original engine backup is carve_tool/build_carve_pre_inputhash_backup.py (identical to inputs/build_carve.py).

Notes added Oct 30 (replay test 1): the engine also writes <segment>_<iteration>_fullcast_lock_upload.csv (a copy of the lock file; not in expected/). iteration_date is column 12 of the lock file. pandas FutureWarnings are harmless. Tested on Python 3.10 with pandas on the Mac Linux VM. A replay is never staged or published.
