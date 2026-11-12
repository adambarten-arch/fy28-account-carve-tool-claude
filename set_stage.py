"""Process stage for one run, stored in <run_dir>/stage.json and read by make_page_data.py for the page.
Stages: 1 Intake, 2 Setup, 3 Run, 4 Review, 5 Push, 6 Audit, 7 Complete.
The engine writes stage 4 when a run is built. Everything after that is set with:
  python3 set_stage.py <run_dir> <stage 1-7> [--note "text"] [--confirm] [--cancel] [--audit-done]
--audit-done records that the Fullcast audit has finished (stage.json audit_done, date). The page then unlocks Compare for the Vibe lane
without waiting for sign-off (stage 7). It is kept on later set_stage calls; --audit-done with stage 6 is the normal use.
--cancel marks the run cancelled at the stage given (the last step it completed). The run folder is kept; the page shows
the steps up to that stage as done, the rest as cancelled, and only the Plan inputs. Any later set_stage call without --cancel clears it.
Stage 7 shows as Complete (pending) until it is set again with --confirm."""
import argparse, json, os, datetime
NAMES = ["Intake", "Setup", "Run", "Review", "Push", "Audit", "Complete"]

def write_stage(run_dir, stage, note="", confirm=False, cancel=False, audit_done=False):
    p = os.path.join(run_dir, "stage.json")
    cur = json.load(open(p)) if os.path.exists(p) else {"history": []}
    today = datetime.date.today().isoformat()
    pending = (stage == 7 and not confirm)
    cur.update(stage=int(stage), stage_name=NAMES[int(stage) - 1], stage_note=note, pending=pending, updated=today)
    if audit_done: cur["audit_done"] = True; cur["audit_done_date"] = today
    if cancel: cur["cancelled"] = True
    else: cur.pop("cancelled", None)
    cur["history"].append({"stage": int(stage), "date": today, "note": note, "pending": pending, **({"cancelled": True} if cancel else {})})
    json.dump(cur, open(p, "w"), indent=1)
    if stage == 6 and not cancel:
        # Nov 10: Fullcast vs Vibe is one step. When the Fullcast run moves to Audit, the Carve-Vibe lane moves to Compare with Fullcast (Vibe stage 4) if it is still earlier.
        vd = run_dir.rstrip("/") + "_vibe"
        if not os.path.isdir(vd) and os.path.exists(os.path.join(run_dir, "engine_placement.csv")): vd = run_dir
        if os.path.isdir(vd) and (os.path.exists(os.path.join(vd, "engine_placement.csv")) or os.path.exists(os.path.join(vd, "vibe_stage.json"))):
            vp = os.path.join(vd, "vibe_stage.json"); vs = json.load(open(vp)) if os.path.exists(vp) else {"stage": 3}
            if int(vs.get("stage", 3)) < 4:
                json.dump({"stage": 4, "note": "Compare with Fullcast: the Fullcast run is complete in Fullcast (Fullcast vs Vibe)"}, open(vp, "w"))
                cur["vibe_moved"] = vd
    return cur

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir"); ap.add_argument("stage", type=int, choices=range(1, 8))
    ap.add_argument("--note", default=""); ap.add_argument("--cancel", action="store_true", help="mark the run cancelled at this stage"); ap.add_argument("--confirm", action="store_true", help="confirm stage 7 (otherwise it stays pending)"); ap.add_argument("--audit-done", action="store_true", help="mark the Fullcast audit finished (unlocks Compare)")
    a = ap.parse_args(); r = write_stage(a.run_dir, a.stage, a.note, a.confirm, a.cancel, a.audit_done)
    print(f"{a.run_dir}: stage {r['stage']} {r['stage_name']}{' (pending)' if r['pending'] else ''}{' (cancelled)' if r.get('cancelled') else ''}{' (audit done)' if r.get('audit_done') else ''}{' (Vibe lane moved to Compare: ' + r['vibe_moved'] + ')' if r.get('vibe_moved') else ''}")
