"""Builds segment_fullcast.json for the intake page: one row per segment with the Fullcast plan and node
read from segments/<key>.json. Reads settings only; changes nothing. Run, then publish the output as the
'segment_fullcast' dataset on the page (see SOP)."""
import json, hashlib, re, sys, datetime
SEGS = ["sel_us","mm_us","mm_mx","mm_ca","cor_us","ent_mx","ent_ca"]
rows = []
for k in SEGS:
    raw = open(f"segments/{k}.json","rb").read()
    d = json.loads(raw); f = d.get("fullcast") or {}
    sha = hashlib.sha256(raw).hexdigest()[:12]
    if "options" in f:                                   # MM US: two plan options, one active
        o = f["options"].get(f.get("active") or "master", {})
        plan_name, plan_id, path, node = o.get("plan_name"), o.get("plan_id"), o.get("path"), o.get("mm_node")
        note = "active option: " + str(f.get("active"))
    else:
        m = re.match(r"(.+?)\s+([0-9a-f-]{36})$", f.get("plan") or "")
        plan_name, plan_id = (m.group(1), m.group(2)) if m else (f.get("plan"), None)
        path = f.get("path"); node = f.get("select_node") or f.get("core_node"); note = ""
    rows.append(dict(rk_id=k+"|fullcast", refreshed=datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), segment=k, plan_name=plan_name, plan_id=plan_id, node_path=path, node_id=node, note=note, settings_sha=sha))
json.dump(rows, open("../segment_fullcast.json","w"), indent=1, ensure_ascii=False)
for r in rows: print(r)
