"""Compares a Book Index CSV with a segment settings file. Read-only unless --apply is given.
usage: python3 check_book_index.py <book_index.csv> <segments/x.json> [--record <run_folder>] [--apply]
Compares, for the books whose name contains the segment's book_filter: the set of books, each book's region, and the new books
(CSV Type 'FY28 New' against new_books in the settings file). Exit code 0 = match, 1 = differences, 2 = cannot read the file.
--record writes book_index_check.json (file name, sha256, result) into the run folder. --apply (only after the Owner confirms)
saves segments/<x>_pre_bookindex_<date>_backup.json, then copies the CSV's regions into the settings file; it never adds or drops books."""
import sys, csv, json, hashlib, os, datetime, shutil
args = [a for a in sys.argv[1:] if not a.startswith("--")]
rec = sys.argv[sys.argv.index("--record") + 1] if "--record" in sys.argv else None
if rec: args = [a for a in args if a != rec]
apply_ = "--apply" in sys.argv
csv_path, seg_path = args[0], args[1]
seg = json.load(open(seg_path)); tok = seg["params"]["book_filter"]; cur = seg["book_index"]; cur_new = set(seg.get("new_books", []))
if "book_cells" in seg:   # Nov 3: segments that balance per cell (MM US) are compared on vertical AND region, found by column name; any structure difference is reported and stops the check
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import book_index_cells as bic
    nb, prob = bic.parse(csv_path, tok, seg["params"]["fy28_segment"], seg.get("book_index_country"))
    cc = seg["book_cells"]
    only_csv, only_seg = (sorted(set(nb) - set(cc)), sorted(set(cc) - set(nb))) if not prob else ([], [])   # with a structure problem no book list is trustworthy
    cdiff = {} if prob else {b: ((cc[b]["vertical"], cc[b]["region"]), (nb[b]["vertical"], nb[b]["region"])) for b in cc if b in nb and (cc[b]["vertical"], cc[b]["region"]) != (nb[b]["vertical"], nb[b]["region"])}
    ok = not (prob or only_csv or only_seg or cdiff)
    print(f"Book Index cell check: {os.path.basename(csv_path)} vs {os.path.basename(seg_path)} ({len(nb)} books in the CSV, {len(cc)} in the settings file)")
    for pr in prob: print("  STRUCTURE:", pr)
    if only_csv: print("  In the CSV but not in the settings file:", only_csv)
    if only_seg: print("  In the settings file but not in the CSV:", only_seg)
    for b, (a_, c_) in cdiff.items(): print(f"  Cell differs: {b}: settings file {a_[0]} / {a_[1]}, CSV {c_[0]} / {c_[1]}")
    print("  RESULT:", "MATCH" if ok else "DIFFERENCES (rebuild the settings file with make_mm_us_settings.py into a new file; --apply is not used for cell segments)")
    if rec:
        json.dump({"book_index_file": os.path.basename(csv_path), "book_index_sha256": hashlib.sha256(open(csv_path, "rb").read()).hexdigest(), "settings_file": os.path.basename(seg_path),
                   "result": "match" if ok else "differences", "structure_problems": prob, "cell_differences": {b: [list(x) for x in v] for b, v in cdiff.items()}, "only_in_csv": only_csv, "only_in_settings": only_seg,
                   "checked": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, open(os.path.join(rec, "book_index_check.json"), "w"), indent=1)
        print("  recorded in", os.path.join(rec, "book_index_check.json"))
    sys.exit(0 if ok else (2 if prob else 1))
rows = list(csv.reader(open(csv_path, encoding="utf-8-sig", newline="")))
hi = next((i for i, r in enumerate(rows[:30]) if any("Account Book Name" in c for c in r) and any("Assigned Region" in c for c in r)), None)
if hi is None: print("STOP: cannot find the header row (Account Book Name, Assigned Region) in", csv_path); sys.exit(2)
h = rows[hi]; ib = next(i for i, c in enumerate(h) if "Account Book Name" in c); ir = next(i for i, c in enumerate(h) if "Assigned Region" in c)
it = next((i for i, c in enumerate(h) if c.strip() == "Type"), None)
new, new_new = {}, set()
for r in rows[hi + 1:]:
    if len(r) > max(ib, ir) and tok in r[ib]:
        new[r[ib].strip()] = r[ir].strip()
        if it is not None and len(r) > it and r[it].strip() == "FY28 New": new_new.add(r[ib].strip())
only_csv = sorted(set(new) - set(cur)); only_seg = sorted(set(cur) - set(new))
diff = {b: (cur[b], new[b]) for b in cur if b in new and cur[b] != new[b]}
newdiff = sorted(new_new ^ cur_new) if it is not None else []
ok = not (only_csv or only_seg or diff or newdiff)
print(f"Book Index check: {os.path.basename(csv_path)} vs {os.path.basename(seg_path)} ({len(new)} books in the CSV, {len(cur)} in the settings file)")
if only_csv: print("  In the CSV but not in the settings file:", only_csv)
if only_seg: print("  In the settings file but not in the CSV:", only_seg)
for b, (a, c) in diff.items(): print(f"  Region differs: {b}: settings file {a}, CSV {c}")
if newdiff: print("  New-book flag differs (CSV Type 'FY28 New' vs new_books):", newdiff)
print("  RESULT:", "MATCH" if ok else "DIFFERENCES")
if rec:
    out = {"book_index_file": os.path.basename(csv_path), "book_index_sha256": hashlib.sha256(open(csv_path, "rb").read()).hexdigest(),
           "settings_file": os.path.basename(seg_path), "result": "match" if ok else "differences", "region_differences": {b: list(v) for b, v in diff.items()},
           "only_in_csv": only_csv, "only_in_settings": only_seg, "new_book_differences": newdiff, "checked": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    json.dump(out, open(os.path.join(rec, "book_index_check.json"), "w"), indent=1); print("  recorded in", os.path.join(rec, "book_index_check.json"))
if apply_ and diff:
    bk = seg_path.replace(".json", f"_pre_bookindex_{datetime.date.today().isoformat()}_backup.json"); shutil.copy(seg_path, bk)
    for b, (a, c) in diff.items(): seg["book_index"][b] = c
    json.dump(seg, open(seg_path, "w"), indent=1); print("  APPLIED regions; backup:", bk)
sys.exit(0 if ok else 1)
