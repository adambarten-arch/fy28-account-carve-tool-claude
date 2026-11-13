#!/usr/bin/env python3
"""Intake settings check (Nov 12). One translator from the SAVED PLAN (plan_form.json, copied from the dashboard) to build settings, plus the checks.
  python3 plan_to_build.py pre  <plan_form.json> [--defaults-from-meta runs/<seg>/<run>/run_meta.json]   -> prints the --set list and what the engine must record; exit 1 on any problem
  python3 plan_to_build.py rows <run_folder> <segment/run>                                              -> prints the rows for the dashboard Inputs tab (dataset run_inputs) from settings_check.json
  python3 plan_to_build.py post <run_folder> <expected.json>                                           -> compares run_meta.json with the saved plan, writes settings_check.json; exit 1 on a mismatch
Nothing is guessed: a plan field this file does not know stops the run (exit 1) and is named."""
import sys, os, json, csv, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
TOP = {"book_index_csv", "dbx_file", "defaults_from", "form_version", "iteration", "overrides", "run_mode", "saved_at", "segment", "status", "tracks", "units", "vibe_settings"}
onoff = lambda v: {"on": True, "off": False, "true": True, "false": False}[str(v).strip().lower()]
def pct(v): v = str(v).strip(); return None if v == "" else float(v) / 100
# vibe_settings field -> (where the engine records it, key, converter)
VIBE = {"account_tests": ("params", "account_tests", onoff), "customer_rule": ("params", "customer_rule", str),
        "cross_region": ("engine_params", "cross_region", onoff), "trade_vertical": ("engine_params", "trade_vertical", onoff),
        "fam_band_pct": ("engine_params", "fam_band", pct), "geo_align_goal_pct": ("engine_params", "geo_align_goal", pct), "vert_align_goal_pct": ("engine_params", "vert_align_goal", pct),
        "w_bear": ("engine_params", "w_bear", float), "w_fam": ("engine_params", "w_fam", float),
        "ranking": ("engine_params", "ranking", str), "release_over_band": ("engine_params", "release_over_band", onoff),
        "align_basis": ("engine_params", "align_basis", str),
        "geo_align_goal_fam_pct": ("engine_params", "geo_align_goal_fam", pct), "vert_align_goal_fam_pct": ("engine_params", "vert_align_goal_fam", pct)}   # Nov 12: "accounts" (total accounts) or "families" (aggregated family)
PROCESS_ONLY = {"note", "ranking_matrix_test"}   # not engine settings
SETKEY = {"fam_band_pct": "fam_band", "geo_align_goal_pct": "geo_align_goal", "vert_align_goal_pct": "vert_align_goal", "geo_align_goal_fam_pct": "geo_align_goal_fam", "vert_align_goal_fam_pct": "vert_align_goal_fam"}
def letter_to_name(path, letter):
    rows = list(csv.reader(open(path, encoding="utf-8-sig", newline=""))); hdr = [" ".join(c.split()) for c in rows[1]]
    n = 0
    for ch in letter.upper(): n = n * 26 + ord(ch) - 64
    return hdr[n - 1] if 0 < n <= len(hdr) else None
