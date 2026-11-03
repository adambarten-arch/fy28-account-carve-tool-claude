#!/usr/bin/env python3
"""Builds segments/mm_us.json from the Book Index tab (CSV) and the DBX CSV (to find new books: no accounts in DBX).
usage: python3 make_mm_us_settings.py <book_index.csv> <dbx.csv> [--out segments/mm_us.json] [--expect-books N]
Stops (exit 1) and prints every problem if the Book Index structure differs from book_index_cells.py's expectations. Never overwrites: pick a new --out or delete the old file."""
import sys, json, os, argparse
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_index_cells as bic
ap = argparse.ArgumentParser(); ap.add_argument("book_index"); ap.add_argument("dbx")
ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "segments", "mm_us.json"))
ap.add_argument("--expect-books", type=int, default=None)
a = ap.parse_args()
TOKEN = "MM_PVT_NA_US"
books, prob = bic.parse(a.book_index, TOKEN, "Mid-Market", "US")
if a.expect_books is not None and len(books) != a.expect_books: prob.append(f"{len(books)} books found, expected {a.expect_books}")
if prob:
    print("STOP: the Book Index differs from the expected structure:"); [print("  -", p) for p in prob]; sys.exit(1)
df = pd.read_csv(a.dbx, header=1, dtype=str, keep_default_na=False); df.columns = [c.replace("\n", " ").strip() for c in df.columns]
in_dbx = set(df["Book: Name"])
new_books = sorted(b for b in books if b not in in_dbx)
if os.path.exists(a.out): print("STOP:", a.out, "exists; not overwriting"); sys.exit(1)
sel = json.load(open(os.path.join(os.path.dirname(a.out), "sel_us.json")))
P = dict(sel["params"]); P.update(segment_name="MM US", book_filter=TOKEN, fy28_segment="Mid-Market", country="United States", retained_target=0.5, disruption_cap=0.5, bear_band=0.05)
seg = {
 "segment_label": "Mid-Market United States",
 "_notes": ("SEGMENT SPECIFIC: MM US. Created Nov 3 from the Book Index_2Nov tab and DBX_2Nov. Balances BEAR and customers per CELL (vertical x region), 15 cells. "
            "A book's cell = Change: Vertical / Change: Region when filled (any book type), else its current archetype and region. "
            "A hierarchy's vertical = DBX column M 'AI Model Industry Archetype' on the ULTIMATE PARENT, exactly Transportation, Construction or Field Services; any other value = left-out hierarchy "
            "(no vertical, no cell, never soft-locked, still honors a hard lock, flagged; parking lot, needs review). Hard locks = only 'FY28 Lock: GT' and 'FY28 Lock: FP' in 'Hard Lock: MM_US_PVT'. "
            "Soft-lock tie-break: customer share, then geo and vertical aligned, then geo aligned, then vertical aligned. Disruption 50%, retained target 50%, BEAR band 5%. "
            "Book nodes in Fullcast are not set yet (fill under fullcast before the first push). new_books = books with no accounts in the DBX file used to build this file."),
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
                     "columns": ["Hard Lock: MM_US_PVT"], "values": ["FY28 Lock: GT", "FY28 Lock: FP"]},
 "fullcast": {"plan": None, "book_nodes": None, "_note": "not set yet"},
 "other_lock_columns": ["Hard Lock: COR_US_PVT", "Hard Lock: MM_CA_PVT", "Hard Lock: MM_MX_PVT", "Hard Lock: SEL_US", "Hard Lock: ENT_MX"],
 "book_index_source": {"file": os.path.basename(a.book_index), "books": len(books), "changed_books": sorted(b for b, v in books.items() if v["changed"])},
}
json.dump(seg, open(a.out, "w"), indent=1)
print(f"wrote {a.out}: {len(books)} books, {len(new_books)} new, changed: {seg['book_index_source']['changed_books']}")
