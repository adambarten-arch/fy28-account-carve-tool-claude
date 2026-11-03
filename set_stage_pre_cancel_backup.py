"""Process stage for one run, stored in <run_dir>/stage.json and read by make_page_data.py for the page.
Stages: 1 Intake, 2 Setup, 3 Run, 4 Review, 5 Push, 6 Audit, 7 Complete.
The engine writes stage 4 when a run is built. Everything after that is set with:
  python3 set_stage.py <run_dir> <stage 1-7> [--note "text"] [--confirm]
Stage 7 shows as Complete (pending) until it is set again with --confirm."""
import argparse, json, os, datetime
NAMES = ["Intake", "Setup", "Run", "Review", "Push", "Audit", "Complete"]

def write_stage(run_dir, stage, note="", confirm=False):
    p = os.path.join(run_dir, "stage.json")
    cur = json.load(open(p)) if os.path.exists(p) else {"history": []}
    today = datetime.date.today().isoformat()
    pending = (stage == 7 and not confirm)
    cur.update(stage=int(stage), stage_name=NAMES[int(stage) - 1], stage_note=note, pending=pending, updated=today)
    cur["history"].append({"stage": int(stage), "date": today, "note": note, "pending": pending})
    json.dump(cur, open(p, "w"), indent=1)
    return cur

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir"); ap.add_argument("stage", type=int, choices=range(1, 8))
    ap.add_argument("--note", default=""); ap.add_argument("--confirm", action="store_true", help="confirm stage 7 (otherwise it stays pending)")
    a = ap.parse_args(); r = write_stage(a.run_dir, a.stage, a.note, a.confirm)
    print(f"{a.run_dir}: stage {r['stage']} {r['stage_name']}{' (pending)' if r['pending'] else ''}")
