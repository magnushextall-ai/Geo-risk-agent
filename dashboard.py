"""Builds the website (index.html) from risk.db and the dossiers folder. Run: python dashboard.py

The site is one self-contained page with separate views (landing page, Today's Assessment,
dossiers, world map, forecasts, methodology). All data is embedded at build time.
"""

import glob
import json
import math
import os
import sqlite3
from datetime import datetime, timezone, timedelta

import config

LABELS = {
    "armed_conflict": "Armed conflict", "military_tension": "Military tension",
    "terrorism": "Terrorism", "political_instability": "Political instability",
    "sanctions_trade": "Sanctions & trade", "energy_resources": "Energy & resources",
    "diplomacy": "Diplomacy", "cyber_hybrid": "Cyber & hybrid", "humanitarian": "Humanitarian",
}
STATUS_WEIGHT = {"Escalating": 30, "New": 20, "Steady": 10, "Cooling": 0, "Quiet": -20}
LEVELS = ["Moderate", "Elevated", "High", "Severe"]

# Set PREVIEW=1 to show dossiers that have not been approved yet (for reviewing drafts).
PREVIEW = os.environ.get("PREVIEW") == "1"


def load():
    from agent import connect  # also adds any newer columns to an older database
    import events
    import forecasts
    db = connect()
    events.ensure_schema(db)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(
        "SELECT source, title, link, fetched_at, country, region, category, severity, reason, demo, "
        "event_id FROM articles ORDER BY fetched_at DESC")]
    extra = {"events": events.summarise(db), "changes": events.gdelt_changes(db), "fc": forecasts.summary(db)}
    try:
        run = db.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
        run = dict(run) if run else None
    except sqlite3.OperationalError:
        run = None
    db.close()
    return rows, run, extra


def load_dossiers():
    out = []
    for path in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dossiers", "*.json"))):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("approved") or PREVIEW:
            out.append(d)
    return out


def assess(rows, extra, dossiers):
    """Picks the top risks, works out what changed since yesterday, and sets the overall level."""
    evs = [e for e in extra["events"] if e.get("country") not in (None, "", "Global", "Multiple")]
    if not evs:
        return None
    latest = max(e["last_seen"] for e in evs)
    yday = (datetime.fromisoformat(latest) - timedelta(days=1)).date().isoformat()
    recent = [e for e in evs if e["last_seen"] >= yday]

    def score(e):
        return e["recent_severity"] * 100 + min(e["recent_reports"], 60) * 2 + STATUS_WEIGHT.get(e["status"], 0)
    recent.sort(key=score, reverse=True)

    by_event = {}
    for r in rows:
        if r.get("event_id"):
            by_event.setdefault(r["event_id"], []).append(r)
    dos_by_country = {c: d["id"] for d in dossiers for c in d.get("match", [d.get("country")])}

    def why(e):
        arts = sorted(by_event.get(e["id"], []), key=lambda r: r["fetched_at"], reverse=True)
        arts.sort(key=lambda r: -(r["severity"] or 0))  # most severe first, newest within that
        for a in arts:
            if a.get("reason"):
                return a["reason"]
        return ""

    def changed(e):
        d = e.get("daily") or []
        today, prev = (d[-1] if d else 0), (d[-2] if len(d) > 1 else 0)
        if e["status"] == "New" or e["first_seen"] >= yday:
            return "New since yesterday."
        if prev == 0 and today == 0:
            return "No new reports today."
        if prev == 0:
            return f"Back in the news: {today} new report{'s' if today != 1 else ''} today."
        pct = round((today - prev) / prev * 100)
        if abs(pct) < 15:
            return f"Coverage steady ({today} reports today, {prev} yesterday)."
        return f"Coverage {'up' if pct > 0 else 'down'} {abs(pct)}% on yesterday ({today} reports today)."

    def pack(e, full=True):
        p = {k: e.get(k) for k in ("id", "name", "country", "region", "status", "recent_severity",
                                   "recent_reports", "lat", "lon", "first_seen", "last_seen", "daily")}
        p["dossier"] = dos_by_country.get(e["country"])
        p["top"] = (e.get("headlines") or [{}])[0]
        if full:
            p["why"] = why(e)
            p["changed"] = changed(e)
            p["headlines"] = (e.get("headlines") or [])[:8]
            p["sources"] = e.get("sources")
        return p

    top = [pack(e) for e in recent[:5]]
    sev5 = [e for e in recent if e["recent_severity"] >= 5]
    sev4 = [e for e in recent if e["recent_severity"] >= 4]
    esc = [e for e in recent if e["status"] in ("Escalating", "New") and e["recent_severity"] >= 4]
    lvl = 0
    if len(sev4) >= 2: lvl = 1
    if len(sev4) >= 4 or sev5: lvl = 2
    if any(e["status"] == "Escalating" for e in sev5): lvl = 3
    lead = top[0]
    lead_name = next((d["title"] for d in dossiers if d["id"] == lead["dossier"]), lead["name"])
    # Placeholder judgement built from the data. Step 4 replaces this with a written daily judgement.
    where = "" if lead["country"] in lead_name else f" ({lead['country']})"
    judgement = (f"{lead_name}{where} is the most serious risk today. "
                 f"{len(sev4)} active risk{'s are' if len(sev4) != 1 else ' is'} rated 4 or 5 out of 5, "
                 f"and {len(esc)} of them {'are' if len(esc) != 1 else 'is'} new or escalating.")

    markers = [pack(e, full=False) for e in recent[:14] if e.get("lat") is not None]
    # map: highest severity per country over the last 7 days
    week = (datetime.fromisoformat(latest) - timedelta(days=7)).date().isoformat()
    countries = {}
    for e in evs:
        if e["last_seen"] < week:
            continue
        c = countries.setdefault(e["country"], {"sev": 0, "events": []})
        c["sev"] = max(c["sev"], e["recent_severity"] or e["max_severity"] or 0)
        c["events"].append({"id": e["id"], "name": e["name"], "status": e["status"], "sev": e["recent_severity"],
                            "top": (e.get("headlines") or [{}])[0]})
    for c in countries.values():
        c["events"].sort(key=lambda x: -(x["sev"] or 0))
        c["events"] = c["events"][:6]

    # every event that can be opened from the page
    open_ids = {p["id"] for p in top} | {m["id"] for m in markers} | {x["id"] for c in countries.values() for x in c["events"]}
    risks = {e["id"]: pack(e) for e in evs if e["id"] in open_ids}

    rising = [c for c in (extra["changes"] or {}).get("rising", [])][:6]
    return {"date": latest, "level": LEVELS[lvl], "level_i": lvl, "judgement": judgement, "top": [p["id"] for p in top],
            "markers": markers, "countries": countries, "risks": risks, "rising": rising,
            "counts": {"sev4": len(sev4), "esc": len(esc), "active": len(recent)}}


