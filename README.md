# FY28 account carve tool

Engine, settings and page-data scripts for the FY28 account book carve. Process, rules and run steps live in the SOP:
"Account Book Carve: SOP and Reference (FY28 edition)" (Google Doc). Parts A and B: the process. Part D (proposed): recovery and rebuild.

Not in this repo (kept out on purpose): DBX and Book Index CSV exports, run outputs (runs/), page data folders, workbooks.
Re-fetch inputs from the "FY28 Fullcast_ Custom Field Prep" Google Sheet.

Main entry points: build_carve.py (engine; --method fullcast|engine), make_page_data.py, set_stage.py, check_book_index.py,
make_mm_us_settings.py. Settings per segment: segments/*.json. golden/ holds frozen replay checks.
