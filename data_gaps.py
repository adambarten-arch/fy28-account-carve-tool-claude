"""DBX data-gap checks. Called by build_carve.py on every run; writes data_gaps.csv in the run folder.
Scope 'file' = whole DBX tab; scope 'segment' = rows in this segment's books. Same checks run for every segment."""
import pandas as pd, numpy as np

def run(df, m, P, book_index, hard_cols, out_path):
    R = []
    # Nov 5: rows with no Account ID are formula rows filled down past the last account (DBX_5Nov: 2,329 of them). They are not accounts, so every check skips them; they are not counted anywhere on this tab, not even as an info line.
    _blank = df["Account: ID"].str.strip() == ""
    _nblank = int(_blank.sum())
    df = df[~_blank]; m = m[m["Account: ID"].str.strip() != ""]
    GAP_ROWS, GAP_CAP = [], 5000   # Nov 5: one row per flagged account (account id, ult parent id), up to 5,000 per check and scope, for the page drill-down and CSV
    _par = dict(zip(df["Account: ID"], df["Account: Ult Parent ID"]))
    def add(check, scope, n, total, severity, example_ids, note):
        if isinstance(example_ids, pd.Series) and n:
            for _a in list(example_ids)[:GAP_CAP]:
                GAP_ROWS.append(dict(scope=scope, check=check, account_id=_a, ult_parent_id=_par.get(_a, "")))
        R.append(dict(check=check, scope=scope, rows=int(n), of_rows=int(total), severity=severity if n else "ok",
                      examples="; ".join(map(str, list(example_ids)[:5])), note=note))
    acv = pd.to_numeric(df["active_acv_usd"], errors="coerce")
    for scope, d, a in (("file", df, acv), ("segment", m, pd.to_numeric(m["active_acv_usd"], errors="coerce"))):
        N = len(d); idc = "Account: ID"
        add("Blank child/parent role", scope, (d["child/parent"] == "").sum(), N, "flag", d.loc[d["child/parent"] == "", idc], "Role blank; row still sums under its Ult Parent ID, but is not a Parent or Child for logic that uses the role.")
        ids = set(df[idc]); miss = ~d["Account: Ult Parent ID"].isin(ids)
        add("Ult Parent ID has no account row", scope, miss.sum(), N, "flag", d.loc[miss, idc], "Ultimate parent account is not in the export; hierarchy has no Parent row and is dropped from hierarchy logic.")
        add("Blank or non-numeric ACV", scope, a.isna().sum() + (d["active_acv_usd"].str.strip() == "").sum() * 0, N, "flag", d.loc[a.isna(), idc], "Counted as 0 in the customer rollup.")
        add("Negative ACV", scope, (a < 0).sum(), N, "flag", d.loc[a < 0, idc], "Credits net against the hierarchy total; can change customer status.")
        add("Duplicate account id", scope, d[idc].duplicated().sum(), N, "error", d.loc[d[idc].duplicated(), idc], "Same account twice; double-counts ACV and BEAR.")
        add("Blank Ult Parent ID", scope, (d["Account: Ult Parent ID"] == "").sum(), N, "error", d.loc[d["Account: Ult Parent ID"] == "", idc], "Cannot roll up.")
        bear = pd.to_numeric(d["ASA New BEAR (Account Ext)"], errors="coerce")
        add("Blank BEAR (account)", scope, bear.isna().sum(), N, "flag", d.loc[bear.isna(), idc], "Treated as 0 in balance.")
        hb = pd.to_numeric(d["ASA New BEAR: Hierarchy AGG (Account Ext)"], errors="coerce")
        add("Blank BEAR (hierarchy aggregate)", scope, hb.isna().sum(), N, "flag", d.loc[hb.isna(), idc], "Treated as 0 in balance.")
        add("Blank billing country", scope, (d["billing_country"].str.strip() == "").sum(), N, "flag", d.loc[d["billing_country"].str.strip() == "", idc], "Fails the country test where one applies.")
        add("Book is 'null' or blank", scope, d["Book: Name"].str.strip().isin(["", "null"]).sum(), N, "info", d.loc[d["Book: Name"].str.strip().isin(["", "null"]), idc], "Account has no book (normal for unassigned accounts).")
    # segment-only checks
    n = len(m)
    unm = ~m["Book: Name"].isin(book_index.keys())
    add("Book not in Book Index", "segment", unm.sum(), n, "error", m.loc[unm, "Book: Name"].unique(), "Book matches the filter but has no region in the Book Index; hierarchy shows as Unmapped.")
    for c in hard_cols:
        add(f"Hard-lock column missing values ({c})", "segment", (m[c].str.strip() == "").sum(), n, "info", [], "Blank = no hard lock. Confirm the column was refreshed in this export.")
    ps = m.groupby("Account: Ult Parent ID")["Book: Name"].nunique()
    add("Hierarchy split across books", "segment", (ps > 1).sum(), ps.shape[0], "flag", ps[ps > 1].index, "Children booked differently from the parent (mixed hierarchies list).")
    pd.DataFrame(R).to_csv(out_path, index=False)
    pd.DataFrame(GAP_ROWS, columns=["scope", "check", "account_id", "ult_parent_id"]).to_csv(out_path.replace("data_gaps.csv", "data_gap_rows.csv"), index=False)
    return R