def build():
    rows, run, extra = load()
    dossiers = load_dossiers()
    a = assess(rows, extra, dossiers)
    fc = extra["fc"]
    data = {
        "a": a,
        "dossiers": dossiers,
        "fc": fc,
        "labels": LABELS,
        "feeds": list(config.FEEDS.keys()),
        "run": run,
        "author": {"name": getattr(config, "AUTHOR_NAME", ""), "url": getattr(config, "AUTHOR_URL", "")},
        "generated": datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
        "demo": any(r["demo"] for r in rows),
        "preview": PREVIEW,
    }
    html = TEMPLATE.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    with open(config.DASHBOARD_PATH, "w", encoding="utf-8") as f:
        f.write(html)


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Geopolitical Risk Tracker</title>
<meta name="description" content="A daily assessment of geopolitical risk, with background dossiers on the biggest risks.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&family=IBM+Plex+Mono:wght@400;500&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<style>
:root{--paper:#ebe2cf;--paper2:#e2d6bb;--card:#f4eee1;--sand:#dcc69a;--sand2:#cdb17c;--ink:#17140f;--ink2:#4a4337;--muted:#7a705f;
--rule:rgba(23,20,15,.18);--green:#2f9a45;--green2:#257a37;--red:#d1352a;--red2:#a8231b;--blue:#7fb0e8;
--cond:"Archivo","Arial Narrow",system-ui,sans-serif;--serif:"Source Serif 4",Georgia,serif;--mono:"IBM Plex Mono",ui-monospace,Menlo,monospace}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 var(--serif);-webkit-font-smoothing:antialiased}
body:before{content:"";position:fixed;inset:0;pointer-events:none;z-index:50;opacity:.33;mix-blend-mode:multiply;
background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .09 0 0 0 0 .08 0 0 0 0 .06 0 0 0 .55 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
a{color:inherit;text-decoration-thickness:1px;text-underline-offset:3px}
:focus-visible{outline:2px solid var(--red);outline-offset:3px}
button{font:inherit;color:inherit}
.k{font:500 11px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.cond{font-family:var(--cond);font-stretch:72%;font-weight:800;text-transform:uppercase;letter-spacing:-.005em;line-height:.92}
.wrap{max-width:1160px;margin:0 auto;padding:0 22px}
.view{display:none}.view.on{display:block}
.ht{background-image:radial-gradient(var(--ink) 34%,transparent 36%);background-size:7px 7px}
/* top bar (inner pages) */
.bar{position:sticky;top:0;z-index:40;background:var(--paper);border-bottom:1.5px solid var(--ink)}
.bar .wrap{display:flex;align-items:center;gap:18px;height:54px}
.brand{font:800 18px/1 var(--cond);font-stretch:72%;text-transform:uppercase;text-decoration:none;white-space:nowrap}
.brand i{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--red);margin-right:8px;vertical-align:1px}
.nav{display:flex;gap:2px;margin-left:auto;min-width:0;overflow-x:auto;scrollbar-width:none}.nav::-webkit-scrollbar{display:none}
.nav a{font:500 12px var(--mono);text-transform:uppercase;letter-spacing:.06em;text-decoration:none;padding:6px 9px;border-radius:2px;white-space:nowrap}
.nav a.on{background:var(--ink);color:var(--paper)}
@media (max-width:760px){.bar .wrap{gap:10px}.brand span{display:none}}
/* ---------- landing ---------- */
.cover{min-height:100vh;min-height:100svh;position:relative;overflow:hidden;display:flex;flex-direction:column}
.cover .wrap{width:100%;flex:1;display:flex;flex-direction:column;padding-top:28px;padding-bottom:24px;position:relative;z-index:2}
.mast{display:flex;justify-content:space-between;align-items:flex-start;gap:18px;border-bottom:1.5px solid var(--ink);padding-bottom:14px}
.mast h1{margin:0;font-size:clamp(44px,8.4vw,112px)}
.mast h1 span{display:block}
.mast .meta{text-align:right;flex:none;padding-top:6px}
.mast .meta b{display:block;font:600 15px var(--mono)}
.stage{flex:1;display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1.25fr) minmax(0,.8fr);gap:28px;align-items:center;padding-top:22px}
.toprisk{align-self:start;padding-top:8px}
.toprisk .tag{display:inline-flex;align-items:center;gap:8px;background:var(--red);color:#fff;font:600 11px var(--mono);letter-spacing:.08em;text-transform:uppercase;padding:5px 9px}
.toprisk h2{font:600 clamp(24px,2.6vw,34px)/1.12 var(--serif);margin:14px 0 10px;letter-spacing:-.01em}
.toprisk p{margin:0 0 14px;color:var(--ink2);font-size:16px}
.btn{display:inline-flex;align-items:center;gap:8px;font:600 12px var(--mono);letter-spacing:.06em;text-transform:uppercase;text-decoration:none;background:var(--ink);color:var(--paper);padding:10px 14px;border:0;cursor:pointer}
.btn.ghost{background:transparent;color:var(--ink);box-shadow:inset 0 0 0 1.5px var(--ink)}
.btn:hover{background:var(--red)}.btn.ghost:hover{background:var(--ink);color:var(--paper)}
.levelchip{display:flex;gap:10px;align-items:center;margin-top:22px;padding-top:14px;border-top:1px solid var(--rule)}
.meter{display:flex;gap:3px}.meter i{width:18px;height:8px;background:var(--rule)}.meter i.f{background:var(--red)}
.globewrap{position:relative;aspect-ratio:1;width:100%;max-width:560px;justify-self:center}
.globewrap .paper{position:absolute;inset:-6% -10% -4% 4%;background:var(--green);clip-path:polygon(3% 6%,22% 0,47% 4%,71% 1%,98% 7%,96% 30%,100% 55%,95% 80%,98% 97%,72% 100%,50% 95%,24% 100%,2% 96%,5% 70%,0 44%,4% 22%);z-index:0}
.globewrap .paper:after{content:"";position:absolute;inset:0;opacity:.25;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence baseFrequency='.5' numOctaves='2'/%3E%3CfeColorMatrix values='0 0 0 0 0 0 0 0 0 .1 0 0 0 0 0 0 0 0 1.4 -.5'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
.globewrap .dots{position:absolute;width:34%;aspect-ratio:1;border-radius:50%;left:-9%;bottom:-3%;z-index:1;-webkit-mask:radial-gradient(circle,#000 30%,transparent 72%);mask:radial-gradient(circle,#000 30%,transparent 72%)}
#globe{position:relative;z-index:2;width:100%;height:100%;display:block;cursor:grab;touch-action:pan-y}
#globe:active{cursor:grabbing}
.mk circle.p{fill:none;stroke:var(--red);stroke-width:1.4;transform-box:fill-box;transform-origin:center;animation:pulse 2.6s ease-out infinite}
.mk circle.p2{animation-delay:1.3s}
.mk circle.d{fill:var(--red);stroke:var(--paper);stroke-width:1.2}
.mk{cursor:pointer}.mk:hover circle.d,.mk.hot circle.d{fill:var(--ink)}
@keyframes pulse{0%{transform:scale(.6);opacity:.95}100%{transform:scale(3.2);opacity:0}}
@media (prefers-reduced-motion:reduce){.mk circle.p{animation:none;opacity:.5;transform:scale(1.8)}html{scroll-behavior:auto}}
.tip{position:absolute;z-index:5;pointer-events:auto;max-width:250px;background:var(--ink);color:var(--paper);padding:10px 12px 11px;font:14px/1.35 var(--serif);box-shadow:4px 4px 0 var(--red);display:none;text-decoration:none}
.tip .k{color:#bfb5a2;display:block;margin-bottom:4px}
.tip b{font-weight:600}
.tip .go{display:block;margin-top:6px;font:600 11px var(--mono);letter-spacing:.06em;text-transform:uppercase;color:#f0a59e}
.legend{border:1.5px solid var(--ink);background:var(--card);padding:0;align-self:center}
.legend .lh{display:flex;justify-content:space-between;align-items:center;padding:10px 14px;border-bottom:1.5px solid var(--ink)}
.legend ol{list-style:none;margin:0;padding:0;counter-reset:s}
.legend li{border-bottom:1px solid var(--rule)}.legend li:last-child{border-bottom:0}
.legend li a{display:grid;grid-template-columns:30px 1fr auto;gap:6px;align-items:baseline;padding:11px 14px;text-decoration:none}
.legend li a:hover{background:var(--ink);color:var(--paper)}
.legend li a:hover .k{color:#bfb5a2}
.legend .n{font:500 12px var(--mono);color:var(--muted)}
.legend .t{font:800 19px/1 var(--cond);font-stretch:75%;text-transform:uppercase}
.legend .sym{display:flex;flex-direction:column;gap:7px;padding:12px 14px;border-top:1.5px solid var(--ink)}
.legend .sym div{display:flex;align-items:center;gap:10px;font:12px var(--mono);color:var(--ink2)}
.legend .sym i{width:10px;height:10px;border-radius:50%;background:var(--red);box-shadow:0 0 0 3px rgba(209,53,42,.25)}
.legend .sym s{width:18px;border-top:1.5px dashed var(--ink)}
.scrollcue{display:flex;justify-content:center;padding-top:10px}
.scrollcue a{font:500 11px var(--mono);letter-spacing:.1em;text-transform:uppercase;text-decoration:none;color:var(--ink2)}
.scrollcue a:after{content:"";display:block;width:1.5px;height:26px;background:var(--ink);margin:6px auto 0}
@media (max-width:980px){.stage{grid-template-columns:1fr 1fr}.legend{grid-column:2}.globewrap{grid-row:1 / span 2;grid-column:1}.toprisk{grid-column:2}}
@media (max-width:700px){.mast .meta{display:none}.stage{grid-template-columns:minmax(0,1fr);gap:22px}.globewrap,.legend,.toprisk{grid-column:1;grid-row:auto}.globewrap{max-width:420px;width:92%}.cover{min-height:0}}
/* ---------- assessment ---------- */
.assess{background:var(--card);border-top:1.5px solid var(--ink);border-bottom:1.5px solid var(--ink);position:relative}
.assess .wrap{padding-top:54px;padding-bottom:54px}
.sechead{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;border-bottom:1.5px solid var(--ink);padding-bottom:12px;margin-bottom:26px}
.sechead h2{margin:0;font-size:clamp(38px,6vw,72px)}
.panel{display:grid;grid-template-columns:240px 1fr;border:1.5px solid var(--ink);background:var(--paper);margin-bottom:34px}
.panel .lv{background:var(--ink);color:var(--paper);padding:22px 20px;display:flex;flex-direction:column;justify-content:space-between;gap:16px}
.panel .lv .k{color:#bfb5a2}
.panel .lv b{font:800 54px/.9 var(--cond);font-stretch:70%;text-transform:uppercase;color:#ff6a5c}
.panel .lv .meter i{background:#4a4337}.panel .lv .meter i.f{background:#ff6a5c}
.panel .jd{padding:22px 26px}
.panel .jd p{font:400 clamp(19px,2vw,23px)/1.4 var(--serif);margin:8px 0 0;max-width:62ch}
@media (max-width:700px){.panel{grid-template-columns:1fr}}
.risks{list-style:none;margin:0 0 40px;padding:0;border-top:1.5px solid var(--ink)}
.risk{display:grid;grid-template-columns:56px minmax(0,1.3fr) minmax(0,1fr) 120px;gap:22px;padding:20px 0;border-bottom:1px solid var(--rule);text-decoration:none;align-items:start}
.risk:hover{background:linear-gradient(90deg,rgba(23,20,15,.05),transparent)}
.risk .num{font:800 46px/.8 var(--cond);font-stretch:70%;color:var(--red)}
.risk h3{font:600 21px/1.2 var(--serif);margin:4px 0 6px}
.risk .why{margin:0;color:var(--ink2);font-size:15px}
.risk .chg{font:14px/1.4 var(--serif);color:var(--ink2)}
.risk .chg .k{display:block;margin-bottom:4px}
.risk .go{font:600 11px var(--mono);letter-spacing:.06em;text-transform:uppercase;text-align:right;padding-top:6px}
.risk .go em{display:block;font-style:normal;color:var(--red);margin-bottom:4px}
.st{display:inline-block;font:600 10.5px/1 var(--mono);letter-spacing:.06em;text-transform:uppercase;padding:4px 6px;border:1.2px solid var(--ink);margin-right:6px;vertical-align:2px}
.st.Escalating,.st.New{background:var(--red);border-color:var(--red);color:#fff}
.sevb{display:inline-flex;gap:2px;vertical-align:1px;margin-left:4px}.sevb i{width:7px;height:7px;background:var(--rule)}.sevb i.f{background:var(--ink)}
@media (max-width:820px){.risk{grid-template-columns:40px 1fr;gap:6px 14px}.risk .chg,.risk .go{grid-column:2;text-align:left}.risk .num{font-size:36px}}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:34px}
@media (max-width:820px){.two{grid-template-columns:minmax(0,1fr)}}
.subh{display:flex;align-items:baseline;justify-content:space-between;gap:10px;border-bottom:1.5px solid var(--ink);padding-bottom:8px;margin:0 0 4px}
.subh h3{margin:0;font:800 26px/1 var(--cond);font-stretch:72%;text-transform:uppercase}
.rise{list-style:none;margin:0;padding:0}
.rise li{display:grid;grid-template-columns:1fr auto;gap:12px;padding:11px 0;border-bottom:1px solid var(--rule);align-items:center}
.rise b{font-weight:600}.rise .d{display:block;color:var(--muted);font-size:13px}
.rise .x{font:600 18px var(--mono);color:var(--red2)}
.cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-top:44px}
.card{display:flex;flex-direction:column;border:1.5px solid var(--ink);background:var(--paper);text-decoration:none;min-height:210px;position:relative;overflow:hidden;transition:transform .15s}
.card:hover{transform:translate(-3px,-3px);box-shadow:6px 6px 0 var(--ink)}
.card .top{display:flex;justify-content:space-between;padding:10px 12px;border-bottom:1.5px solid var(--ink)}
.card h4{margin:0;padding:14px 12px 6px;font:800 30px/.92 var(--cond);font-stretch:70%;text-transform:uppercase}
.card p{margin:0;padding:0 12px 14px;font-size:14px;color:var(--ink2)}
.card .live{margin-top:auto;padding:10px 12px;border-top:1px solid var(--rule);font:500 12px/1.35 var(--mono);display:flex;gap:8px;align-items:center}
.card .live:before{content:"";flex:none;width:7px;height:7px;border-radius:50%;background:var(--red);animation:blink 1.8s infinite}
@keyframes blink{50%{opacity:.25}}
.card.g{background:var(--green);color:#fff}.card.g .top,.card.g .live{border-color:rgba(0,0,0,.6)}.card.g p{color:rgba(255,255,255,.88)}.card.g .k{color:rgba(255,255,255,.75)}.card.g .live:before{background:#fff}
@media (max-width:980px){.cards{grid-template-columns:1fr 1fr}}
@media (max-width:520px){.cards{grid-template-columns:1fr}.card{min-height:0}}
/* ---------- inner pages ---------- */
.page{padding-top:34px;padding-bottom:70px}
.crumbs{margin-bottom:16px}.crumbs a{text-decoration:none}.crumbs a:hover{text-decoration:underline}
.ph{border-bottom:1.5px solid var(--ink);padding-bottom:14px;margin-bottom:26px}
.ph h1{margin:6px 0 0;font-size:clamp(40px,6.5vw,80px)}
.ph p{margin:10px 0 0;max-width:68ch;color:var(--ink2);font-size:17px}
.hl{list-style:none;margin:0;padding:0;border-top:1.5px solid var(--ink)}
.hl li{padding:12px 0;border-bottom:1px solid var(--rule)}
.hl a{font-weight:600}.hl .s{display:block;font:12px var(--mono);color:var(--muted);margin-top:3px}
.spark{display:flex;align-items:flex-end;gap:3px;height:60px;margin:8px 0 4px}
.spark i{flex:1;background:var(--ink);min-height:1px}.spark i:last-child{background:var(--red)}
.facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border:1.5px solid var(--ink);margin-bottom:26px}
.facts>div{padding:14px 16px;border-left:1px solid var(--rule)}.facts>div:first-child{border-left:0}
.facts b{display:block;font:800 30px/1 var(--cond);font-stretch:72%;text-transform:uppercase;margin-top:4px}
@media (max-width:600px){.facts{grid-template-columns:1fr}.facts>div{border-left:0;border-top:1px solid var(--rule)}.facts>div:first-child{border-top:0}}
/* dossier */
.dhero{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:32px;align-items:center;border-bottom:1.5px solid var(--ink);padding-bottom:26px;margin-bottom:0}
.dhero h1{font-size:clamp(42px,6.4vw,84px);margin:8px 0 14px}
.dhero .dek{font:400 clamp(18px,1.9vw,21px)/1.45 var(--serif);margin:0;max-width:58ch}
.dhero .art{position:relative;aspect-ratio:1;max-width:340px;width:100%;justify-self:center}
.dhero .art .bg{position:absolute;inset:0;border-radius:50%;background:var(--paper2);overflow:hidden}
.dhero .art .grn{position:absolute;width:40%;height:40%;left:-4%;bottom:-2%;background:var(--green);clip-path:polygon(0 8%,30% 0,64% 6%,100% 0,94% 40%,100% 74%,90% 100%,52% 94%,14% 100%,6% 64%)}
.dhero .art svg{position:absolute;inset:0;width:100%;height:100%}
.dhero .art .lg{position:absolute;right:0;bottom:4%;background:var(--card);border:1.5px solid var(--ink);padding:6px 9px;font:11px/1.5 var(--mono)}
.dhero .art .lg b{font:800 15px var(--cond);font-stretch:72%;text-transform:uppercase;display:block}
@media (max-width:760px){.dhero{grid-template-columns:minmax(0,1fr)}.dhero .art{max-width:240px}}
.dbar{display:flex;flex-wrap:wrap;gap:0;border-bottom:1.5px solid var(--ink);margin-bottom:34px;position:sticky;top:54px;background:var(--paper);z-index:30}
.dbar>div{padding:11px 16px 11px 0;margin-right:16px;border-right:1px solid var(--rule)}
.dbar>div:last-child{border-right:0;margin-left:auto;margin-right:0;padding-right:0}
.dbar b{font:600 14px var(--mono);display:block}
.toggle{display:inline-flex;border:1.5px solid var(--ink)}
.toggle button{background:transparent;border:0;padding:8px 12px;font:600 11px var(--mono);letter-spacing:.06em;text-transform:uppercase;cursor:pointer}
.toggle button[aria-pressed=true]{background:var(--ink);color:var(--paper)}
@media (max-width:640px){.dbar{position:static}.dbar>div:last-child{margin-left:0;width:100%;padding-top:4px}}
.dsec{display:grid;grid-template-columns:215px minmax(0,1fr);gap:28px;padding:0 0 34px;margin-bottom:34px;border-bottom:1px solid var(--rule)}
.dsec>h2{margin:0;font:800 27px/.95 var(--cond);font-stretch:70%;text-transform:uppercase;position:sticky;top:120px;align-self:start}
.dsec>h2 small{display:block;font:500 11px var(--mono);letter-spacing:.08em;color:var(--muted);margin-bottom:6px}
@media (max-width:760px){.dsec{grid-template-columns:minmax(0,1fr);gap:14px}.dsec>h2{position:static}}
.claims{list-style:none;margin:0;padding:0}
.claims li{padding:0 0 16px;margin-bottom:16px;border-bottom:1px dashed var(--rule);font-size:17px}
.claims li:last-child{border-bottom:0;margin-bottom:0}
.lab{display:inline-block;font:600 10.5px/1 var(--mono);letter-spacing:.06em;text-transform:uppercase;padding:4px 6px;margin-right:8px;vertical-align:2px;white-space:nowrap}
.lab.Confirmed{background:var(--ink);color:var(--paper)}
.lab.Claimed{box-shadow:inset 0 0 0 1.2px var(--ink)}
.lab.Analysis{background:var(--green);color:#fff}
.who{font:500 12px var(--mono);color:var(--ink2);margin-right:6px}
.srcs{display:inline;white-space:normal}
.src{display:inline-block;font:500 11px/1 var(--mono);text-decoration:none;background:var(--paper2);border:1px solid var(--rule);padding:3px 5px;margin:4px 4px 0 0;vertical-align:1px}
.src:hover{background:var(--ink);color:var(--paper)}
.src.grp:hover{background:var(--paper2);color:inherit}.src.grp a{display:inline-block;min-width:15px;text-align:center;margin-left:3px;padding:0 2px;background:var(--card);border:1px solid var(--rule);text-decoration:none}.src.grp a:hover{background:var(--ink);color:var(--paper)}
.conf{font:500 11px var(--mono);color:var(--green2);margin-left:4px;white-space:nowrap}
.one{font:500 11px var(--mono);color:var(--muted);margin-left:4px;white-space:nowrap}
/* timeline */
.tl{position:relative}
.tl .track{display:flex;gap:0;overflow-x:auto;padding:18px 24px 8px 2px;scrollbar-width:thin;position:relative}
.tl .track:before{content:"";position:absolute;left:0;right:0;top:31px;border-top:1.5px solid var(--ink);min-width:100%}
.tl .track button{flex:0 0 auto;background:none;border:0;cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:8px;padding:6px 12px;position:relative;min-width:84px}
.tl .track button i{width:14px;height:14px;border-radius:50%;background:var(--paper);border:1.5px solid var(--ink);display:block}
.tl .track button span{font:600 12px var(--mono);white-space:nowrap}
.tl .track button[aria-selected=true] i{background:var(--red);border-color:var(--red);box-shadow:0 0 0 4px rgba(209,53,42,.25)}
.tl .track button[aria-selected=true] span{color:var(--red2)}
.tl .card2{border:1.5px solid var(--ink);background:var(--card);padding:16px 18px;margin-top:10px;display:grid;grid-template-columns:120px 1fr;gap:18px}
.tl .card2 b{font:800 34px/.9 var(--cond);font-stretch:70%;text-transform:uppercase;color:var(--red)}
.tl .card2 h3{margin:0 0 4px;font:600 20px var(--serif)}
.tl .card2 p{margin:0}
.tl .nav2{display:flex;gap:8px;margin-top:10px}
@media (max-width:600px){.tl .card2{grid-template-columns:1fr;gap:6px}}
.statrow{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border:1.5px solid var(--ink);margin-bottom:22px;background:var(--card)}
.statrow>div{padding:14px;border-left:1px solid var(--rule)}.statrow>div:first-child{border-left:0}
.statrow b{display:block;font:800 40px/1 var(--cond);font-stretch:70%;color:var(--red2)}
.statrow span{display:block;font-size:14px;line-height:1.3;margin:4px 0}
@media (max-width:700px){.statrow{grid-template-columns:1fr 1fr}.statrow>div:nth-child(3){border-left:0}.statrow>div:nth-child(n+3){border-top:1px solid var(--rule)}}
table.actors{width:100%;border-collapse:collapse;font-size:16px}
.actors th{text-align:left;font:500 11px var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted);border-bottom:1.5px solid var(--ink);padding:6px 10px 6px 0}
.actors td{border-bottom:1px solid var(--rule);padding:12px 12px 12px 0;vertical-align:top}
.actors td:first-child{font:800 19px/1.05 var(--cond);font-stretch:75%;text-transform:uppercase;width:28%}
@media (max-width:600px){.actors td:first-child{width:auto}.actors tr{display:block;border-bottom:1px solid var(--rule);padding:10px 0}.actors td{display:block;border:0;padding:2px 0}.actors thead{display:none}}
.disp{border:1.5px solid var(--ink);margin-bottom:18px}
.disp h3{margin:0;padding:10px 14px;border-bottom:1.5px solid var(--ink);font:600 19px var(--serif);background:var(--card)}
.disp .sides{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}
.disp .sides>div{padding:14px;border-left:1px solid var(--rule);font-size:15.5px}
.disp .sides>div:first-child{border-left:0}
.disp .sides .who{display:block;margin-bottom:6px;font-weight:600;color:var(--ink)}
@media (max-width:600px){.disp .sides>div{border-left:0;border-top:1px solid var(--rule)}.disp .sides>div:first-child{border-top:0}}
.scen{list-style:none;margin:0 0 8px;padding:0}
.scen li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 16px;padding:12px 0;border-bottom:1px solid var(--rule)}
.scen b{font:600 18px var(--serif)}
.scen .p{font:800 36px/1 var(--cond);font-stretch:70%;text-align:right;grid-row:span 2}
.scen .bar2{grid-column:1/-1;height:8px;background:var(--paper2);position:relative}
.scen .bar2 i{position:absolute;left:0;top:0;bottom:0;background:var(--red)}
.scen p{margin:0;color:var(--ink2);font-size:15px}
.watch{list-style:none;padding:0;margin:14px 0 0;border:1.5px solid var(--ink);background:var(--card)}
.watch li{padding:9px 14px 9px 38px;border-bottom:1px solid var(--rule);position:relative;font-size:15.5px}
.watch li:last-child{border-bottom:0}
.watch li:before{content:"";position:absolute;left:14px;top:15px;width:10px;height:10px;border:1.5px solid var(--red);border-radius:50%}
.conn{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.conn>*{border:1.5px solid var(--ink);padding:12px 14px;text-decoration:none;display:block;background:var(--paper)}
.conn a:hover{background:var(--ink);color:var(--paper)}
.conn b{display:block;font:800 20px/1 var(--cond);font-stretch:75%;text-transform:uppercase;margin-bottom:6px}
.conn span{font-size:14.5px}
.sourcelist{columns:2 320px;column-gap:28px;padding:0;margin:0;list-style:none}
.sourcelist li{break-inside:avoid;padding:7px 0;border-bottom:1px solid var(--rule);font-size:14.5px}
.sourcelist .s{display:block;font:11.5px var(--mono);color:var(--muted)}
.short .deep{display:none!important}
.draft{background:var(--red);color:#fff;font:600 12px var(--mono);letter-spacing:.04em;padding:8px 22px;text-align:center}
/* list of dossiers */
.dlist{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:18px}
/* map */
.mapbox{border:1.5px solid var(--ink);background:var(--card);position:relative;align-self:start}
#map{display:block;width:100%;height:auto}
#map path.c{stroke:var(--paper);stroke-width:.5;cursor:pointer}
#map path.c:hover{stroke:var(--ink);stroke-width:1.2}
#map path.c.sel{stroke:var(--ink);stroke-width:1.8}
.mapgrid{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(0,1fr);gap:22px}
@media (max-width:860px){.mapgrid{grid-template-columns:minmax(0,1fr)}}
.key{display:flex;flex-wrap:wrap;gap:12px;padding:10px 14px;border-top:1.5px solid var(--ink);font:12px var(--mono)}
.key span{display:inline-flex;align-items:center;gap:6px}.key i{width:14px;height:10px;display:inline-block;border:1px solid var(--rule)}
.side{border:1.5px solid var(--ink);background:var(--paper);padding:14px 16px;align-self:start}
.side h3{margin:4px 0 10px;font:800 30px/.95 var(--cond);font-stretch:70%;text-transform:uppercase}
/* forecasts */
.fc{list-style:none;margin:0;padding:0;border-top:1.5px solid var(--ink)}
.fc li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;padding:16px 0;border-bottom:1px solid var(--rule)}
.fc .q{font:600 17px/1.35 var(--serif);margin:0 0 6px}
.fc .r{color:var(--ink2);font-size:14.5px;margin:0}
.fc .pp{text-align:right}.fc .pp b{display:block;font:800 40px/1 var(--cond);font-stretch:70%}
.fc .out{display:inline-block;font:600 11px var(--mono);padding:3px 6px;margin-top:4px}
.fc .out.y{background:var(--ink);color:var(--paper)}.fc .out.n{box-shadow:inset 0 0 0 1.2px var(--ink)}
.fc .miss{color:var(--red2);font:600 11px var(--mono);display:block;margin-top:4px}
/* method */
.prose{max-width:72ch;font-size:17px}
.prose h2{font:800 32px/1 var(--cond);font-stretch:70%;text-transform:uppercase;margin:38px 0 10px;border-bottom:1.5px solid var(--ink);padding-bottom:8px}
.srcgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin-top:10px}
.srcgrid>div{border:1.5px solid var(--ink);padding:12px 14px;background:var(--card);font-size:15px}
.srcgrid b{font:800 19px var(--cond);font-stretch:75%;text-transform:uppercase;display:block;margin-bottom:4px}
/* footer */
footer{border-top:1.5px solid var(--ink);padding:22px 0 40px;font:13px/1.5 var(--mono);color:var(--ink2)}
footer .wrap{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
</style></head><body>
<div id="draftbar" class="draft" hidden>Preview: dossiers marked as drafts are visible here only until approved.</div>

<header class="bar" id="bar" hidden><div class="wrap">
  <a class="brand" href="#/"><i></i>Geopolitical Risk <span>Tracker</span></a>
  <nav class="nav" id="nav"></nav>
</div></header>

<main>
<!-- LANDING -->
<section class="view" id="v-home">
  <div class="cover">
    <div class="wrap">
      <div class="mast">
        <h1 class="cond"><span>Geopolitical</span><span>Risk Tracker</span></h1>
        <div class="meta"><span class="k">Daily assessment</span><b id="mdate"></b><span class="k" id="mlevel"></span></div>
      </div>
      <div class="stage">
        <div class="toprisk" id="toprisk"></div>
        <div class="globewrap">
          <div class="paper"></div><div class="dots ht"></div>
          <svg id="globe" role="img" aria-label="Globe showing today's risks. Hover or tap a red marker for its headline."></svg>
          <a class="tip" id="tip" href="#"></a>
        </div>
        <nav class="legend" aria-label="Sections">
          <div class="lh"><span class="k">Contents</span><span class="k" id="lhdate"></span></div>
          <ol id="menu"></ol>
          <div class="sym"><div><i></i>Active risk — hover or tap</div><div><s></s>Click a marker to open it</div></div>
        </nav>
      </div>
      <div class="scrollcue"><a href="#assessment" id="cue">Today’s assessment</a></div>
    </div>
  </div>
  <div class="assess" id="assessment"><div class="wrap" id="assessbody"></div></div>
</section>

<section class="view" id="v-page"><div class="wrap page" id="page"></div></section>
</main>

<footer><div class="wrap">
  <span id="credit"></span>
  <span id="updated"></span>
</div></footer>

<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/topojson-client@3.1.0/dist/topojson-client.min.js"></script>
<script>
const D=/*DATA*/null;
const A=D.a||{};
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtDate=s=>{if(!s)return'';const d=new Date(s.length<=7?s+'-01':s);if(isNaN(d))return s;return d.toLocaleDateString('en-GB',s.length<=7?{month:'long',year:'numeric'}:{day:'numeric',month:'long',year:'numeric'})};
const meter=(i,n=4)=>'<span class="meter">'+Array.from({length:n},(_,k)=>`<i class="${k<=i?'f':''}"></i>`).join('')+'</span>';
const sevb=s=>'<span class="sevb" title="Severity '+s+' of 5">'+[1,2,3,4,5].map(k=>`<i class="${k<=s?'f':''}"></i>`).join('')+'</span>';
const DOS=Object.fromEntries((D.dossiers||[]).map(d=>[d.id,d]));
const rname=r=>r.dossier&&DOS[r.dossier]?DOS[r.dossier].title:r.name;
const riskHref=r=>r.dossier&&DOS[r.dossier]?'#/dossier/'+r.dossier:'#/risk/'+r.id;
const ext=u=>`href="${esc(u)}" target="_blank" rel="noopener"`;

/* ---------- sections (only those with content are shown) ---------- */
const fcs=(D.fc&&D.fc.forecasts)||[];
const SECTIONS=[
  {id:'assessment',href:'#/',title:'Today’s Assessment',show:!!A.top},
  {id:'dossiers',href:'#/dossiers',title:'Risk Dossiers',show:(D.dossiers||[]).length>0},
  {id:'map',href:'#/map',title:'World Map',show:A.countries&&Object.keys(A.countries).length>0},
  {id:'forecasts',href:'#/forecasts',title:'Forecasts',show:fcs.length>0},
  {id:'method',href:'#/method',title:'Methodology & Sources',show:true},
].filter(s=>s.show);

function chrome(){
  $('menu').innerHTML=SECTIONS.map((s,i)=>`<li><a href="${s.id==='assessment'?'#assessment':s.href}" ${s.id==='assessment'?'data-scroll="1"':''}><span class="n">0${i+1}</span><span class="t">${esc(s.title)}</span><span class="k">→</span></a></li>`).join('');
  $('nav').innerHTML=SECTIONS.map(s=>`<a href="${s.href}" data-sec="${s.id}">${esc(s.title.replace(' & Sources','').replace('Today’s ',''))}</a>`).join('');
  const nm=D.author&&D.author.name;
  $('credit').innerHTML=nm?`Designed and built by ${D.author.url?`<a ${ext(D.author.url)}>${esc(nm)}</a>`:esc(nm)}, with the use of AI.`:'Built with the use of AI.';
  $('updated').textContent='Updated '+D.generated;
  if(D.preview)$('draftbar').hidden=false;
  document.querySelectorAll('[data-scroll]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();$('assessment').scrollIntoView({behavior:'smooth'})}));
  $('cue').addEventListener('click',e=>{e.preventDefault();$('assessment').scrollIntoView({behavior:'smooth'})});
}

/* ---------- landing ---------- */
function home(){
  if(!A.top){$('toprisk').innerHTML='<p>No assessment yet. The first daily run will fill this page.</p>';return}
  const lead=A.risks[A.top[0]];
  $('mdate').textContent=fmtDate(A.date);$('lhdate').textContent=fmtDate(A.date);
  $('mlevel').textContent='Overall: '+A.level;
  $('toprisk').innerHTML=`<span class="tag">● Top risk today</span>
    <h2>${esc(rname(lead))}</h2>
    <p>${esc(lead.why||lead.top.title||'')}</p>
    <a class="btn" href="${riskHref(lead)}">${lead.dossier&&DOS[lead.dossier]?'Open the dossier':'See the coverage'} →</a>
    <div class="levelchip"><span class="k">Overall risk</span>${meter(A.level_i)}<b class="k" style="color:var(--ink)">${esc(A.level)}</b></div>`;
  // assessment
  const top=A.top.map(id=>A.risks[id]);
  let h=`<div class="sechead"><h2 class="cond">Today’s<br>Assessment</h2><span class="k">${esc(fmtDate(A.date))}</span></div>
  <div class="panel"><div class="lv"><span class="k">Overall risk level</span><b>${esc(A.level)}</b>${meter(A.level_i)}</div>
  <div class="jd"><span class="k">Judgement</span><p>${esc(A.judgement)}</p></div></div>
  <div class="subh"><h3>Top risks</h3><span class="k">Click a risk to open it</span></div>
  <ol class="risks">${top.map((r,i)=>`<li><a class="risk" href="${riskHref(r)}">
     <span class="num">${i+1}</span>
     <div><span class="st ${esc(r.status)}">${esc(r.status)}</span><span class="k">${esc(r.country)}</span>${sevb(r.recent_severity)}
       <h3>${esc(rname(r))}</h3><p class="why"><span class="k">Why it matters · </span>${esc(r.why||'')}</p></div>
     <div class="chg"><span class="k">Since yesterday</span>${esc(r.changed)}</div>
     <div class="go">${r.dossier&&DOS[r.dossier]?'<em>Dossier</em>':''}Open →</div></a></li>`).join('')}</ol>`;
  const rising=A.rising||[];
  if(rising.length){
    h+=`<div class="two"><div><div class="subh"><h3>Unusual conflict activity</h3><span class="k">GDELT · 7 days vs usual</span></div>
    <ul class="rise">${rising.map(c=>`<li><div><b>${esc(c.country)}</b><span class="d">${esc((D.labels||{})[c.driver]||c.driver||'')} · ${Math.round(c.recent_per_day)} events a day, usually ${c.baseline_per_day}</span></div><span class="x">×${c.ratio.toFixed(1)}</span></li>`).join('')}</ul></div>
    <div><div class="subh"><h3>How to read this</h3></div><p style="color:var(--ink2);font-size:15.5px;margin:10px 0 0">Each country is compared with its own normal level of reported conflict events over the past month, from the open GDELT database. A high multiple means more reported fighting, protest or coercion than usual — not necessarily more than elsewhere. It is a prompt to look closer, not a verdict.</p></div></div>`;
  }
  // cards
  const d0=(D.dossiers||[])[0];
  const nC=A.countries?Object.values(A.countries).filter(c=>c.sev>=4).length:0;
  const nextF=fcs.filter(f=>f.status==='open').sort((a,b)=>a.deadline<b.deadline?-1:1)[0];
  const sc=D.fc&&D.fc.score||{};
  const cards=[];
  if(SECTIONS.find(s=>s.id==='dossiers'))cards.push(`<a class="card g" href="#/dossiers"><div class="top"><span class="k">02</span><span class="k">${D.dossiers.length} open</span></div><h4>Risk Dossiers</h4><p>The background to the biggest risks: history, people, disputes and scenarios.</p><div class="live">Latest: ${esc(d0.country)}, ${esc(fmtDate(d0.updated))}</div></a>`);
  if(SECTIONS.find(s=>s.id==='map'))cards.push(`<a class="card" href="#/map"><div class="top"><span class="k">03</span><span class="k">7 days</span></div><h4>World Map</h4><p>Every country shaded by its highest risk this week. Click to see why.</p><div class="live">${nC} countr${nC===1?'y':'ies'} at high or severe</div></a>`);
  if(SECTIONS.find(s=>s.id==='forecasts'))cards.push(`<a class="card" href="#/forecasts"><div class="top"><span class="k">04</span><span class="k">Scored</span></div><h4>Forecasts</h4><p>Dated predictions with probabilities, scored in public, misses included.</p><div class="live">${nextF?`Next due ${esc(fmtDate(nextF.deadline))}: ${Math.round(nextF.probability*100)}%`:`${sc.resolved||0} scored`}</div></a>`);
  cards.push(`<a class="card" href="#/method"><div class="top"><span class="k">05</span><span class="k">Open</span></div><h4>Method &amp; Sources</h4><p>Where the information comes from and the rules every claim follows.</p><div class="live">${(D.feeds||[]).length} news feeds · ${D.run?D.run.new_items+' new today':''}</div></a>`);
  h+=`<div class="cards">${cards.join('')}</div>`;
  $('assessbody').innerHTML=h;
}

/* ---------- landing globe ---------- */
let WORLD=null;const worldP=fetch('https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-110m.json').then(r=>r.json()).then(t=>{WORLD=t;return t}).catch(()=>null);
function globe(){
  const svg=d3.select('#globe'),tip=$('tip');
  const W=600;svg.attr('viewBox',`0 0 ${W} ${W}`);
  const proj=d3.geoOrthographic().scale(W/2-12).translate([W/2,W/2]).clipAngle(90).precision(.4);
  const path=d3.geoPath(proj);
  const lead=A.top&&A.risks[A.top[0]];
  let rot=[lead&&lead.lon!=null?-lead.lon+25:20,lead&&lead.lat!=null?-Math.max(-40,Math.min(40,lead.lat))*.6:-15];
  proj.rotate(rot);
  const defs=svg.append('defs');
  const pat=defs.append('pattern').attr('id','ht').attr('width',6).attr('height',6).attr('patternUnits','userSpaceOnUse');
  pat.append('circle').attr('cx',3).attr('cy',3).attr('r',1.1).attr('fill','#17140f').attr('opacity',.22);
  const rg=defs.append('radialGradient').attr('id','shade').attr('cx','35%').attr('cy','30%');
  rg.append('stop').attr('offset','55%').attr('stop-color','#000').attr('stop-opacity',0);
  rg.append('stop').attr('offset','100%').attr('stop-color','#000').attr('stop-opacity',.22);
  svg.append('path').datum({type:'Sphere'}).attr('class','sph').attr('fill','#efe7d6').attr('stroke','#17140f').attr('stroke-width',1.6);
  svg.append('path').datum(d3.geoGraticule10()).attr('class','grat').attr('fill','none').attr('stroke','#17140f').attr('stroke-opacity',.12).attr('stroke-width',.6);
  const land=svg.append('g');
  svg.append('path').datum({type:'Sphere'}).attr('fill','url(#ht)').attr('pointer-events','none');
  svg.append('path').datum({type:'Sphere'}).attr('fill','url(#shade)').attr('pointer-events','none');
  const mk=svg.append('g');
  const ms=(A.markers||[]);
  const g=mk.selectAll('g').data(ms).join('g').attr('class','mk').attr('tabindex',0).attr('role','link')
    .attr('aria-label',d=>d.name+' — '+(d.top&&d.top.title||''));
  g.append('circle').attr('class','p').attr('r',7);
  g.append('circle').attr('class','p p2').attr('r',7);
  g.append('circle').attr('class','d').attr('r',d=>d.recent_severity>=5?6.5:d.recent_severity>=4?5:4);
  g.append('circle').attr('r',16).attr('fill','transparent');
  let spinning=!matchMedia('(prefers-reduced-motion: reduce)').matches,hover=null;
  function draw(){
    svg.selectAll('path.sph,path.grat').attr('d',path);
    land.selectAll('path').attr('d',path);
    const c=proj.invert([W/2,W/2]);
    g.each(function(d){const vis=d3.geoDistance([d.lon,d.lat],c)<1.45;const p=proj([d.lon,d.lat]);
      d3.select(this).attr('transform',`translate(${p[0]},${p[1]})`).style('display',vis?null:'none')});
    if(hover)placeTip(hover);
  }
  worldP.then(t=>{if(!t)return;const f=topojson.feature(t,t.objects.countries).features;
    land.selectAll('path').data(f).join('path').attr('fill','#dcc69a').attr('stroke','#5b4a2c').attr('stroke-width',.45).attr('stroke-opacity',.7);
    draw()});
  function placeTip(d){
    const box=$('globe').getBoundingClientRect(),wrap=$('globe').parentNode.getBoundingClientRect();
    const p=proj([d.lon,d.lat]);const sx=box.width/W;
    let x=box.left-wrap.left+p[0]*sx+14,y=box.top-wrap.top+p[1]*sx-14;
    tip.style.display='block';
    if(x+tip.offsetWidth>wrap.width)x=box.left-wrap.left+p[0]*sx-tip.offsetWidth-14;
    tip.style.left=Math.max(0,x)+'px';tip.style.top=Math.max(0,y-tip.offsetHeight/2)+'px';
  }
  function show(d){hover=d;g.classed('hot',x=>x===d);
    tip.href=riskHref(d);
    tip.innerHTML=`<span class="k">${esc(d.country)} · ${esc(d.status)}</span><b>${esc(d.top&&d.top.title||d.name)}</b><span class="go">${d.dossier&&DOS[d.dossier]?'Open dossier':'Open'} →</span>`;
    placeTip(d)}
  function hide(){hover=null;g.classed('hot',false);tip.style.display='none'}
  const touch=matchMedia('(hover: none)').matches;
  g.on('mouseenter',(e,d)=>{spinning=false;show(d)}).on('focus',(e,d)=>{spinning=false;show(d)})
   .on('click',(e,d)=>{if(touch&&hover!==d){show(d);spinning=false;return}location.hash=riskHref(d)})
   .on('keydown',(e,d)=>{if(e.key==='Enter')location.hash=riskHref(d)});
  $('globe').addEventListener('mouseleave',()=>{setTimeout(()=>{if(!tip.matches(':hover')){hide();spinning=!matchMedia('(prefers-reduced-motion: reduce)').matches}},250)});
  tip.addEventListener('mouseleave',()=>{hide()});
  svg.call(d3.drag().filter(e=>!e.target.closest('.mk')).on('start',()=>{spinning=false;hide()}).on('drag',e=>{
    const r=proj.rotate();proj.rotate([r[0]+e.dx*.35,Math.max(-60,Math.min(60,r[1]-e.dy*.35))]);draw()}));
  let last=performance.now();
  d3.timer(()=>{const now=performance.now(),dt=now-last;last=now;
    if(spinning&&location.hash.replace('#','').replace('/','')===''&&!document.hidden){const r=proj.rotate();proj.rotate([r[0]+dt*.006,r[1]]);draw()}});
  draw();
}

/* ---------- risk page (events without a dossier) ---------- */
function riskPage(id){
  const r=A.risks&&A.risks[id];
  if(!r)return notFound();
  const d=r.daily||[];const mx=Math.max(1,...d);
  return `<div class="crumbs k"><a href="#/">Home</a> / Today’s assessment</div>
  <div class="ph"><span class="st ${esc(r.status)}">${esc(r.status)}</span><span class="k">${esc(r.country)} · ${esc(r.region||'')}</span>
  <h1 class="cond">${esc(r.name)}</h1>${r.why?`<p>${esc(r.why)}</p>`:''}</div>
  <div class="facts"><div><span class="k">Severity today</span><b>${r.recent_severity} / 5</b></div><div><span class="k">Reports, last 3 days</span><b>${r.recent_reports}</b></div><div><span class="k">Since yesterday</span><span style="display:block;margin-top:6px">${esc(r.changed||'')}</span></div></div>
  <div class="two"><div><div class="subh"><h3>Latest headlines</h3><span class="k">${r.sources||''} outlets</span></div>
  <ul class="hl">${(r.headlines||[]).map(x=>`<li><a ${ext(x.link)}>${esc(x.title)}</a><span class="s">${esc(x.source)} · ${esc(fmtDate(x.day))}</span></li>`).join('')}</ul></div>
  <div><div class="subh"><h3>Coverage, 14 days</h3><span class="k">reports a day</span></div>
  <div class="spark">${d.map(v=>`<i style="height:${Math.max(2,v/mx*100)}%" title="${v}"></i>`).join('')}</div>
  <span class="k">First seen ${esc(fmtDate(r.first_seen))}</span>
  ${r.dossier&&DOS[r.dossier]?`<p><a class="btn" href="#/dossier/${r.dossier}">Open the dossier →</a></p>`:`<p style="color:var(--ink2);font-size:15px">No dossier yet. Dossiers are written for risks that stay in the top five.</p>`}</div></div>`;
}

/* ---------- dossier ---------- */
function srcTags(d,keys){const g={};(keys||[]).forEach(k=>{const s=d.sources[k];if(s)(g[s.outlet]=g[s.outlet]||[]).push(s)});
  return Object.entries(g).map(([o,ss])=>ss.length===1?`<a class="src" ${ext(ss[0].url)} title="${esc(ss[0].title)}">${esc(o)} ↗</a>`
   :`<span class="src grp">${esc(o)} ${ss.map((s,i)=>`<a ${ext(s.url)} title="${esc(s.title)}">${i+1}</a>`).join('')}</span>`).join('')}
function claim(d,c){
  return `<li class="${c.key?'':'deep'}"><span class="lab ${esc(c.label)}">${esc(c.label)}</span>${c.who?`<span class="who">${esc(c.who)}</span>`:''}${esc(c.text)}
   ${c.conf?`<span class="conf">Confidence: ${esc(c.conf)}</span>`:''}${c.single?'<span class="one">· one source</span>':''}<span class="srcs">${srcTags(d,c.src)}</span></li>`;
}
function dossierPage(id){
  const d=DOS[id];if(!d)return notFound();
  const sec=(n,t,body,deep)=>`<section class="dsec ${deep?'deep':''}" id="s-${n}"><h2><small>${String(n).padStart(2,'0')}</small>${t}</h2><div>${body}</div></section>`;
  const tl=d.timeline||[];
  const sc=d.scenarios||{};
  let h=`<div class="crumbs k"><a href="#/">Home</a> / <a href="#/dossiers">Risk dossiers</a> / ${esc(d.country)}</div>
  <div class="dhero"><div><span class="k">Risk dossier${d.approved?'':' · draft'}</span><h1 class="cond">${esc(d.title.split(':')[0])}</h1><p class="dek">${esc(d.dek)}</p></div>
   <div class="art" aria-hidden="true"><div class="bg"></div><div class="grn"></div><svg id="dart"></svg><div class="lg"><b>${esc(d.country)}</b>● Havana — strike, 28 Dec</div></div></div>
  <div class="dbar"><div><span class="k">Risk level</span><b style="color:var(--red2)">${esc(d.level)}</b></div><div><span class="k">Confidence</span><b>${esc(d.confidence)}</b></div><div><span class="k">Last updated</span><b>${esc(fmtDate(d.updated))}</b></div>
   <div><span class="k">Version</span><div class="toggle" role="group" aria-label="Version"><button id="b-short" aria-pressed="true">2-minute</button><button id="b-deep" aria-pressed="false">Deep dive</button></div></div></div>
  <div id="dbody" class="short">`;
  let n=0;
  h+=sec(++n,'What just happened',`<ul class="claims">${d.happened.map(c=>claim(d,c)).join('')}</ul>`);
  h+=sec(++n,'Why now',`<ul class="claims">${d.whynow.map(c=>claim(d,c)).join('')}</ul>`);
  h+=sec(++n,'How we got here',`<div class="tl"><div class="track" role="tablist" id="tltrack">${tl.map((t,i)=>`<button role="tab" aria-selected="${i===tl.length-1}" data-i="${i}"><i></i><span>${esc(t.date)}</span></button>`).join('')}</div><div id="tlcard"></div></div>`,true);
  const hu=d.humanitarian||{};
  h+=sec(++n,'Humanitarian picture',`<div class="statrow">${(hu.stats||[]).map(s=>`<div><b>${esc(s.value)}</b><span>${esc(s.label)}</span><span class="k">${esc(s.date)}</span>${srcTags(d,s.src)}</div>`).join('')}</div><ul class="claims">${(hu.points||[]).map(c=>claim({...d},{...c,key:true})).join('')}</ul>`,true);
  h+=sec(++n,'Who’s involved',`<table class="actors"><thead><tr><th>Actor</th><th>What they want</th></tr></thead><tbody>${(d.actors||[]).map(a=>`<tr><td>${esc(a.name)}</td><td>${esc(a.wants)} ${srcTags(d,a.src)}</td></tr>`).join('')}</tbody></table>`,true);
  h+=sec(++n,'What’s disputed',(d.disputed||[]).map(q=>`<div class="disp"><h3>${esc(q.q)}</h3><div class="sides">${q.sides.map(s=>`<div><span class="who">${esc(s.who)}</span><span class="lab ${esc(s.label)}">${esc(s.label)}</span>${esc(s.text)}${s.conf?`<span class="conf">Confidence: ${esc(s.conf)}</span>`:''} ${srcTags(d,s.src)}</div>`).join('')}</div></div>`).join(''),true);
  h+=sec(++n,'What next',`<p class="k" style="margin:0 0 6px">Scenarios ${esc(sc.horizon||'')} · <span class="lab Analysis">Analysis</span> Confidence: ${esc(sc.confidence||'')}</p>
   <ul class="scen">${(sc.items||[]).map(s=>`<li><b>${esc(s.name)}</b><span class="p">${s.p}%</span><p>${esc(s.text)} ${srcTags(d,s.src)}</p><div class="bar2"><i style="width:${s.p}%"></i></div></li>`).join('')}</ul>
   <p class="k" style="text-transform:none;letter-spacing:0;font-size:12px">${esc(sc.note||'')}</p>
   <div class="subh" style="margin-top:22px"><h3>Signs to watch</h3></div><ul class="watch">${(sc.watch||[]).map((w,i)=>`<li class="${i>3?'deep':''}">${esc(w)}</li>`).join('')}</ul>`);
  h+=sec(++n,'Connected risks',`<div class="conn">${(d.connected||[]).map(c=>{
     const ev=c.match&&A.risks?Object.values(A.risks).find(r=>r.country===c.match):null;
     return `<div><b>${esc(c.name)}</b><span>${esc(c.why)}</span> ${srcTags(d,c.src)}${ev?`<a class="k" style="display:block;margin-top:8px;color:var(--red2)" href="#/risk/${ev.id}">In today’s tracker →</a>`:''}</div>`}).join('')}</div>`,true);
  const srcs=Object.values(d.sources).sort((a,b)=>a.outlet.localeCompare(b.outlet));
  h+=sec(++n,'Sources',`<p style="margin:0 0 12px;color:var(--ink2);font-size:15px">Every statement above links to the source that supports it. <b>Confirmed</b> means reported by at least two independent sources or established in official records. <b>Claimed</b> is what a named party says, not proof. <b>Analysis</b> is interpretation, with a confidence rating.</p><ul class="sourcelist">${srcs.map(s=>`<li><a ${ext(s.url)}>${esc(s.title)}</a><span class="s">${esc(s.outlet)}${s.date?' · '+esc(s.date):''}</span></li>`).join('')}</ul>${(d.access_notes||[]).length?`<div class="subh" style="margin-top:26px"><h3>Sources that refused access</h3></div><p style="margin:8px 0 6px;color:var(--ink2);font-size:15px">Where a source blocked automated access, it was not forced or worked around. These gaps are noted here.</p><ul class="watch">${d.access_notes.map(n=>`<li>${esc(n)}</li>`).join('')}</ul>`:''}<p class="k" style="margin-top:14px">Last updated ${esc(fmtDate(d.updated))}</p>`,true);
  h+=`</div>`;
  return h;
}
function dossierWire(id){
  const d=DOS[id];const body=$('dbody');
  const set=deep=>{body.classList.toggle('short',!deep);$('b-short').setAttribute('aria-pressed',!deep);$('b-deep').setAttribute('aria-pressed',deep)};
  $('b-short').onclick=()=>set(false);$('b-deep').onclick=()=>set(true);
  // timeline
  const tl=d.timeline||[];const card=$('tlcard');
  const pick=i=>{document.querySelectorAll('#tltrack button').forEach(b=>b.setAttribute('aria-selected',+b.dataset.i===i));
    const t=tl[i];card.innerHTML=`<div class="card2"><b>${esc(t.date)}</b><div><h3>${esc(t.title)}</h3><p>${esc(t.text)} ${srcTags(d,t.src)}</p>
    <div class="nav2"><button class="btn ghost" ${i===0?'disabled':''} data-go="${i-1}">← Earlier</button><button class="btn ghost" ${i===tl.length-1?'disabled':''} data-go="${i+1}">Later →</button></div></div></div>`;
    card.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>pick(+b.dataset.go));
    const sel=document.querySelector(`#tltrack button[data-i="${i}"]`);if(sel)sel.scrollIntoView({block:'nearest',inline:'center'})};
  document.querySelectorAll('#tltrack button').forEach(b=>b.onclick=()=>pick(+b.dataset.i));
  $('tltrack').addEventListener('keydown',e=>{const cur=+document.querySelector('#tltrack [aria-selected=true]').dataset.i;
    if(e.key==='ArrowRight'&&cur<tl.length-1){pick(cur+1);e.preventDefault()}if(e.key==='ArrowLeft'&&cur>0){pick(cur-1);e.preventDefault()}});
  if(tl.length)pick(tl.length-1);
  // country silhouette
  worldP.then(t=>{if(!t)return;const svg=d3.select('#dart');const W=300;svg.attr('viewBox',`0 0 ${W} ${W}`);
    const f=topojson.feature(t,t.objects.countries).features;const c=f.find(x=>x.properties.name===d.country);if(!c)return;
    const proj=d3.geoMercator().fitExtent([[30,70],[W-30,W-70]],c);const p=d3.geoPath(proj);
    const pat=svg.append('defs').append('pattern').attr('id','ht2').attr('width',5).attr('height',5).attr('patternUnits','userSpaceOnUse');
    pat.append('circle').attr('cx',2.5).attr('cy',2.5).attr('r',1.5).attr('fill','#17140f');
    svg.append('path').datum(c).attr('d',p).attr('fill','#dcc69a').attr('stroke','#17140f').attr('stroke-width',1.5);
    svg.append('path').datum(c).attr('d',p).attr('fill','url(#ht2)').attr('opacity',.55);
    const hv=proj([-82.36,23.13]);if(d.country==='Cuba'&&hv){const g=svg.append('g').attr('class','mk').attr('transform',`translate(${hv})`);
      g.append('circle').attr('class','p').attr('r',8);g.append('circle').attr('class','p p2').attr('r',8);g.append('circle').attr('class','d').attr('r',6)}});
}

/* ---------- other pages ---------- */
function dossiersPage(){
  return `<div class="crumbs k"><a href="#/">Home</a> / Risk dossiers</div>
  <div class="ph"><span class="k">Understand</span><h1 class="cond">Risk Dossiers</h1><p>Background briefings on the biggest risks: what happened, how we got here, who wants what, what is disputed and what could come next. Each has a 2-minute and a deep-dive version, and every statement links to its source.</p></div>
  <div class="dlist">${(D.dossiers||[]).map((d,i)=>`<a class="card ${i===0?'g':''}" href="#/dossier/${d.id}"><div class="top"><span class="k">${esc(d.country)}</span><span class="k">${esc(d.level)}</span></div><h4>${esc(d.title.split(':')[0])}</h4><p>${esc(d.dek)}</p><div class="live">Updated ${esc(fmtDate(d.updated))}${d.approved?'':' · draft'}</div></a>`).join('')}</div>`;
}
const ALIAS={"United States":"United States of America","DR Congo":"Dem. Rep. Congo","Central African Republic":"Central African Rep.","South Sudan":"S. Sudan","Bosnia and Herzegovina":"Bosnia and Herz.","Dominican Republic":"Dominican Rep.","Czech Republic":"Czechia","Ivory Coast":"Côte d'Ivoire","Equatorial Guinea":"Eq. Guinea","Western Sahara":"W. Sahara","Solomon Islands":"Solomon Is.","North Macedonia":"Macedonia","Türkiye":"Turkey","UAE":"United Arab Emirates","Eswatini":"eSwatini"};
const SEVCOL=['#efe7d6','#e3d3ad','#dcc69a','#e0955f','#d1352a','#8f1c15'];
function mapPage(){
  return `<div class="crumbs k"><a href="#/">Home</a> / World map</div>
  <div class="ph"><span class="k">Track</span><h1 class="cond">World Map</h1><p>Each country is shaded by the most serious risk reported there in the past seven days. Click a country to see its risks.</p></div>
  <div class="mapgrid"><div class="mapbox"><svg id="map" role="img" aria-label="World map of risk by country"></svg>
  <div class="key">${['No reports','1–2 Low','3 Medium','4 High','5 Severe'].map((t,i)=>`<span><i style="background:${SEVCOL[[0,2,3,4,5][i]]}"></i>${t}</span>`).join('')}</div></div>
  <aside class="side" id="mapside"><span class="k">Select a country</span><h3>Worldwide</h3><p style="font-size:15px;color:var(--ink2)">The countries at the highest level this week are listed below.</p><ul class="hl" id="maplist"></ul></aside></div>`;
}
function mapWire(){
  const C=A.countries||{};const byName={};Object.entries(C).forEach(([k,v])=>byName[ALIAS[k]||k]={...v,name:k});
  const list=(items)=>items.map(e=>`<li><a href="${riskHref(A.risks[e.id]||e)}">${esc(e.name)}</a><span class="s">${esc(e.status)} · severity ${e.sev}</span></li>`).join('');
  const worst=Object.entries(C).sort((a,b)=>b[1].sev-a[1].sev).slice(0,8);
  $('maplist').innerHTML=worst.map(([k,v])=>`<li><a href="#" data-c="${esc(ALIAS[k]||k)}">${esc(k)}</a><span class="s">Highest severity ${v.sev} · ${v.events.length} risk${v.events.length>1?'s':''}</span></li>`).join('');
  worldP.then(t=>{if(!t)return;const W=960,H=500;const svg=d3.select('#map').attr('viewBox',`0 0 ${W} ${H}`);
    const f=topojson.feature(t,t.objects.countries).features.filter(x=>x.properties.name!=='Antarctica');
    const proj=d3.geoNaturalEarth1().fitExtent([[6,6],[W-6,H-6]],{type:'FeatureCollection',features:f});const p=d3.geoPath(proj);
    svg.append('path').datum({type:'Sphere'}).attr('d',p).attr('fill','#efe7d6');
    const paths=svg.append('g').selectAll('path').data(f).join('path').attr('class','c').attr('d',p)
      .attr('fill',x=>{const c=byName[x.properties.name];return SEVCOL[c?Math.max(1,c.sev):0]})
      .on('click',(e,x)=>select(x.properties.name));
    paths.append('title').text(x=>{const c=byName[x.properties.name];return x.properties.name+(c?' — severity '+c.sev:'')});
    function select(name){paths.classed('sel',x=>x.properties.name===name);const c=byName[name];
      $('mapside').innerHTML=`<span class="k">Country</span><h3>${esc(c?c.name:name)}</h3>${c?`<p class="k">Highest severity this week: ${c.sev} / 5</p><ul class="hl">${list(c.events)}</ul>`:'<p style="color:var(--ink2)">No risks recorded here in the past seven days.</p>'}`}
    document.querySelectorAll('#maplist [data-c]').forEach(a=>a.onclick=e=>{e.preventDefault();select(a.dataset.c)});
  });
}
function forecastsPage(){
  const sc=D.fc.score||{};
  const open=fcs.filter(f=>f.status==='open').sort((a,b)=>a.deadline<b.deadline?-1:1);
  const done=fcs.filter(f=>f.status==='resolved').sort((a,b)=>(b.resolved_on||'')<(a.resolved_on||'')?-1:1);
  const miss=f=>(f.outcome===1&&f.probability<.5)||(f.outcome===0&&f.probability>.5);
  const row=f=>`<li><div><p class="q">${esc(f.question)}</p><p class="r">${esc(f.rationale||'')}</p><span class="k">${esc(f.country||'')} · Made ${esc(fmtDate(f.created))} · Deadline ${esc(fmtDate(f.deadline))}</span></div>
    <div class="pp"><span class="k">Probability</span><b>${Math.round(f.probability*100)}%</b>${f.status==='resolved'?`<span class="out ${f.outcome?'y':'n'}">${f.outcome?'Happened':'Did not happen'}</span>${miss(f)?'<span class="miss">Miss</span>':''}<span class="k" style="display:block;margin-top:4px">Brier ${f.brier_ai!=null?f.brier_ai.toFixed(2):'–'}</span>`:''}</div></li>`;
  return `<div class="crumbs k"><a href="#/">Home</a> / Forecasts</div>
  <div class="ph"><span class="k">Track record</span><h1 class="cond">Forecasts</h1><p>Specific questions with a probability and a deadline, set each week. Once the deadline passes each one is scored in public, including the misses. The Brier score runs from 0 (perfect) to 1; always guessing 50% scores 0.25.</p></div>
  <div class="facts"><div><span class="k">Scored so far</span><b>${sc.resolved||0}</b></div><div><span class="k">Average Brier score</span><b>${sc.ai!=null?sc.ai.toFixed(3):'–'}</b></div><div><span class="k">Still open</span><b>${sc.open||0}</b></div></div>
  ${done.length?`<div class="subh"><h3>Scored</h3></div><ul class="fc">${done.map(row).join('')}</ul>`:''}
  <div class="subh" style="margin-top:34px"><h3>Open</h3><span class="k">soonest first</span></div><ul class="fc">${open.map(row).join('')}</ul>`;
}
function methodPage(){
  return `<div class="crumbs k"><a href="#/">Home</a> / Methodology &amp; sources</div>
  <div class="ph"><span class="k">How it works</span><h1 class="cond">Methodology &amp; Sources</h1><p>The tracker does two jobs: it tracks risks as they happen and publishes a daily assessment, and it explains the background to the biggest ones in dossiers.</p></div>
  <div class="prose">
  <h2>Tracking, every day</h2>
  <p>Each morning the tracker collects the latest international headlines, rates each one for the type of risk and its severity from 1 to 5, and groups related headlines into ongoing events. Each event is marked New, Escalating, Steady, Cooling or Quiet by comparing its coverage with previous days. The top risks are the most severe active events, weighted by how much they are being reported and whether they are escalating.</p>
  <p>Separately, “unusual conflict activity” compares each country’s reported conflict events in the open GDELT database with that country’s own normal level, so that a sudden change stands out even where the absolute numbers are small.</p>
  <h2>Dossiers</h2>
  <p>Dossiers are researched only from the approved sources below, never from an open web search. They follow strict rules:</p>
  <ul><li>Major claims need two independent sources. Outlets repeating the same agency story count as one.</li>
  <li>Every statement is labelled <span class="lab Confirmed">Confirmed</span>, <span class="lab Claimed">Claimed</span> (with who claims it) or <span class="lab Analysis">Analysis</span>.</li>
  <li>Government statements are evidence of that government’s position, not proof.</li>
  <li>Think-tank views appear only in analysis, with any funding or leaning noted.</li>
  <li>Every factual claim links to its source. If no source supports it, it is left out. Wikipedia is never cited.</li>
  <li>Disputed issues are set out side by side, and each judgement carries a confidence rating.</li>
  <li>If a source refuses automated access, it is not forced or worked around. The gap is noted in the dossier instead.</li></ul>
  <h2>Approved sources</h2>
  <div class="srcgrid">
   <div><b>News</b>BBC, Le Monde, Al Jazeera, The Guardian, France 24, Deutsche Welle. Used mainly for headlines and links.</div>
   <div><b>Conflict data</b>GDELT (daily), UCDP (background).</div>
   <div><b>Humanitarian</b>ReliefWeb, OCHA, UNHCR, WFP, ACAPS.</div>
   <div><b>Economy &amp; energy</b>World Bank, IMF, IEA, US EIA.</div>
   <div><b>Law &amp; official positions</b>UN resolutions and meeting records, treaties, court rulings, sanctions lists, government statements.</div>
   <div><b>Background</b>House of Commons Library, US Congressional Research Service, Britannica, academic work.</div>
   <div><b>Analysis</b>Crisis Group, Chatham House, SIPRI, IISS, CSIS, CFR.</div>
   <div><b>Human rights</b>UN Human Rights Office, Human Rights Watch, Amnesty International.</div>
  </div>
  <p style="font-size:15px;color:var(--ink2)">Reuters, AP and AFP are not connected directly because their content needs a paid licence; their reports are linked where they appear through other outlets. ACLED is not used because its terms restrict use with AI systems.</p>
  <h2>Limits</h2>
  <p>Headline ratings and event grouping are automated and can be wrong. News coverage is uneven: some crises get far less attention than their human cost deserves. Forecast probabilities are judgements, not certainties, and are scored so that their accuracy can be checked.</p>
  ${D.run?`<p class="k" style="text-transform:none;letter-spacing:0">Latest run: ${esc(D.run.started_at.slice(0,16).replace('T',' '))} UTC · ${D.run.new_items} new headlines from ${(D.feeds||[]).join(', ')}.</p>`:''}
  </div>`;
}
function notFound(){return `<div class="ph"><h1 class="cond">Not found</h1><p><a href="#/">Back to the start</a></p></div>`}

/* ---------- router ---------- */
let homeDone=false;
function route(){
  const h=location.hash.replace(/^#\/?/,'');
  const [a,b]=h.split('/');
  const isHome=(a===''||a==='assessment');
  $('v-home').classList.toggle('on',isHome);$('v-page').classList.toggle('on',!isHome);
  $('bar').hidden=isHome;
  document.querySelectorAll('#nav a').forEach(x=>x.classList.toggle('on',x.dataset.sec===(a==='dossier'?'dossiers':a)));
  if(isHome){if(!homeDone){home();globe();homeDone=true}if(a==='assessment')$('assessment').scrollIntoView();document.title='Geopolitical Risk Tracker';return}
  let html='',wire=null,title='';
  if(a==='risk'){html=riskPage(b);title=(A.risks[b]||{}).name}
  else if(a==='dossier'){html=dossierPage(b);wire=()=>dossierWire(b);title=(DOS[b]||{}).title}
  else if(a==='dossiers'){html=dossiersPage();title='Risk dossiers'}
  else if(a==='map'){html=mapPage();wire=mapWire;title='World map'}
  else if(a==='forecasts'){html=forecastsPage();title='Forecasts'}
  else if(a==='method'){html=methodPage();title='Methodology & sources'}
  else html=notFound();
  $('page').innerHTML=html;if(wire)wire();
  document.title=(title?title+' — ':'')+'Geopolitical Risk Tracker';
  window.scrollTo(0,0);
}
chrome();addEventListener('hashchange',route);route();
</script></body></html>"""

if __name__ == "__main__":
    build()
    print(f"Website written to {config.DASHBOARD_PATH}")