def pre(plan_path, defaults_meta=None):
    plan = json.load(open(plan_path)); plan = plan.get("data", plan); prob, sets, exp = [], [], {"engine_params": {}, "params": {}}
    for k in plan:
        if k not in TOP: prob.append(f"plan field '{k}' is not known to plan_to_build.py (not applied; add it or remove it)")
    vib = plan.get("vibe_settings", {})
    for k, v in vib.items():
        if k in PROCESS_ONLY: continue
        if k not in VIBE: prob.append(f"vibe_settings field '{k}' is not known to plan_to_build.py (not applied)"); continue
        where, key, conv = VIBE[k]
        try: val = conv(v)
        except Exception as e: prob.append(f"vibe_settings.{k} = {v!r} cannot be read ({e})"); continue
        exp[where][key] = val
        sets.append(f"{key}={'none' if val is None else (str(val).lower() if isinstance(val, bool) else val)}")
    seg_path = os.path.join(HERE, "segments", plan["segment"] + ".json")
    if not os.path.exists(seg_path): prob.append(f"settings file {seg_path} not found"); return dict(problems=prob, set_args=sets, expected=exp)
    seg = json.load(open(seg_path)); P = seg["params"]
    ov = plan.get("overrides", {}); dbx = os.path.join(HERE, "..", "..", "DBX csv", plan.get("dbx_file", "")); bi = os.path.join(HERE, "..", "..", "DBX csv", plan.get("book_index_csv", ""))
    for k, v in ov.items():
        if k == "hard_lock_col_letter":
            if not os.path.exists(dbx): continue
            nm = letter_to_name(dbx, v); cols = (seg.get("hard_lock_rules") or {}).get("columns", [])
            if nm is None or nm not in cols: prob.append(f"hard-lock column {v} in the DBX is '{nm}', but the settings file lists {cols}")
        elif k in ("fullcast_node", "fullcast_plan", "hard_lock_columns"): continue   # Nov 12: Fullcast-side labels recorded on the intake (the hard-lock column is checked above by its letter); they change no build setting
        elif k in P: sets.append(f"{k}={v}"); exp["params"][k] = type(P[k])(v) if not isinstance(P[k], bool) else onoff(v)
        elif k.endswith("_pct") and k[:-4] in P and isinstance(P[k[:-4]], float):   # Nov 13: the intake saves these as percent 0 to 100 (retained_target_pct, disruption_cap_pct, bear_band_pct); the engine takes a fraction
            fv = pct(v)
            if fv is None: prob.append(f"override '{k}' is blank")
            else: sets.append(f"{k[:-4]}={fv}"); exp["params"][k[:-4]] = fv
        else: prob.append(f"override '{k}' is neither a known parameter nor handled (not applied)")
    if defaults_meta and os.path.exists(defaults_meta):   # the intake's defaults came from defaults_from: the settings file must still match them, except for overrides
        dm = json.load(open(defaults_meta))["params"]
        for k, v in dm.items():
            if k.startswith("_") or k in ("ranking", "segment_name") or k in ov or (k + "_pct") in ov: continue
            if k in P and P[k] != v: prob.append(f"settings file {plan['segment']}.json has {k}={P[k]!r} but the defaults run ({plan.get('defaults_from')}) used {v!r}")
    for lbl, f in (("DBX", dbx), ("Book Index", bi)):
        if not os.path.exists(f): prob.append(f"{lbl} file not found: {os.path.basename(f)}")
    if os.path.exists(bi):
        r = subprocess.run([sys.executable, os.path.join(HERE, "check_book_index.py"), bi, seg_path], capture_output=True, text=True)
        if r.returncode != 0: prob.append("Book Index check vs the settings file: " + (r.stdout + r.stderr).strip().splitlines()[-1][:300])
    return dict(problems=prob, set_args=sets, expected=exp, segment=plan["segment"], iteration=plan.get("iteration"))
def same(a, b): return (abs(a - b) < 1e-9) if isinstance(a, float) and isinstance(b, float) else a == b
def post(run_dir, exp_path):
    m = json.load(open(os.path.join(run_dir, "run_meta.json"))); exp = json.load(open(exp_path)); exp = exp.get("expected", exp); rows = []
    for where in ("params", "engine_params"):
        for k, v in exp.get(where, {}).items():
            used = (m.get(where) or {}).get(k, "(not recorded)"); rows.append(dict(setting=k, saved_in_plan=v, used_by_run=used, ok=(not isinstance(used, str) or used != "(not recorded)") and same(v, used)))
    _fam = (exp.get("engine_params", {}).get("align_basis") == "families")   # Nov 12: goals of the unselected basis are ignored by the engine, so a blank saved value there is not a mismatch
    for r in rows:
        if not r["ok"] and r["setting"] in (("geo_align_goal", "vert_align_goal") if _fam else ("geo_align_goal_fam", "vert_align_goal_fam")): r["ok"] = True; r["note"] = "not used: the other alignment basis is selected"
    ok = all(r["ok"] for r in rows); json.dump(dict(result="match" if ok else "MISMATCH", rows=rows), open(os.path.join(run_dir, "settings_check.json"), "w"), indent=1)
    for r in rows:
        if not r["ok"]: print("MISMATCH:", r)
    print("settings check:", "all", len(rows), "saved settings were used by the run" if ok else "MISMATCH"); return 0 if ok else 1
LABEL = {"geo_align_goal_fam": "Geography goal (aggregated family)", "vert_align_goal_fam": "Vertical goal (aggregated family)", "align_basis": "Alignment basis", "account_tests": "Account tests", "customer_rule": "Customer rule", "cross_region": "Cross-region trades", "trade_vertical": "Vertical trading", "fam_band": "Customer-family band", "geo_align_goal": "Geo alignment goal",
         "vert_align_goal": "Vertical alignment goal", "w_bear": "BEAR balance weight", "w_fam": "Customer-family weight", "ranking": "Soft-lock ranking", "release_over_band": "Over-band release"}
