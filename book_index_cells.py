"""Reads the Book Index tab (CSV) for a segment that balances by cell (vertical x region), and checks its structure.
Shared by make_mm_us_settings.py (builds the settings file) and check_book_index.py (compares a new Book Index with a settings file).
Columns are found by HEADER NAME, never by position. Anything unexpected is returned as a problem and the caller stops; nothing is guessed.
Rule decided Nov 3 (MM US): for this iteration the three change columns are the source of truth for a book's cell, for ANY book type:
  Change: Vertical + Change: Region (both filled) override the book's current vertical and region; 'Post Change: Vert&Geo' must say the same.
  If the change columns are blank the book keeps its current vertical (Account Book Industry Archetype) and region (FY28 Assigned Region (proposed))."""
import csv, re

VERTICALS = ["Transportation", "Construction", "Field Services"]
REGIONS = ["West", "TOLA", "Midwest", "Northeast", "Southeast"]
REQUIRED = {  # logical name -> header text (compared after collapsing spaces)
    "region": "FY28 Assigned Region (proposed)", "segment": "Book Segment", "country": "Book Country", "book": "Account Book Name",
    "type": "Type", "vertical": "Account Book Industry Archetype", "chg_vert": "Change: Vertical", "chg_region": "Change: Region",
    "post": "Post Change: Vert&Geo",
}
def _n(s): return re.sub(r"\s+", " ", (s or "").replace("\n", " ")).strip()
# Nov 3 (second Book Index format, 'Execution Plan: FY28 Account Carve - Book Mapping: Detail'): no Change columns; the FY28 columns are final.
# Detected by the header 'FY28 Type'. Header names are compared case-insensitively ('Fy28 Vert&Geo').
REQUIRED_V2 = {"region": "FY28 Assigned Region", "segment": "Book Segment", "country": "Book Country", "book": "Account Book Name", "type": "FY28 Type",
               "vertical": "FY28 Account Book Industry Archetype", "post": "FY28 Vert&Geo"}
OPTIONAL_V2 = ("FY28 AE: Full Name", "Notes", "FY28 Manager", "FY28 Director")
SEGMENT_ALIAS = {"MM": "Mid-Market", "COR": "Core"}   # Nov 12: the Book Index writes Core as COR
# Nov 12: the 12Nov Book Index added four AE-user columns. They are named here and ignored (not used by the carve). Any other unlisted column still stops the check.
IGNORED_COLUMNS = ("User Is Active", "User SF ID", "User Employee ID", "User Role (Current)")

def parse(csv_path, book_token, expect_segment=None, expect_country=None):
    """returns (books, problems). books = {book: dict(current_vertical, current_region, vertical, region, changed, type)} for books containing book_token."""
    rows = list(csv.reader(open(csv_path, encoding="utf-8-sig", newline="")))
    prob = []
    hi = next((i for i, r in enumerate(rows[:40]) if any(_n(c) == "Account Book Name" for c in r)), None)
    if hi is None: return {}, [f"cannot find the header row (a cell named 'Account Book Name') in the first 40 rows of {csv_path}"]
    hdr = [_n(c) for c in rows[hi]]
    v2 = any(c.lower() == "fy28 type" for c in hdr)
    req = REQUIRED_V2 if v2 else REQUIRED
    low = lambda s: _n(s).lower()
    col, seen = {}, {}
    for k, want in req.items():
        idx = [i for i, c in enumerate(hdr) if low(c) == low(want)]
        if not idx: prob.append(f"expected column '{want}' is missing or renamed")
        elif len(idx) > 1: prob.append(f"expected column '{want}' appears {len(idx)} times")
        else: col[k] = idx[0]
    extra = [c for c in hdr if c and low(c) not in {low(v) for v in req.values()} and c not in ("Date", "AE: Full Name", "Notes") and c not in IGNORED_COLUMNS and not (v2 and c in OPTIONAL_V2)]
    if extra: prob.append(f"column(s) not in the expected structure: {extra}")
    if prob: return {}, prob
    books = {}
    g = lambda r, k: (r[col[k]].strip() if k in col and len(r) > col[k] else "")
    nc = next((i for i, c in enumerate(hdr) if c == "Notes"), None)
    for r in rows[hi + 1:]:
        b = g(r, "book")
        if book_token not in b: continue
        if b in books: prob.append(f"{b}: book appears more than once"); continue
        cv, cr, chv, chr_, post, typ = g(r, "vertical"), g(r, "region"), g(r, "chg_vert"), g(r, "chg_region"), g(r, "post"), _n(g(r, "type"))
        if expect_segment and SEGMENT_ALIAS.get(g(r, "segment"), g(r, "segment")) != SEGMENT_ALIAS.get(expect_segment, expect_segment): prob.append(f"{b}: Book Segment is '{g(r, 'segment')}', expected '{expect_segment}'")
        if expect_country and g(r, "country") not in (expect_country, expect_country + " PVT"): prob.append(f"{b}: Book Country is '{g(r, 'country')}', expected '{expect_country}'")
        if cv not in VERTICALS: prob.append(f"{b}: Account Book Industry Archetype '{cv}' is not one of {VERTICALS}")
        if cr not in REGIONS: prob.append(f"{b}: FY28 Assigned Region '{cr}' is not one of {REGIONS}")
        if bool(chv) != bool(chr_): prob.append(f"{b}: only one of Change: Vertical ('{chv}') and Change: Region ('{chr_}') is filled")
        v, rg, changed = cv, cr, False
        if chv and chr_:
            if chv not in VERTICALS: prob.append(f"{b}: Change: Vertical '{chv}' is not one of {VERTICALS}")
            if chr_ not in REGIONS: prob.append(f"{b}: Change: Region '{chr_}' is not one of {REGIONS}")
            v, rg, changed = chv, chr_, True
        m = re.fullmatch(r"(.+)-([^-]+)", post) if post else None
        if not m: prob.append(f"{b}: 'Post Change: Vert&Geo' '{post}' is not in the form Vertical-Region")
        elif (m.group(1), m.group(2)) != (v, rg): prob.append(f"{b}: 'Post Change: Vert&Geo' says {post} but the vertical and region columns say {v}-{rg}")
        books[b] = dict(current_vertical=cv, current_region=cr, vertical=v, region=rg, changed=changed, type=typ)
        if v2 and nc is not None and len(r) > nc and r[nc].strip(): books[b]["note"] = r[nc].strip()
    if not books: prob.append(f"no books containing '{book_token}' found")
    return books, prob
