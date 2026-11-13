"""Copy the page's run_state records into the run folders (the page record is the source of truth for stage and sign-off).
  python3 sync_run_state.py <run_state_dir_or_json> [--runs-root runs] [--apply]
Input: a folder of run_state/<segment>__<iteration>.json files (as saved from the page database) or one JSON file with a list of them.
Without --apply it only prints what would change. With --apply it writes <runs-root>/<segment>/<iteration>/stage.json (stage, stage_name, stage_note,
pending, audit_done, cancelled, history entry, page_record = ticks and page history) and vibe_stage.json (stage, note), then prints the doc ids to mark synced.
Records with synced_to_folder true are skipped."""
import argparse, json, os, glob, datetime
NAMES = ["Intake", "Setup", "Run", "Review", "Push", "Audit", "Complete"]

def load(p):
    if os.path.isdir(p):
        out = []
        for f in sorted(glob.glob(os.path.join(p, "**", "*.json"), recursive=True)):
            d = json.load(open(f)); out.extend(d if isinstance(d, list) else [d])
        return out
    d = json.load(open(p)); return d if isinstance(d, list) else [d]

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("--runs-root", default="runs"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(); today = datetime.date.today().isoformat(); done = []
    for d in load(a.src):
        if d.get("data"): d = d["data"]
        if d.get("synced_to_folder"): continue
        rd = os.path.join(a.runs_root, d["segment"], d["iteration"])
        if not os.path.isdir(rd): print("SKIP no folder", rd); continue
        fc = d.get("fc") or {}; vb = d.get("vb")
        sp = os.path.join(rd, "stage.json"); cur = json.load(open(sp)) if os.path.exists(sp) else {"history": []}
        st = int(fc.get("stage", cur.get("stage", 1)))
        new = dict(stage=st, stage_name=NAMES[st - 1], stage_note=fc.get("note", ""), pending=bool(fc.get("pending")), updated=today)
        if fc.get("audit_done"): new["audit_done"] = True; cur.setdefault("audit_done_date", today)
        if fc.get("cancelled"): new["cancelled"] = True
        else: cur.pop("cancelled", None)
        changed = any(cur.get(k) != v for k, v in new.items() if k != "updated")
        print(("CHANGE " if changed else "same   ") + d["run_key"], "stage", st, "pending" if new["pending"] else "", "| vibe", (vb or {}).get("stage"))
        if a.apply:
            cur.update(new)
            if changed: cur.setdefault("history", []).append({"stage": st, "date": today, "note": new["stage_note"], "pending": new["pending"], "source": "page"})
            cur["page_record"] = {"checks": d.get("checks", {}), "history": d.get("history", []), "updated_at": d.get("updated_at"), "updated_by": d.get("updated_by")}
            json.dump(cur, open(sp, "w"), indent=1)
            if vb:
                vd = rd.rstrip("/") + "_vibe"
                if not os.path.isdir(vd): vd = rd
                json.dump({"stage": int(vb["stage"]), "note": vb.get("note", "")}, open(os.path.join(vd, "vibe_stage.json"), "w"))
            done.append(d["run_key"].replace("/", "__"))
    if a.apply: print("Mark synced:", done)
main()