def fmt(v, name=""):
    if v is None: return "blank (engine default)"
    if isinstance(v, bool): return "on" if v else "off"
    if name in ("fam_band", "geo_align_goal", "vert_align_goal", "geo_align_goal_fam", "vert_align_goal_fam") and isinstance(v, float): return f"{v * 100:g}%"
    return str(v)
def rows(run_dir, run_key):
    c = json.load(open(os.path.join(run_dir, "settings_check.json"))); out = [dict(run_key=run_key, rk_id=run_key + "|chk_summary", name="chk_summary", label="Settings check (saved plan vs run)",
        value=("All " + str(len(c["rows"])) + " saved settings were used by this run" if c["result"] == "match" else "MISMATCH: see the rows below"), source="settings_check.json")]
    for r in c["rows"]:
        n = "chk_" + r["setting"]; out.append(dict(run_key=run_key, rk_id=run_key + "|" + n, name=n, label="Check: " + LABEL.get(r["setting"], r["setting"]),
            value=f"saved {fmt(r['saved_in_plan'], r['setting'])}, used {fmt(r['used_by_run'], r['setting'])}" + ("" if r["ok"] else " (MISMATCH)"), source="settings_check.json"))
    return out
if __name__ == "__main__":
    if sys.argv[1] == "pre":
        dm = sys.argv[sys.argv.index("--defaults-from-meta") + 1] if "--defaults-from-meta" in sys.argv else None
        out = pre(sys.argv[2], dm); print(json.dumps(out, indent=1)); sys.exit(1 if out["problems"] else 0)
    if sys.argv[1] == "run":   # Nov 12: plan -> build -> settings check -> check rows, in one command; exits non-zero (and prints MISMATCH) if the run did not use the saved plan. usage: run <plan_form.json> <dbx csv path> [--defaults-from-meta <run_meta.json>]
        import subprocess
        dm = sys.argv[sys.argv.index("--defaults-from-meta") + 1] if "--defaults-from-meta" in sys.argv else None
        pf = sys.argv[2]; dbx_path = sys.argv[3]; out = pre(pf, dm)
        if out["problems"]: print("PLAN PROBLEMS:", *out["problems"], sep="\n  "); sys.exit(1)
        seg, it = out["segment"], out["iteration"]; run_dir = os.path.join(HERE, "runs", seg, it)
        if os.path.exists(os.path.join(run_dir, "run_meta.json")): print("run folder already built:", run_dir, "- pick a new iteration or move it aside"); sys.exit(1)
        exp_path = os.path.join(HERE, "runs", seg, it + "_expected.json"); json.dump(out["expected"], open(exp_path, "w"), indent=1)
        cmd = [sys.executable, os.path.join(HERE, "build_carve.py"), dbx_path, run_dir, "--segment", os.path.join(HERE, "segments", seg + ".json"), "--method", "engine", "--iteration", it, "--set"] + out["set_args"]
        print("BUILD:", " ".join(cmd[2:])); log = open(os.path.join(HERE, "runs", seg, it + ".log"), "w")
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if rc: print("build failed (rc %d); see runs/%s/%s.log" % (rc, seg, it)); sys.exit(rc)
        rc = post(run_dir, exp_path)
        if rc: print("STOP: the run did not use the saved plan. Do not register or publish it."); sys.exit(rc)
        json.dump(rows(run_dir, seg + "/" + it), open(os.path.join(HERE, "runs", seg, it + "_rows.json"), "w"), indent=1); print("OK: run built, all saved settings used; check rows written to runs/%s/%s_rows.json" % (seg, it))
        if str((json.load(open(pf)).get("vibe_settings") or {}).get("ranking_matrix_test", "")).lower() == "on":   # Nov 12: the plan has the Ranking Matrix test on -> start it now (detached; ~3 min) on the SAME saved plan; it merges into test_runs/ranking_matrix_rows.json when done
            mlog = os.path.join(HERE, "runs", seg, it + "_matrix.log")
            subprocess.Popen([sys.executable, os.path.join(HERE, "ranking_matrix_test.py"), seg, dbx_path, "--plan", os.path.abspath(pf), "--jobs", "4"], stdout=open(mlog, "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            print("MATRIX STARTED (plan has the Ranking Matrix test on): log %s. When it prints 'merged into test_runs/ranking_matrix_rows.json', publish that file to the dashboard dataset ranking_matrix." % mlog)
        sys.exit(0)
    if sys.argv[1] == "rows": print(json.dumps(rows(sys.argv[2], sys.argv[3]), indent=1)); sys.exit(0)
    sys.exit(post(sys.argv[2], sys.argv[3]))
