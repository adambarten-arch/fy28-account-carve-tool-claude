#!/usr/bin/env python3
"""Builds segments/cor_us.json (Core US; adapted from make_mm_us_settings.py, written Nov 5; MM US script untouched) from the Book Index tab (CSV) and the DBX CSV (to find new books: no accounts in DBX).
usage: python3 make_mm_us_settings.py <book_index.csv> <dbx.csv> [--out segments/mm_us.json] [--expect-books N]
Stops (exit 1) and prints every problem if the Book Index structure differs from book_index_cells.py's expectations. Never overwrites: pick a new --out or delete the old file."""
import sys, json, os, argparse
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_index_cells as bic
ap = argparse.ArgumentParser(); ap.add_argument("book_index"); ap.add_argument("dbx")
ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "segments", "cor_us.json"))
ap.add_argument("--expect-books", type=int, default=None)
ap.add_argument("--prev", default=None, help="previous mm_us settings to carry the fullcast block from")
ap.add_argument("--active", default=None, help="fullcast option key to mark active (e.g. geovert)")
a = ap.parse_args()
TOKEN = "COR_PVT_NA_US"
books, prob = bic.parse(a.book_index, TOKEN, "COR", "US")
if a.expect_books is not None and len(books) != a.expect_books: prob.append(f"{len(books)} books found, expected {a.expect_books}")
if prob:
    print("STOP: the Book Index differs from the expected structure:"); [print("  -", p) for p in prob]; sys.exit(1)
df = pd.read_csv(a.dbx, header=1, dtype=str, keep_default_na=False); df.columns = [c.replace("\n", " ").strip() for c in df.columns]
in_dbx = set(df["Book: Name"])
new_books = sorted(b for b in books if b not in in_dbx)
if os.path.exists(a.out): print("STOP:", a.out, "exists; not overwriting"); sys.exit(1)
sel = json.load(open(os.path.join(os.path.dirname(a.out), "sel_us.json")))
P = dict(sel["params"]); P.update(segment_name="COR US", book_filter=TOKEN, fy28_segment="Core", country="United States", retained_target=0.5, disruption_cap=0.5, bear_band=0.05)
FC = {"plan": None, "book_nodes": None, "_note": "not set yet"}
if a.prev:
    FC = json.load(open(a.prev))["fullcast"]
    if a.active:
        assert a.active in FC["options"], f"{a.active} not in {list(FC['options'])}"
        FC["active"] = a.active
        FC["_note"] += f" Active option set to '{a.active}' for this iteration (Owner, Nov 3)."
V2 = any("note" in v or v["type"].startswith("FY28 ") for v in books.values()) and not any(v["changed"] for v in books.values())
seg = {
 "segment_label": "Core United States",
 "_notes": (f"SEGMENT SPECIFIC: COR US. Created Nov 3 from {os.path.basename(a.book_index)} and {os.path.basename(a.dbx)}. Balances BEAR and customers per CELL (vertical x region), 15 cells. "
            + ("A book's cell = 'FY28 Account Book Industry Archetype' x 'FY28 Assigned Region' (second Book Index format, Nov 3: no Change columns, the FY28 columns are the source of truth; Owner confirmed for 2003 that the new mapping wins). " if V2 else
               "A book's cell = Change: Vertical / Change: Region when filled (any book type), else its current archetype and region. ") +
            "A hierarchy's vertical = DBX column M 'AI Model Industry Archetype' on the ULTIMATE PARENT, exactly Transportation, Construction or Field Services; any other value = left-out hierarchy "
            "(no vertical, no cell, never soft-locked, still honors a hard lock, flagged; parking lot, needs review). Hard locks = only 'FY28 Lock: GT' and 'FY28 Lock: FP' in 'Hard Lock: MM_US_PVT'. "
            "Soft-lock tie-break: customer share, then geo and vertical aligned, then geo aligned, then vertical aligned. Disruption 50%, retained target 50%, BEAR band 5%. "
            "OPEN CRITICAL DECISION (Owner, Nov 3, pending): how verticals are counted, at the parent level or the ultimate-parent level only, and whether a family counts once (one vertical per hierarchy, current approach) or as the sum of parent plus children; this decides what happens to hierarchies whose ultimate parent is not Transportation, Construction or Field Services. Current approach stays until decided. "
            "Fullcast book nodes: see the fullcast block. new_books = books with no accounts in the DBX file used to build this file."),
 "params": P,
 "balancing_metrics": ["Aggregated BEAR per cell", "Aggregate customer count per cell"],
 "verticals": {"source_column": "AI Model Industry Archetype", "values": bic.VERTICALS,
               "stop_on_raw_values": ["Passenger Transit", "Rental and leasing services"],
               "_note": "Upstream formula already maps Passenger Transit to Transportation and Rental and leasing services to Construction; a raw value here means the export skipped it and the run stops.",
               "tiebreak": ["customer_share", "geo_and_vertical_aligned", "geo_aligned", "vertical_aligned", "window_centre"]},
 "book_index": {b: v["region"] for b, v in sorted(books.items())},
 "book_cells": {b: {"vertical": v["vertical"], "region": v["region"], "changed": v["changed"], "current_vertical": v["current_vertical"], "current_region": v["current_region"], "type": v["type"]} for b, v in sorted(books.items())},
 "new_books": new_books,
 "hard_lock_rules": {"_note": "Lock rules 2026-10-30 plus values filter (Nov 3): only these values in the column are hard locks; other non-blank values are reported as ignored lock values in run_meta.json.",
                     "columns": ["Hard Lock: COR_US_PVT"]},
 "fullcast": FC,
 "other_lock_columns": ["Hard Lock: MM_US_PVT", "Hard Lock: MM_CA_PVT", "Hard Lock: MM_MX_PVT", "Hard Lock: SEL_US", "Hard Lock: ENT_MX"],
 "book_index_source": {"file": os.path.basename(a.book_index), "books": len(books), "changed_books": sorted(b for b, v in books.items() if v["changed"]), "book_tag_changed": sorted(b for b, v in books.items() if v.get("note") == "Book Tag Changed")},
 "open_decisions": [{"id": "vertical-counting", "severity": "critical", "status": "pending", "raised": "2026-11-03", "text": "Do verticals count at the parent level or the ultimate-parent level only, and does a family count once (one vertical per hierarchy, current approach) or as the sum of parent plus children? Decides the treatment of hierarchies whose ultimate parent is not Transportation, Construction or Field Services (about 400 in the Nov 3 DBX)."}],
}
json.dump(seg, open(a.out, "w"), indent=1)
print(f"wrote {a.out}: {len(books)} books, {len(new_books)} new, changed: {seg['book_index_source']['changed_books']}")
