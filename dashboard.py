"""Builds a self-contained HTML dashboard from risk.db. Run: python dashboard.py"""

import json
import sqlite3
from datetime import datetime, timezone

import config

LABELS = {
    "armed_conflict": "Armed conflict", "military_tension": "Military tension",
    "terrorism": "Terrorism", "political_instability": "Political instability",
    "sanctions_trade": "Sanctions & trade", "energy_resources": "Energy & resources",
    "diplomacy": "Diplomacy", "cyber_hybrid": "Cyber & hybrid", "humanitarian": "Humanitarian",
}


def load():
    from agent import connect  # also adds any newer columns to an older database
    import events
    db = connect()
    events.ensure_schema(db)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(
        "SELECT source, title, link, fetched_at, country, region, category, severity, reason, demo, "
        "energy_themes, chokepoint, energy_note, event_id FROM articles ORDER BY fetched_at DESC")]
    import forecasts
    extra = {"events": events.summarise(db), "changes": events.gdelt_changes(db), "fc": forecasts.summary(db)}
    try:
        run = db.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
        run = dict(run) if run else None
    except sqlite3.OperationalError:
        run = None
    try:
        gdelt = [dict(r) for r in db.execute(
            "SELECT day, country, region, category, events, mentions, goldstein FROM gdelt_daily")]
    except sqlite3.OperationalError:  # GDELT not loaded yet
        gdelt = []
    db.close()
    return rows, gdelt, run, extra


def build():
    rows, gdelt, run, extra = load()
    data = {
        **extra,
        "run": run,
        "rows": rows,
        "gdelt": gdelt,
        "labels": LABELS,
        "energy": {k: label for k, (label, _) in config.ENERGY_THEMES.items()},
        "chokepoints": config.CHOKEPOINTS,
        "author": {"name": getattr(config, "AUTHOR_NAME", ""), "url": getattr(config, "AUTHOR_URL", "")},
        "generated": datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
        "demo": any(r["demo"] for r in rows),
    }
    html = TEMPLATE.replace("/*DATA*/null", json.dumps(data))
    with open(config.DASHBOARD_PATH, "w", encoding="utf-8") as f:
        f.write(html)


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Geopolitical Risk Tracker</title>
<meta name="description" content="A daily assessment of geopolitical risk from international news and GDELT conflict data.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light;
--paper:#eef1f4;--surface:#ffffff;--ink:#172033;--ink2:#4b5568;--muted:#737c8f;--rule:#d9dee6;--grid:#e6e9ee;--axis:#c3c9d3;
--border:rgba(23,32,51,.10);--s1:#2a78d6;--crit:#c2362f;--warn:#fab219;--hover:#f3f5f8;
--q1:#cde2fb;--q2:#9ec5f4;--q3:#6da7ec;--q4:#3987e5;--q5:#256abf;--q6:#184f95;--q7:#0d366b;--hiink:#fff;
--serif:"Source Serif 4",Georgia,"Times New Roman",serif;--sans:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;
--paper:#0e1218;--surface:#161b23;--ink:#e6e9ee;--ink2:#b3bac6;--muted:#858d9b;--rule:#2a313c;--grid:#232a34;--axis:#38404c;
--border:rgba(255,255,255,.08);--s1:#3987e5;--crit:#e5594f;--hover:#1c222b;
--q1:#104281;--q2:#184f95;--q3:#1c5cab;--q4:#256abf;--q5:#3987e5;--q6:#6da7ec;--q7:#9ec5f4;--hiink:#0e1218}}
:root[data-theme="dark"]{color-scheme:dark;
--paper:#0e1218;--surface:#161b23;--ink:#e6e9ee;--ink2:#b3bac6;--muted:#858d9b;--rule:#2a313c;--grid:#232a34;--axis:#38404c;
--border:rgba(255,255,255,.08);--s1:#3987e5;--crit:#e5594f;--hover:#1c222b;
--q1:#104281;--q2:#184f95;--q3:#1c5cab;--q4:#256abf;--q5:#3987e5;--q6:#6da7ec;--q7:#9ec5f4;--hiink:#0e1218}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 var(--sans)}
a{color:inherit;text-decoration-color:var(--axis);text-underline-offset:2px}a:hover{text-decoration-color:currentColor}
:focus-visible{outline:2px solid var(--s1);outline-offset:2px;border-radius:3px}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
/* blocks */
.block{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:20px 22px;margin-bottom:16px}
.block>h2,.sec-h{font:600 20px/1.25 var(--serif);margin:0 0 4px}
h3{font:600 15px/1.3 var(--sans);margin:0 0 6px;color:var(--ink)}
.note{color:var(--muted);font-size:13px;margin:0 0 14px;max-width:72ch}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.grid2>*{min-width:0}
@media (max-width:820px){.grid2{grid-template-columns:1fr}}
.banner{background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--warn);border-radius:8px;padding:10px 14px;margin:0 0 16px;color:var(--ink2)}
/* lead */
.lead{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:0;padding:0;overflow:hidden}
@media (max-width:820px){.lead{grid-template-columns:1fr}}
.lead-main{padding:26px 28px 24px}
.lead-meta{display:flex;align-items:center;gap:10px;color:var(--ink2);font-size:14px}
.lead-h{font:600 clamp(26px,3.6vw,38px)/1.12 var(--serif);letter-spacing:-.015em;margin:12px 0 12px;max-width:22ch}
.lead-sum{font:400 17px/1.55 var(--serif);color:var(--ink2);margin:0 0 16px;max-width:60ch}
.lead-hl{list-style:none;margin:0;padding:0;border-top:1px solid var(--rule)}
.lead-hl li{padding:9px 0;border-bottom:1px solid var(--rule);font-size:14px}
.lead-hl .src{display:block;color:var(--muted);font-size:12px;margin-top:2px}
.lead-side{background:var(--hover);padding:22px 22px 18px;border-left:1px solid var(--rule)}
@media (max-width:820px){.lead-side{border-left:0;border-top:1px solid var(--rule)}}
.lead-side h3{margin-bottom:10px}
/* change lists */
.chg{list-style:none;margin:0;padding:0}
.chg li{padding:9px 0;border-bottom:1px solid var(--rule);display:flex;gap:10px;align-items:baseline}
.chg li:last-child{border-bottom:0}
.chg .ic{width:14px;flex:none;text-align:center;font-size:12px}
.chg .t{font-weight:500;font-size:14px}.chg .d{color:var(--muted);font-size:12px}
/* stat strip */
.stats{display:grid;grid-template-columns:repeat(4,1fr);margin:0 0 16px;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.stats>div{padding:14px 16px;border-left:1px solid var(--rule)}.stats>div:first-child{border-left:0;padding-left:0}
.stats b{display:block;font:600 24px/1.2 var(--sans);font-variant-numeric:tabular-nums}
.stats span{color:var(--ink2);font-size:13px}
@media (max-width:640px){.stats{grid-template-columns:1fr 1fr}.stats>div:nth-child(3){border-left:0;padding-left:0}.stats>div:nth-child(n+3){border-top:1px solid var(--rule)}}
/* forecasts glance */
.fq{font:600 16px/1.35 var(--serif);margin:0}
.glance li{display:grid;grid-template-columns:1fr auto;gap:12px;align-items:baseline}
.big-pct{font:600 20px var(--sans);font-variant-numeric:tabular-nums;text-align:right}
.big-pct small{display:block;font:400 12px var(--sans);color:var(--muted)}
.more{display:inline-block;margin-top:12px;font-size:14px;font-weight:500;color:var(--s1);background:none;border:0;padding:0;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
/* tables */
.tw{overflow-x:auto}
table.list{width:100%;border-collapse:collapse;font-size:14px}
.list th{text-align:left;color:var(--muted);font-weight:500;font-size:12px;border-bottom:1px solid var(--axis);padding:6px 8px}
.list td{border-bottom:1px solid var(--rule);padding:10px 8px;vertical-align:top}
.list td.q{min-width:240px}
.sev{font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums}
.pct{font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap}
.sub{color:var(--muted);font-size:12px;margin-top:2px}
.pill{display:inline-block;font-size:11px;line-height:1.3;color:var(--ink2);border:1px solid var(--rule);border-radius:999px;padding:1px 7px;margin:4px 4px 0 0;white-space:nowrap}
.st{display:inline-block;font-size:12px;font-weight:500;border-radius:999px;padding:2px 9px;white-space:nowrap;border:1px solid var(--rule);color:var(--ink2);background:var(--surface)}
.st.up{color:var(--crit);border-color:var(--crit)}.st.new{color:var(--ink);border-color:var(--ink)}
.evrow{cursor:pointer}.evrow:hover td{background:var(--hover)}
.evrow .caret{color:var(--muted);font-size:11px;margin-left:6px}
.evd td{padding:2px 8px 14px;background:var(--hover)}
.evd ul{margin:0;padding-left:18px}.evd li{margin:4px 0;font-size:13px}
.spark{display:block}
/* collapsibles */
details.fold{background:var(--surface);border:1px solid var(--border);border-radius:8px;margin-bottom:16px}
details.fold>summary{list-style:none;cursor:pointer;padding:16px 22px;display:flex;justify-content:space-between;align-items:center;gap:12px}
details.fold>summary::-webkit-details-marker{display:none}
details.fold>summary .sec-h{margin:0;font-size:18px}
details.fold>summary::after{content:"Show";font-size:14px;font-weight:500;color:var(--s1)}
details.fold[open]>summary::after{content:"Hide"}
details.fold>.body{padding:0 22px 18px}
details.inline summary{cursor:pointer;color:var(--ink2);font-size:13px;margin-top:4px}
details.inline p{margin:6px 0 0;font-size:13px;color:var(--ink2)}
/* charts */
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--muted);font-size:11px;font-family:var(--sans)}
.tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--rule);border-radius:6px;padding:6px 9px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);display:none;z-index:9}
.heat{width:100%;border-collapse:separate;border-spacing:2px;font-size:12px}
.heat th{color:var(--ink2);font-weight:500;text-align:left;padding:4px}
.heat th.c{text-align:center;writing-mode:vertical-rl;transform:rotate(180deg);height:118px;vertical-align:bottom}
.heat td{text-align:center;border-radius:4px;height:30px;min-width:30px;color:var(--ink);font-variant-numeric:tabular-nums}
.legend{display:flex;align-items:center;gap:6px;color:var(--muted);font-size:11px;margin-top:8px}
.legend span{width:18px;height:10px;border-radius:2px;display:inline-block}
.choke{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:10px 0 20px}
.cp{border:1px solid var(--rule);border-radius:6px;padding:10px 12px;min-width:0}
.cp .n{font:600 22px/1.2 var(--sans);margin:2px 0;font-variant-numeric:tabular-nums}.cp .k{color:var(--ink2);font-size:12px}
.cp .h{font-size:12px;color:var(--ink2);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.mini{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin:4px 0 20px}
code{font-size:12px;background:var(--grid);padding:1px 4px;border-radius:4px}
/* globe */
:root{--ocean:#dde5ee;--land:#fbfcfd;--landline:#c9d2de;--sv1:#f4c7a3;--sv2:#ec9a6a;--sv3:#dc6a3c;--sv4:#b9401f;--sv5:#7d1c0c}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--ocean:#0f1822;--land:#1f2733;--landline:#323c4a;--sv1:#6e3420;--sv2:#9c4a2a;--sv3:#d0653a;--sv4:#f08a5d;--sv5:#ffc6a6}}
:root[data-theme="dark"]{--ocean:#0f1822;--land:#1f2733;--landline:#323c4a;--sv1:#6e3420;--sv2:#9c4a2a;--sv3:#d0653a;--sv4:#f08a5d;--sv5:#ffc6a6}
.globe-wrap{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:24px;align-items:start}
@media (max-width:860px){.globe-wrap{grid-template-columns:1fr}}
.globe-stage{position:relative}
#globe{display:block;margin:0 auto;touch-action:none;cursor:grab;user-select:none}
#globe:active{cursor:grabbing}
#globe .ocean{fill:var(--ocean)}#globe .grat{fill:none;stroke:var(--landline);stroke-width:.5;opacity:.6}
#globe .land{stroke:var(--landline);stroke-width:.6}
#globe .mk{stroke:var(--surface);stroke-width:1.5;cursor:pointer}
#globe .ring{fill:none;stroke:var(--ink);stroke-width:1.5;pointer-events:none}
#globe .sel{fill:none;stroke:var(--s1);stroke-width:2.5;pointer-events:none}
.gctl{position:absolute;right:8px;bottom:8px;display:flex;flex-direction:column;gap:4px}
.gctl button{width:34px;height:34px;border-radius:6px;border:1px solid var(--rule);background:var(--surface);color:var(--ink);font:500 18px/1 var(--sans);cursor:pointer}
.gctl button.txt{font-size:12px;height:28px}
.ghint{color:var(--muted);font-size:12px;margin:8px 0 0}
.seg{display:inline-flex;border:1px solid var(--rule);border-radius:6px;overflow:hidden}
.seg button{font:500 13px var(--sans);color:var(--ink2);background:var(--surface);border:0;border-left:1px solid var(--rule);padding:6px 11px;cursor:pointer}
.seg button:first-child{border-left:0}.seg button[aria-pressed="true"]{background:var(--ink);color:var(--surface)}
.gside h3{margin:18px 0 8px}.gside h3:first-child{margin-top:0}
.slegend{display:flex;align-items:flex-end;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--ink2)}
.slegend div{display:flex;flex-direction:column;align-items:center;gap:4px}
.slegend svg{width:30px;height:30px}.glist svg{width:22px;height:22px}
.gbox{position:relative}
.glist{list-style:none;margin:0;padding:0}
.glist li{border-bottom:1px solid var(--rule)}
.glist button{all:unset;box-sizing:border-box;display:grid;grid-template-columns:22px 1fr;gap:8px;width:100%;padding:8px 0;cursor:pointer}
.glist button:hover .t{text-decoration:underline}.glist button:focus-visible{outline:2px solid var(--s1)}
.glist .t{font-size:14px;font-weight:500}.glist .d{font-size:12px;color:var(--muted)}
.gdetail h4{font:600 20px/1.25 var(--serif);margin:8px 0 4px}
.gdetail ul{margin:10px 0 0;padding-left:18px;font-size:13px}.gdetail li{margin:4px 0}
.mapdark{--surface:#101a38;--ink:#eef3fa;--ink2:#bac7da;--muted:#8d9db6;--rule:#26375c;--hover:#18264a;--border:rgba(255,255,255,.07);background:#0e1631;color:var(--ink);border-color:#0e1631}
.mapdark .glist .t{color:var(--ink)}.mapdark a{color:var(--ink)}
.hleg{margin-top:12px}.hleg .bar{display:flex;height:12px;border-radius:2px;overflow:hidden}.hleg .bar span{flex:1}
.hleg .ticks{display:flex;justify-content:space-between;font-size:12px;color:var(--ink2);margin-top:4px;font-variant-numeric:tabular-nums}
.yleg{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--ink2);margin-top:12px}.yleg span{width:22px;height:3px;background:#ffe14a;border-radius:2px}
.shleg{display:flex;align-items:center;gap:6px;color:var(--muted);font-size:11px;margin-top:8px}
.shleg span{width:18px;height:10px;border-radius:2px;display:inline-block}
footer{color:var(--muted);font-size:13px;padding:8px 0 40px;border-top:1px solid var(--rule)}
footer p{margin:10px 0 0;max-width:80ch}
footer .fine{font-size:11px;color:var(--muted);opacity:.85}
/* filters */
select{max-width:100%;font:inherit;font-size:14px;color:var(--ink);background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:6px 8px}
/* ---------- hero */
.hero{position:relative;height:210vh;background:#0a1422;color:#eef3fa}
.hero-pin{position:sticky;top:0;height:100vh;overflow:hidden;display:flex;flex-direction:column;align-items:center}
.hero-text{text-align:center;padding:clamp(28px,6vh,64px) 16px 0;z-index:2;will-change:transform,opacity}
.hero-title{font:600 clamp(40px,7.4vw,104px)/0.98 var(--serif);letter-spacing:-.025em;margin:0}
.hero-sub{font-size:clamp(14px,1.4vw,17px);color:#9fb2ca;margin:16px auto 0;max-width:60ch}
.hero-globe{position:relative;flex:1;width:100%;min-height:0;display:flex;align-items:center;justify-content:center}
#heroGlobe{display:block;flex:none}
.hero-cap{position:absolute;right:max(16px,6vw);bottom:12vh;max-width:330px;background:rgba(10,20,34,.82);border:1px solid #2a4363;border-radius:10px;padding:16px 18px;opacity:0;transform:translateY(12px);transition:opacity .35s,transform .35s;backdrop-filter:blur(6px)}
.hero-cap.on{opacity:1;transform:none}
.hero-cap .k{color:#9fb2ca;font-size:13px}
.hero-cap h2{font:600 22px/1.2 var(--serif);margin:6px 0 6px;color:#fff}
.hero-cap p{margin:0;color:#c9d5e4;font-size:14px}
.hero-cap a{display:inline-block;margin-top:10px;color:#ffb98c;font-weight:500;font-size:14px}
.hero-cue{transition:opacity .3s;position:absolute;bottom:22px;left:50%;transform:translateX(-50%);color:#9fb2ca;font-size:13px;text-decoration:none;display:flex;flex-direction:column;align-items:center;gap:6px}
.hero-cue::after{content:"";width:1px;height:28px;background:linear-gradient(#9fb2ca,transparent)}
.hero-fallback{color:#9fb2ca;font-size:14px}
@media (max-width:700px){.hero-cap{left:16px;right:16px;bottom:9vh;max-width:none}
  .hero-globe{align-items:flex-start;padding-top:2vh}}
/* ---------- side menu */
.side{position:fixed;top:0;left:0;bottom:0;width:236px;z-index:20;background:var(--surface);border-right:1px solid var(--rule);
  padding:22px 18px;display:flex;flex-direction:column;gap:22px;transform:translateX(-100%);transition:transform .35s ease;overflow-y:auto}
.side.show{transform:none}
.side-brand{font:600 19px/1.15 var(--serif);text-decoration:none;color:var(--ink)}
.side nav{display:flex;flex-direction:column;gap:2px}
.side nav a{display:flex;justify-content:space-between;align-items:baseline;text-decoration:none;color:var(--ink2);font-size:15px;padding:8px 10px;border-radius:6px;border-left:3px solid transparent}
.side nav a:hover{background:var(--hover);color:var(--ink)}
.side nav a.on{color:var(--ink);font-weight:600;background:var(--hover);border-left-color:var(--s1)}
.side nav .n{font-size:12px;color:var(--muted);font-weight:400;font-variant-numeric:tabular-nums}
.side-filters{display:flex;flex-direction:column;gap:10px;border-top:1px solid var(--rule);padding-top:18px}
.side-filters label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
.side-upd{margin-top:auto;font-size:12px;color:var(--muted)}
.menu-btn{display:none;position:fixed;left:16px;bottom:16px;z-index:21;font:600 14px var(--sans);background:var(--ink);color:var(--surface);border:0;border-radius:999px;padding:11px 18px;box-shadow:0 6px 20px rgba(0,0,0,.25);cursor:pointer}
.scrim{display:none}
@media (min-width:1100px){.layout{margin-left:236px}}
@media (max-width:1099px){
  .side{box-shadow:0 0 40px rgba(0,0,0,.25)}
  .side.show{transform:translateX(-100%)}.side.open{transform:none}
  .menu-btn.show{display:block}
  .scrim.on{display:block;position:fixed;inset:0;background:rgba(10,20,34,.4);z-index:19}}
/* ---------- sections */
.layout{min-height:100vh}
.content{max-width:1080px;margin:0 auto;padding:40px 16px 0}
@media (min-width:1100px){.content{padding:48px 40px 0}}
.sec{padding:16px 0 56px;scroll-margin-top:16px}
.sec-head{margin:0 0 22px;max-width:70ch}
.sec-head h2{font:600 clamp(28px,3.2vw,38px)/1.1 var(--serif);letter-spacing:-.015em;margin:0 0 8px}
.sec-head p{margin:0;color:var(--ink2);font-size:16px}
.sec+.sec{border-top:1px solid var(--rule);padding-top:48px}
/* ---------- extra graphics */
.lead-top{display:grid;grid-template-columns:1fr auto;gap:18px;align-items:start}
.locator{width:132px;height:132px;flex:none}
@media (max-width:560px){.locator{width:96px;height:96px}}
.locator .o{fill:var(--ocean)}.locator .l{fill:var(--land);stroke:var(--landline);stroke-width:.5}
.pbar{position:relative;height:8px;border-radius:4px;background:var(--grid);margin-top:8px;min-width:90px}
.pbar .f{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:var(--s1)}
.pbar .me{position:absolute;top:-4px;width:3px;height:16px;border-radius:2px;background:var(--ink);transform:translateX(-50%)}
.pkey{display:flex;gap:16px;color:var(--muted);font-size:12px;margin:0 0 10px}
.pkey i{display:inline-block;vertical-align:middle;margin-right:6px}
@media (prefers-reduced-motion:reduce){.side,.hero-cap{transition:none}}
</style></head><body>
<header class="hero" id="hero">
<div class="hero-pin">
<div class="hero-text" id="heroText"><h1 class="hero-title">Geopolitical Risk Tracker</h1><p class="hero-sub" id="when"></p></div>
<div class="hero-globe"><canvas id="heroGlobe" role="img" aria-label="Night-time globe with lights where geopolitical events are happening, brighter where they are more severe"></canvas>
<div class="hero-cap" id="heroCap" aria-live="polite"></div></div>
<a class="hero-cue" href="#overview">Scroll to explore</a>
</div></header>
<aside class="side" id="side" aria-label="Sections and filters">
<a class="side-brand" href="#hero">Geopolitical Risk Tracker</a>
<nav id="sideNav">
<a href="#overview" data-sec="overview">Today's assessment</a>
<a href="#events" data-sec="events">Events<span class="n" id="nEvents"></span></a>
<a href="#forecasts" data-sec="forecasts">Forecasts<span class="n" id="nFc"></span></a>
<a href="#energy" data-sec="energy">Energy security</a>
<a href="#breakdown" data-sec="breakdown">Breakdown</a>
<a href="#map" data-sec="map">Explore the map</a>
</nav>
<div class="side-filters">
<label>Period<select id="fRange"><option value="7">Last 7 days</option><option value="30" selected>Last 30 days</option><option value="9999">All time</option></select></label>
<label>Region<select id="fRegion"><option value="">All regions</option></select></label>
<label>Lens<select id="fLens"><option value="">All risks</option><option value="*">Energy security</option></select></label>
</div>
<p class="side-upd" id="sideWhen"></p>
</aside>
<div class="scrim" id="scrim"></div>
<button class="menu-btn" id="menuBtn" aria-controls="side" aria-expanded="false">Sections</button>
<div class="layout">
<main class="content">
<div id="banner"></div>

<section class="sec" id="overview" aria-labelledby="h-overview"><header class="sec-head"><h2 id="h-overview">Today's assessment</h2><p>The most significant development right now, what else is moving, and how overall risk has changed day by day.</p></header>
<div class="block lead"><div class="lead-main" id="lead"></div><div class="lead-side"><h3>Also moving</h3><ul class="chg" id="moving"></ul></div></div>
<div class="stats" id="stats"></div>
<div class="grid2" style="margin-bottom:16px">
<div class="block" style="margin:0"><h2>Unusual conflict activity</h2><p class="note">GDELT conflict events in the last 7 days compared with each country's own norm.</p><ul class="chg" id="chgGdelt"></ul></div>
<div class="block" style="margin:0"><h2>Next forecast deadlines</h2><p class="note">Probability that the answer will be yes.</p><div class="pkey"><span><i class="pbar" style="width:22px;height:8px;margin:0;min-width:0;background:var(--s1)"></i>Model</span><span><i style="width:3px;height:14px;background:var(--ink);border-radius:2px"></i><span id="kMe">Analyst</span></span></div><ul class="chg glance" id="fcGlance"></ul><a class="more" href="#forecasts">All forecasts and scores</a></div>
</div>
<div class="block"><h2>Daily risk index</h2><p class="note">Sum of severity across each day's distinct events, each story counted once at its highest severity.</p><div id="trend"></div></div>
<details class="fold" id="topFold"><summary><span class="sec-h" id="topTitle">Highest-severity headlines</span></summary><div class="body"><p class="note">Severity 4–5, newest first, one headline per event, with the reason for each rating.</p><div id="top"></div></div></details>
</section>

<section class="sec" id="events" aria-labelledby="h-events"><header class="sec-head"><h2 id="h-events">Events</h2><p>Every story the tracker is following, with repeat coverage grouped so each one counts once.</p></header>
<div class="block">
<p class="note">Coverage grouped into distinct stories over the last 14 days. Select a row to see its headlines.</p>
<div id="events"></div>
<details class="inline"><summary>How status is decided</summary><p>Each event's last 3 days are compared with the 7 days before. <b>Escalating</b>: severity up at least a point (with 2+ reports) or coverage up 50% or more (with 4+ reports). <b>Cooling</b>: severity down a point or coverage halved. <b>New</b>: first reported in the last 3 days. <b>Quiet</b>: no reports in 3 days.</p></details></div>
</section>

<section class="sec" id="forecasts" aria-labelledby="h-forecasts"><header class="sec-head"><h2 id="h-forecasts">Forecasts</h2><p>Specific, dated predictions about the situations being tracked, scored once they resolve.</p></header>
<div class="block">
<p class="note">Each week the tracker's model makes specific yes/no forecasts with deadlines, set against the analyst's own. When a deadline passes the news is checked to see what happened, and both forecasters are scored with the Brier score: lower is better, 0 is perfect, and always saying 50% scores 0.25.</p>
<div class="mini" id="fcScore"></div>
<h3>Open</h3><div id="fcOpen"></div>
<h3 style="margin-top:22px">Resolved</h3><div id="fcDone"></div>
<details class="inline" style="margin-top:14px"><summary>How analyst forecasts are recorded</summary><p>Analyst probabilities are kept in <code>my_forecasts.csv</code> in the repository, one line per forecast ID, for example <code>F261022-1,35%</code>. A third value of <code>yes</code> or <code>no</code> settles an outcome by hand. Changes appear after the next daily update.</p></details></div>
</section>

<section class="sec" id="energy" aria-labelledby="h-energy"><header class="sec-head"><h2 id="h-energy">Energy security</h2><p>Risks to oil and gas routes, Russian energy, critical minerals, the Arctic and energy infrastructure.</p></header>
<div class="block">
<p class="note" id="enote">Headlines with an energy-security dimension, tagged on top of their main risk type.</p>
<h3>Chokepoint watch</h3><div class="choke" id="choke"></div>
<div class="grid2">
<div><h3>Energy items by theme</h3><p class="note">An item can carry more than one theme.</p><div id="ethemes"></div></div>
<div><h3>Daily energy risk index</h3><p class="note">Sum of severity across energy-tagged items each day.</p><div id="etrend"></div></div>
</div></div>
<details class="fold"><summary><span class="sec-h" id="eTitle">Energy headlines</span></summary><div class="body"><p class="note">Most severe first, with a note on the energy implication of each.</p><div id="elist"></div></div></details>
</section>

<section class="sec" id="breakdown" aria-labelledby="h-breakdown"><header class="sec-head"><h2 id="h-breakdown">Breakdown</h2><p>How events divide by type and region, set against GDELT's independent count of conflict events.</p></header>
<div class="grid2" style="margin-bottom:16px">
<div class="block" style="margin:0"><h2>Events by risk type</h2><p class="note">Distinct events in the selected range.</p><div id="cats"></div></div>
<div class="block" style="margin:0"><h2>Region and risk type</h2><p class="note">Distinct events; darker means more.</p><div class="tw" id="heat"></div><div class="legend" id="hl"></div></div>
</div>
<div class="block"><h2>GDELT conflict events</h2><p class="note" id="glens" style="display:none">The energy lens applies to the headline analysis only; GDELT shows all conflict events.</p>
<p class="note">Daily count of conflict-type events (threats, protests, sanctions, attacks, fighting) machine-coded by GDELT from world news and reported by at least two sources. A larger, independent sample to set against the headline analysis.</p>
<div id="gtrend"></div></div>
<div class="grid2">
<div class="block" style="margin:0"><h2>Most conflict events by country</h2><p class="note">GDELT, selected range.</p><div id="gcountries"></div></div>
<div class="block" style="margin:0"><h2>Conflict events by risk type</h2><p class="note">GDELT, selected range.</p><div id="gcats"></div></div>
</div>
</section>

<section class="sec" id="map" aria-labelledby="h-map"><header class="sec-head"><h2 id="h-map">Explore the map</h2><p>Rotate and zoom the globe to see where the most serious risks are concentrated.</p></header>
<div class="block mapdark">
<p class="note">A heat map of where serious events are happening. Each area takes the severity of the worst event near it, so many minor stories cannot add up to look like one grave one. Countries outlined in yellow have a severity 5 event.</p>
<div class="globe-wrap">
<div class="globe-stage"><div class="gbox"><canvas id="globe" role="img" aria-label="Interactive heat map globe of geopolitical risk by severity"></canvas>
<div class="gctl"><button id="gIn" aria-label="Zoom in">+</button><button id="gOut" aria-label="Zoom out">−</button><button id="gReset" class="txt" aria-label="Reset view">Reset</button></div></div>
<p class="ghint" id="ghint">Drag to rotate. Scroll or pinch to zoom. Select a country for its events.</p>
<p class="note" id="gNote" style="margin:6px 0 0"></p></div>
<div class="gside">
<h3>Show</h3><div class="seg" id="gSev" role="group" aria-label="Minimum severity"><button data-v="1" aria-pressed="true">All</button><button data-v="3" aria-pressed="false">3+</button><button data-v="4" aria-pressed="false">4+</button><button data-v="5" aria-pressed="false">5 only</button></div>
<h3>Colour shows</h3><select id="gMode" aria-label="Colour shows"><option value="sev">Highest severity nearby</option><option value="count">Volume of events</option></select>
<div class="hleg" id="gLeg"></div>
<div class="yleg"><span></span>Country with a severity 5 event</div>
<div id="gSide" style="margin-top:20px"></div>
</div></div>
</div>
</section>
<footer id="foot"></footer>
</main>
</div>
<div class="tip" id="tip"></div>
<script>

const D=/*DATA*/null;
const $=id=>document.getElementById(id), tip=$('tip');
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function showTip(e,h){tip.innerHTML=h;tip.style.display='block';const x=Math.min(e.clientX+12,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+12)+'px'}
function hideTip(){tip.style.display='none'}
const day=s=>s.slice(0,10);
const ME=(D.author&&D.author.name)?D.author.name.split(' ')[0]:'Analyst';
const dedupe=list=>{const m=new Map();list.forEach(r=>{const k=r.event_id||('a:'+r.fetched_at+r.title);const c=m.get(k);if(!c||r.severity>c.severity)m.set(k,r)});return [...m.values()]};
const themesOf=r=>(r.energy_themes||'').split(',').filter(Boolean);
Object.entries(D.energy||{}).forEach(([k,l])=>$('fLens').insertAdjacentHTML('beforeend',`<option value="${k}">Energy: ${esc(l)}</option>`));
const pills=r=>themesOf(r).map(t=>`<span class="pill">${esc((D.energy||{})[t]||t)}</span>`).join('')+(r.chokepoint?`<span class="pill">${esc(r.chokepoint)}</span>`:'');
const regions=[...new Set([...D.rows,...(D.gdelt||[])].map(r=>r.region).filter(Boolean))].sort();
regions.forEach(r=>$('fRegion').insertAdjacentHTML('beforeend',`<option>${esc(r)}</option>`));
(()=>{const a=D.author||{}, gh=location.hostname.endsWith('github.io')?`https://github.com/${location.hostname.split('.')[0]}/${location.pathname.split('/')[1]||''}`:'';
  const nEv=(D.events||[]).filter(e=>e.status!=='Quiet').length;
  $('when').textContent=`${nEv?`Tracking ${nEv} live geopolitical events`:'Tracking geopolitical events'} from the world's news, updated every morning. Last updated ${D.generated}`+(a.name?`. Built by ${a.name}`:'')+'.';
  $('kMe').textContent=ME;
  $('sideWhen').textContent=`Updated ${D.generated}`;
  $('foot').innerHTML=`<p>Sources: BBC World, Le Monde, Al Jazeera and The Guardian, with GDELT conflict data for comparison.${gh?` <a href="${esc(gh)}">Method and source code</a>.`:''}${a.name?` Designed and built by ${a.url?`<a href="${esc(a.url)}">${esc(a.name)}</a>`:esc(a.name)}.`:''}</p><p class="fine">Headline classification, event grouping and forecasts are produced with the assistance of a large language model (Anthropic's Claude) and may contain errors. Check the original reporting before relying on them.</p>`;})();
if(D.run&&D.run.error)$('banner').innerHTML=`<div class="banner" style="border-left-color:var(--crit)"><b>News analysis failed on the last run</b> (${esc(new Date(D.run.started_at).toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}))}). ${esc(D.run.error)} The GDELT section is unaffected.</div>`;
else if(D.demo)$('banner').innerHTML='<div class="banner"><b>Demo data.</b> These rows are synthetic placeholders, not real news. Run <code>python agent.py</code> with an API key to replace them.</div>';

function render(){
  const days=+$('fRange').value, reg=$('fRegion').value;
  const cutoff=new Date(Date.now()-days*864e5).toISOString();
  const lens=$('fLens').value;
  const inLens=r=>!lens||(lens==='*'?themesOf(r).length>0:themesOf(r).includes(lens));
  const base=D.rows.filter(r=>r.fetched_at>=cutoff&&(!reg||r.region===reg));
  const all=base.filter(inLens);
  const geoItems=all.filter(r=>r.category!=='not_geopolitical');
  const geo=dedupe(geoItems);
  $('glens').style.display=lens?'':'none';
  const hi=geo.filter(r=>r.severity>=4).length;
  const byReg={};geo.forEach(r=>byReg[r.region]=(byReg[r.region]||0)+r.severity);
  const topReg=Object.entries(byReg).sort((a,b)=>b[1]-a[1])[0];
  $('stats').innerHTML=[[all.length.toLocaleString(),'headlines read'],[geo.length.toLocaleString(),'distinct events'],[hi,'rated severity 4 or 5'],[topReg?topReg[0]:'–','carries the most risk']]
   .map(([v,k])=>`<div><b>${esc(v)}</b><span>${k}</span></div>`).join('');
  trend(geoItems,Math.min(days,60)); cats(geo); heat(geo); topList(geo);
  lead(reg,geo); changing(reg); fcRender(); eventsRender(reg);
  energyRender(base,lens,Math.min(days,60));
  gdeltRender(days,reg);
  if(G.ready)globeUpdate();
}

const ST={Escalating:['▲','up'],New:['●','new'],Steady:['–',''],Cooling:['▼',''],Quiet:['○','']};
const stPill=s=>`<span class="st ${ST[s][1]}">${ST[s][0]} ${s}</span>`;
const fmtDay=d=>new Date(d+'T12:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short'});
const pct=p=>p==null?'–':Math.round(p*100)+'%';
const pbar=(p,me)=>`<div class="pbar" role="img" aria-label="Model ${pct(p)}${me!=null?`, ${ME} `+pct(me):''}"><span class="f" style="width:${Math.round(p*100)}%"></span>${me!=null?`<span class="me" style="left:${Math.round(me*100)}%"></span>`:''}</div>`;

// Most significant = most severe first; status and coverage only break ties between equally severe events.
const evScore=e=>e.recent_severity*10+({Escalating:3,New:2,Steady:1.5,Cooling:0.5,Quiet:0}[e.status])+Math.min(e.recent_reports,12)/12;
const plural=(n,w)=>`${n} ${w}${n==1?'':'s'}`;

function lead(reg,geo){
  const ev=(D.events||[]).filter(e=>(!reg||e.region===reg)&&e.status!=='Quiet').sort((a,b)=>evScore(b)-evScore(a));
  const L=ev[0];
  if(!L){
    const h=[...geo].sort((a,b)=>b.severity-a.severity)[0];
    $('lead').innerHTML=h?`<div class="lead-meta"><span>${esc(h.country)}</span></div><h2 class="lead-h">${esc(h.title)}</h2><p class="lead-sum">${esc(h.reason||'')}</p>`
      :'<h2 class="lead-h">No reports yet</h2><p class="lead-sum">The first assessment appears after the next daily run.</p>';
    $('moving').innerHTML='<li><span class="d">Events appear once headlines have been grouped.</span></li>';return;
  }
  const hl=L.headlines.slice(0,3);
  G.leadEv=L;
  $('lead').innerHTML=`<div class="lead-top"><div><div class="lead-meta">${stPill(L.status)}<span>${esc(L.place||L.country)}</span></div>
    <h2 class="lead-h">${esc(L.name)}</h2></div><svg class="locator" id="locator" viewBox="0 0 132 132" role="img" aria-label="Location of ${esc(L.place||L.country)}"></svg></div>
    <p class="lead-sum">${plural(L.recent_reports,'report')} in the last three days and ${L.reports} in total, from ${plural(L.sources,'outlet')}. Highest severity recently: ${L.recent_severity} out of 5. First reported ${fmtDay(L.first_seen)}.</p>
    <ul class="lead-hl">${hl.map(h=>`<li>${h.link?`<a href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.title)}</a>`:esc(h.title)}<span class="src">${esc(h.source)}, ${fmtDay(h.day)}</span></li>`).join('')}</ul>`;
  if(G.ready)drawLocator();
  const mv=ev.slice(1).filter(e=>e.status==='Escalating'||e.status==='New'||(e.status==='Cooling'&&e.max_severity>=3)).slice(0,6);
  $('moving').innerHTML=mv.map(e=>`<li><span class="ic" style="color:${e.status==='Escalating'?'var(--crit)':'var(--ink2)'}" aria-hidden="true">${ST[e.status][0]}</span><div><div class="t">${esc(e.name)}</div><div class="d">${e.status} in ${esc(e.country)}, ${plural(e.recent_reports,'report')} in 3 days</div></div></li>`).join('')
    ||'<li><span class="d">Nothing else is moving sharply.</span></li>';
}

function changing(reg){
  const c=D.changes||{};
  if(!c.ready){$('chgGdelt').innerHTML=`<li><span class="d">Building a baseline: this needs 21 days of GDELT data and has ${7+(c.baseline_days||0)}.</span></li>`;return}
  const r=(c.rising||[]).filter(x=>!reg||x.region===reg).slice(0,4), f=(c.falling||[]).filter(x=>!reg||x.region===reg).slice(0,2);
  const g=(x,up)=>`<li><span class="ic" style="color:${up?'var(--crit)':'var(--ink2)'}" aria-hidden="true">${up?'▲':'▼'}</span><div style="flex:1"><div class="t">${esc(x.country)}</div><div class="d">${x.recent_per_day} events a day against a usual ${x.baseline_per_day}${x.driver?', mostly '+esc((D.labels[x.driver]||x.driver).toLowerCase()):''}</div></div><span class="pct">${x.ratio>=1?x.ratio.toFixed(1)+'×':'−'+Math.round((1-x.ratio)*100)+'%'}</span></li>`;
  $('chgGdelt').innerHTML=(r.map(x=>g(x,1)).join('')+f.map(x=>g(x,0)).join(''))||'<li><span class="d">Nothing unusual in the last 7 days.</span></li>';
}

function fcRender(){
  const F=(D.fc||{}).forecasts||[], S=(D.fc||{}).score||{};
  const tile=(k,v,sub)=>`<div class="cp"><div class="k">${k}</div><div class="n">${v}</div><div class="k">${sub}</div></div>`;
  $('fcScore').innerHTML=tile('Open',S.open||0,'awaiting their deadline')+tile('Resolved',S.resolved||0,'scored so far')
    +tile("Model's Brier score",S.ai==null?'–':S.ai.toFixed(3),S.resolved?`over ${plural(S.resolved,'forecast')}`:'none resolved yet')
    +tile(`${ME}'s Brier score`,S.me==null?'–':S.me.toFixed(3),S.mine_count?`model scored ${S.ai_on_mine.toFixed(3)} on the same ${S.mine_count}`:'none recorded yet');
  const open=F.filter(f=>f.status==='open').sort((a,b)=>a.deadline<b.deadline?-1:1), done=F.filter(f=>f.status!=='open');
  $('nFc').textContent=open.length||'';
  $('fcGlance').innerHTML=open.slice(0,3).map(f=>`<li><div><p class="fq">${esc(f.question)}</p><div class="d">By ${fmtDay(f.deadline)}</div>${pbar(f.probability,f.my_probability)}</div><div class="big-pct">${pct(f.probability)}<small>Model${f.my_probability!=null?`, ${ME} ${pct(f.my_probability)}`:''}</small></div></li>`).join('')
    ||'<li><span class="d">The first forecasts are made on the next daily run.</span></li>';
  $('fcOpen').innerHTML=open.length?'<div class="tw"><table class="list"><tr><th>Question</th><th>Deadline</th><th>Model</th><th>${ME}</th></tr>'+open.map(f=>
    `<tr><td class="q"><p class="fq">${esc(f.question)}</p><details class="inline"><summary>Criteria and reasoning</summary><p><b>Yes if:</b> ${esc(f.criteria)}</p><p><b>Reasoning:</b> ${esc(f.rationale)}</p><p>ID for my_forecasts.csv: <code>${esc(f.id)}</code></p></details></td><td style="white-space:nowrap">${fmtDay(f.deadline)}</td><td class="pct" style="min-width:110px">${pct(f.probability)}${pbar(f.probability,f.my_probability)}</td><td class="pct">${pct(f.my_probability)}</td></tr>`).join('')+'</table></div>'
    :'<p class="note">The first forecasts are made on the next daily run.</p>';
  $('fcDone').innerHTML=done.length?'<div class="tw"><table class="list"><tr><th>Question</th><th>Outcome</th><th>Model</th><th>${ME}</th></tr>'+done.map(f=>
    `<tr><td class="q">${esc(f.question)}${f.resolution_note?`<div class="sub">${esc(f.resolution_note)}</div>`:''}</td><td><b>${f.status==='unresolvable'?'Unresolved':f.outcome?'Yes':'No'}</b></td><td class="pct">${pct(f.probability)}${f.brier_ai!=null?`<div class="sub">Brier ${f.brier_ai.toFixed(2)}</div>`:''}</td><td class="pct">${pct(f.my_probability)}${f.brier_me!=null?`<div class="sub">Brier ${f.brier_me.toFixed(2)}</div>`:''}</td></tr>`).join('')+'</table></div>'
    :'<p class="note">None yet. Forecasts resolve 2 to 8 weeks after they are made.</p>';
}

function spark(d){const W=84,H=22,m=Math.max(1,...d),bw=W/d.length;return `<svg class="spark" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">${d.map((v,i)=>v?`<rect x="${i*bw+0.5}" y="${H-Math.max(2,H*v/m)}" width="${bw-1.5}" height="${Math.max(2,H*v/m)}" rx="1" fill="var(--s1)"/>`:`<rect x="${i*bw+0.5}" y="${H-1}" width="${bw-1.5}" height="1" fill="var(--grid)"/>`).join('')}</svg>`}

let showAllEvents=false;
function eventsRender(reg){
  const all=(D.events||[]).filter(e=>!reg||e.region===reg);
  $('nEvents').textContent=all.filter(e=>e.status!=='Quiet').length||'';
  const ev=showAllEvents?all:all.slice(0,12);
  $('events').innerHTML=ev.length?'<div class="tw"><table class="list"><tr><th>Status</th><th>Event</th><th>Reports</th><th>Max severity</th><th>Last 14 days</th></tr>'+ev.map((e,i)=>
    `<tr class="evrow" data-i="${i}" tabindex="0" aria-expanded="false"><td>${stPill(e.status)}</td><td class="q"><b>${esc(e.name)}</b><span class="caret" aria-hidden="true">▾</span><div class="sub">${esc(e.country)}, ${plural(e.sources,'outlet')}, since ${fmtDay(e.first_seen)}</div></td><td class="pct">${e.reports}<div class="sub" style="font-weight:400">${e.recent_reports} in 3 days</div></td><td class="pct" style="color:${e.max_severity>=5?'var(--crit)':'var(--ink)'}">${e.max_severity>=5?'▲ ':''}${e.max_severity}</td><td>${spark(e.daily)}</td></tr>
     <tr class="evd" id="evd${i}" hidden><td></td><td colspan="4"><ul>${e.headlines.map(h=>`<li>${h.link?`<a href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.title)}</a>`:esc(h.title)} <span class="sub" style="display:inline">${esc(h.source)}, ${fmtDay(h.day)}</span></li>`).join('')}</ul></td></tr>`).join('')+'</table></div>'
      +(all.length>12?`<button class="more" id="evAll">${showAllEvents?'Show the top 12 only':`Show all ${all.length} events`}</button>`:'')
    :'<p class="note">Events appear here after the next daily run groups the headlines.</p>';
  $('events').querySelectorAll('.evrow').forEach(r=>{const t=()=>{const d=$('evd'+r.dataset.i);d.hidden=!d.hidden;r.setAttribute('aria-expanded',String(!d.hidden))};
    r.onclick=t;r.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();t()}}});
  if($('evAll'))$('evAll').onclick=()=>{showAllEvents=!showAllEvents;eventsRender(reg)};
}

function energyRender(base,lens,n){
  const geoAll=base.filter(r=>r.category!=='not_geopolitical');
  const untagged=base.filter(r=>r.energy_themes==null).length;
  let e=base.filter(r=>themesOf(r).length);
  if(lens&&lens!=='*')e=e.filter(r=>themesOf(r).includes(lens));
  const share=geoAll.length?Math.round(100*geoAll.filter(r=>themesOf(r).length).length/geoAll.length):0;
  $('enote').textContent=`Headlines with an energy-security dimension, tagged on top of their main risk type. ${share}% of geopolitical items in this range have an energy angle.`+(untagged?` ${untagged} older items are still waiting to be tagged.`:'');
  // chokepoints
  $('choke').innerHTML=(D.chokepoints||[]).map(c=>{
    const items=e.filter(r=>r.chokepoint===c), mx=Math.max(0,...items.map(r=>r.severity));
    const latest=items[0];
    return `<div class="cp"><div class="k">${esc(c)}</div><div class="n">${items.length}</div>
      <div class="k" style="margin-bottom:4px">${items.length?`items, highest severity <b style="color:${mx>=5?'var(--crit)':'var(--ink)'}">${mx>=5?'▲ ':''}${mx}</b>`:'no items in range'}</div>
      ${latest?`<div class="h">${latest.link?`<a href="${esc(latest.link)}" target="_blank" rel="noopener">${esc(latest.title)}</a>`:esc(latest.title)}</div>`:''}</div>`}).join('');
  // themes
  const byT=Object.keys(D.energy||{}).map(k=>[D.energy[k],e.filter(r=>themesOf(r).includes(k)).length]).filter(d=>!(lens&&lens!=='*')||d[1]).sort((a,b)=>b[1]-a[1]);
  barChart('ethemes',byT,'Energy items by theme',180);
  // trend
  const ds=span(n,firstDay);
  lineChart('etrend',ds,ds.map(d=>e.filter(r=>day(r.fetched_at)===d).reduce((a,r)=>a+r.severity,0)),(d,v)=>`Energy risk index ${v}, ${plural(e.filter(r=>day(r.fetched_at)===d).length,'item')}`,'Daily energy risk index line chart',520);
  // list
  const t=[...e].sort((a,b)=>b.severity-a.severity||(b.fetched_at>a.fetched_at?1:-1)).slice(0,30);
  $('eTitle').textContent=`Energy headlines (${t.length})`;
  $('elist').innerHTML=t.length?'<div class="tw"><table class="list"><tr><th>Severity</th><th>Headline</th><th>Where</th><th>Source</th></tr>'+t.map(r=>
   `<tr><td class="sev" style="color:${r.severity>=5?'var(--crit)':'var(--ink)'}">${r.severity>=5?'▲ ':''}${r.severity}</td>
    <td class="q">${r.link?`<a href="${esc(r.link)}" target="_blank" rel="noopener">${esc(r.title)}</a>`:esc(r.title)}${r.energy_note&&!r.demo?`<div class="sub">${esc(r.energy_note)}</div>`:''}<div>${pills(r)}</div></td>
    <td>${esc(r.country)}</td><td>${esc(r.source)}</td></tr>`).join('')+'</table></div>':'<p class="note">No energy-tagged items in this range.</p>';
}

function gdeltRender(days,reg){
  const n=Math.min(days,60);
  const cutoff=new Date(Date.now()-n*864e5).toISOString().slice(0,10);
  const g=(D.gdelt||[]).filter(r=>r.day>=cutoff&&(!reg||r.region===reg));
  if(!g.length){['gtrend','gcountries','gcats'].forEach(id=>$(id).innerHTML='<p class="note">No GDELT data yet. It is added on the next daily run.</p>');return}
  const ds=[];for(let i=n;i>=1;i--)ds.push(new Date(Date.now()-i*864e5).toISOString().slice(0,10));
  const byDay={};g.forEach(r=>byDay[r.day]=(byDay[r.day]||0)+r.events);
  const loaded=new Set(g.map(r=>r.day));
  lineChart('gtrend',ds,ds.map(d=>loaded.has(d)?byDay[d]||0:null),(d,v)=>`${v==null?'Not loaded':v.toLocaleString()+' events'}`,'GDELT daily conflict events line chart');
  const byC={};g.forEach(r=>byC[r.country]=(byC[r.country]||0)+r.events);
  barChart('gcountries',Object.entries(byC).sort((a,b)=>b[1]-a[1]).slice(0,10),'Top countries by GDELT conflict events');
  const byK={};g.forEach(r=>byK[r.category]=(byK[r.category]||0)+r.events);
  barChart('gcats',Object.entries(byK).sort((a,b)=>b[1]-a[1]).map(([k,v])=>[D.labels[k]||k,v]),'GDELT events by risk type');
}

function lineChart(id,ds,v,tipText,label,W=1000){
  const H=W<700?260:220,P={l:48,r:12,t:12,b:26};
  const vals=v.filter(x=>x!=null),max=Math.max(5,...vals);
  const raw=max/4,mag=Math.pow(10,Math.floor(Math.log10(raw))),stp=[1,2,5,10].map(m=>m*mag).find(s=>s>=raw),nice=stp*4;
  const x=i=>P.l+(ds.length<2?0:i*(W-P.l-P.r)/(ds.length-1)), y=t=>P.t+(H-P.t-P.b)*(1-t/nice);
  let g='';for(let k=0;k<=4;k++){const t=nice*k/4;g+=`<line x1="${P.l}" x2="${W-P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--${k?'grid':'axis'})"/><text x="${P.l-6}" y="${y(t)+4}" text-anchor="end" style="font-variant-numeric:tabular-nums">${t>=1000?(t/1000)+'k':t}</text>`}
  const step=Math.ceil(ds.length/(W<700?4:8));ds.forEach((d,i)=>{if((i%step===0&&ds.length-1-i>=step/2)||i===ds.length-1)g+=`<text x="${x(i)}" y="${H-6}" text-anchor="${i===ds.length-1?'end':'middle'}">${new Date(d).toLocaleDateString('en-GB',{day:'numeric',month:'short'})}</text>`});
  let path='',pen=false;v.forEach((t,i)=>{if(t==null){pen=false;return}path+=(pen?'L':'M')+x(i)+','+y(t);pen=true});
  $(id).innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">${g}
   <path d="${path}" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linejoin="round"/>
   <line class="xh" y1="${P.t}" y2="${H-P.b}" stroke="var(--axis)" style="display:none"/><circle class="dot" r="4.5" fill="var(--s1)" stroke="var(--surface)" stroke-width="2" style="display:none"/>
   <rect x="${P.l}" y="0" width="${W-P.l-P.r}" height="${H}" fill="transparent" class="hit"/></svg>`;
  const svg=$(id).querySelector('svg'),xh=svg.querySelector('.xh'),dot=svg.querySelector('.dot'),hit=svg.querySelector('.hit');
  hit.onmousemove=e=>{const b=svg.getBoundingClientRect(),px=(e.clientX-b.left)*W/b.width;
    const i=Math.max(0,Math.min(ds.length-1,Math.round((px-P.l)/((W-P.l-P.r)/Math.max(1,ds.length-1)))));
    xh.setAttribute('x1',x(i));xh.setAttribute('x2',x(i));xh.style.display='';
    if(v[i]!=null){dot.setAttribute('cx',x(i));dot.setAttribute('cy',y(v[i]));dot.style.display=''}else dot.style.display='none';
    showTip(e,`<b>${new Date(ds[i]).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'})}</b><br>${tipText(ds[i],v[i])}`)};
  hit.onmouseleave=()=>{hideTip();xh.style.display='none';dot.style.display='none'};
}

function barChart(id,c,label,L=150){
  const max=Math.max(1,...c.map(d=>d[1])),W=500,row=26,H=Math.max(row,c.length*row);
  let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">`;
  c.forEach(([k,n],i)=>{const w=Math.max(n?3:0,(W-L-56)*n/max),yy=i*row;
    s+=`<g class="b" data-t="${esc(k)}: ${n.toLocaleString()}"><rect x="0" y="${yy}" width="${W}" height="${row}" fill="transparent"/>
    <text x="${L-8}" y="${yy+17}" text-anchor="end" style="fill:var(--ink2)">${esc(k)}</text>
    ${n?`<path d="M${L},${yy+5}h${Math.max(0,w-4)}a4,4 0 0 1 4,4v8a4,4 0 0 1 -4,4h-${Math.max(0,w-4)}z" fill="var(--s1)"/>`:''}
    <text x="${L+w+6}" y="${yy+17}" style="fill:var(--ink2);font-variant-numeric:tabular-nums">${n.toLocaleString()}</text></g>`});
  $(id).innerHTML=s+'</svg>';
  $(id).querySelectorAll('.b').forEach(g=>{g.onmousemove=e=>showTip(e,esc(g.dataset.t));g.onmouseleave=hideTip});
}

// Days to plot: the last n days, but starting no earlier than the first day with data.
function span(n,first){const ds=[];for(let i=n-1;i>=0;i--)ds.push(new Date(Date.now()-i*864e5).toISOString().slice(0,10));
  const k=first?ds.findIndex(d=>d>=first):0;return k>0?ds.slice(Math.min(k,ds.length-2)):ds}
const firstDay=D.rows.length?day(D.rows[D.rows.length-1].fetched_at):null;

function trend(geo,n){
  const ds=span(n,firstDay);
  const v=ds.map(d=>dedupe(geo.filter(r=>day(r.fetched_at)===d)).reduce((a,r)=>a+r.severity,0));
  lineChart('trend',ds,v,(d,x)=>`Risk index ${x}, ${plural(dedupe(geo.filter(r=>day(r.fetched_at)===d)).length,'event')}`,'Daily risk index line chart');
}

function cats(geo){
  const c=Object.keys(D.labels).map(k=>[k,geo.filter(r=>r.category===k).length]).sort((a,b)=>b[1]-a[1]);
  const max=Math.max(1,...c.map(d=>d[1])),W=500,row=26,L=140,H=c.length*row;
  let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Events by risk type bar chart">`;
  c.forEach(([k,n],i)=>{const w=Math.max(n?3:0,(W-L-40)*n/max),yy=i*row;
    s+=`<g class="b" data-t="${esc(D.labels[k])}: ${n}"><rect x="0" y="${yy}" width="${W}" height="${row}" fill="transparent"/>
    <text x="${L-8}" y="${yy+17}" text-anchor="end" style="fill:var(--ink2)">${esc(D.labels[k])}</text>
    <path d="M${L},${yy+5}h${Math.max(0,w-4)}a4,4 0 0 1 4,4v8a4,4 0 0 1 -4,4h-${Math.max(0,w-4)}z" fill="var(--s1)"/>
    <text x="${L+w+6}" y="${yy+17}" style="fill:var(--ink2);font-variant-numeric:tabular-nums">${n}</text></g>`});
  $('cats').innerHTML=s+'</svg>';
  $('cats').querySelectorAll('.b').forEach(g=>{g.onmousemove=e=>showTip(e,esc(g.dataset.t));g.onmouseleave=hideTip});
}

function heat(geo){
  const regs=[...new Set(geo.map(r=>r.region))].sort(), ks=Object.keys(D.labels);
  const cnt=(r,k)=>geo.filter(x=>x.region===r&&x.category===k).length;
  const max=Math.max(1,...regs.flatMap(r=>ks.map(k=>cnt(r,k))));
  const shade=n=>n?`var(--q${Math.min(7,1+Math.floor(6*n/max))})`:'transparent';
  let h='<table class="heat"><tr><th></th>'+ks.map(k=>`<th class="c">${esc(D.labels[k])}</th>`).join('')+'</tr>';
  regs.forEach(r=>{h+=`<tr><th>${esc(r)}</th>`+ks.map(k=>{const n=cnt(r,k),dark=n/max>0.55;
    return `<td title="${esc(r)}, ${esc(D.labels[k])}: ${n}" style="background:${shade(n)};${n?'':'border:1px solid var(--grid);'}${dark?'color:var(--hiink)':''}">${n||''}</td>`}).join('')+'</tr>'});
  $('heat').innerHTML=regs.length?h+'</table>':'<p class="note">No data in this range.</p>';
  $('hl').innerHTML='Fewer '+[1,2,3,4,5,6,7].map(i=>`<span style="background:var(--q${i})"></span>`).join('')+' More';
}

function topList(geo){
  const t=geo.filter(r=>r.severity>=4).slice(0,20);
  $('topTitle').textContent=`Highest-severity headlines (${t.length})`;
  $('top').innerHTML=t.length?'<div class="tw"><table class="list"><tr><th>Severity</th><th>Headline</th><th>Where</th><th>Type</th></tr>'+t.map(r=>
   `<tr><td class="sev" style="color:${r.severity>=5?'var(--crit)':'var(--ink)'}">${r.severity>=5?'▲ ':''}${r.severity}</td>
    <td class="q">${r.link?`<a href="${esc(r.link)}" target="_blank" rel="noopener">${esc(r.title)}</a>`:esc(r.title)}<div class="sub">${esc(r.source)}, ${fmtDay(day(r.fetched_at))}</div>${r.reason&&!r.demo?`<div class="sub">${esc(r.reason)}</div>`:''}${themesOf(r).length?`<div>${pills(r)}</div>`:''}</td>
    <td>${esc(r.country)}</td><td>${esc(D.labels[r.category])}</td></tr>`).join('')+'</table></div>':'<p class="note">None in this range.</p>';
}

// ---------------------------------------------------------------- globe
const LIBS=['https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js','https://cdn.jsdelivr.net/npm/topojson-client@3.1.0/dist/topojson-client.min.js'];
const ATLAS='https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-110m.json';
const ALIAS={'United States':'United States of America','USA':'United States of America','US':'United States of America','UK':'United Kingdom',
  'DR Congo':'Dem. Rep. Congo','Democratic Republic of the Congo':'Dem. Rep. Congo','Republic of the Congo':'Congo','Bosnia and Herzegovina':'Bosnia and Herz.',
  'Central African Republic':'Central African Rep.','South Sudan':'S. Sudan','North Macedonia':'Macedonia','Eswatini':'eSwatini','Dominican Republic':'Dominican Rep.',
  'Czech Republic':'Czechia','Ivory Coast':"Côte d'Ivoire","Cote d'Ivoire":"Côte d'Ivoire",'Gaza':'Palestine','Gaza Strip':'Palestine','West Bank':'Palestine',
  'Palestinian Territories':'Palestine','Equatorial Guinea':'Eq. Guinea','Western Sahara':'W. Sahara','Solomon Islands':'Solomon Is.','Türkiye':'Turkey'};
const SMALL={'Singapore':[103.8,1.35],'Bahrain':[50.55,26.05],'Malta':[14.4,35.9],'Hong Kong':[114.2,22.3],'Maldives':[73.5,4.2],'Vatican City':[12.45,41.9],
  'Monaco':[7.42,43.74],'Mauritius':[57.55,-20.3],'Barbados':[-59.55,13.15],'Andorra':[1.6,42.5],'Liechtenstein':[9.55,47.15],'Luxembourg':[6.13,49.8]};
const SR=[0,3.5,5,7,9.5,12.5];                       // marker radius by severity
const SHADE=[0,6,12,24,38,54];                       // % of severity colour mixed into a country's fill
const G={ready:false,loading:false,minSev:1,shade:'sev',sel:null,rot:[-40,-25],k:1};
const sevC=s=>`var(--sv${Math.max(1,Math.min(5,s||1))})`;

function loadScript(u){return new Promise((ok,no)=>{const s=document.createElement('script');s.src=u;s.onload=ok;s.onerror=()=>no(new Error(u));document.head.appendChild(s)})}
async function globeOpen(){
  if(G.ready||G.loading)return; G.loading=true;
  $('ghint').textContent='Loading the globe…';
  try{for(const u of LIBS)await loadScript(u);
    const world=await (await fetch(ATLAS)).json();
    G.countries=topojson.feature(world,world.objects.countries).features.filter(f=>f.properties.name!=='Antarctica');
    G.byName=new Map(G.countries.map(f=>[f.properties.name,f]));
    G.centroid=new Map(G.countries.map(f=>[f.properties.name,d3.geoCentroid(f)]));
    globeBuild(); G.ready=true; globeUpdate(); heroBuild(); drawLocator();
    $('ghint').textContent='Drag to rotate. Scroll or pinch to zoom. Select a country for its events.';
  }catch(e){$('ghint').textContent='The globe could not load. Check your connection and refresh the page.';G.loading=false;
    $('heroGlobe').outerHTML='<p class="hero-fallback">The globe needs an internet connection to load.</p>'}
}
const mapName=c=>ALIAS[c]||c;
function eventPoint(e){
  if(e.lat!=null&&e.lon!=null)return {pt:[e.lon,e.lat],exact:true};
  const n=mapName(e.country);
  if(G.centroid.has(n))return {pt:G.centroid.get(n),exact:false};
  if(SMALL[e.country])return {pt:SMALL[e.country],exact:false};
  return null;
}
function globeData(){
  const days=+$('fRange').value, reg=$('fRegion').value, lens=$('fLens').value;
  const cutoff=new Date(Date.now()-days*864e5).toISOString().slice(0,10);
  let themes=null;
  if(lens){themes=new Map();D.rows.forEach(r=>{if(r.event_id&&themesOf(r).length){const s=themes.get(r.event_id)||new Set();themesOf(r).forEach(t=>s.add(t));themes.set(r.event_id,s)}})}
  const ev=(D.events||[]).filter(e=>e.last_seen>=cutoff&&(!reg||e.region===reg)&&(!themes||(themes.has(e.id)&&(lens==='*'||themes.get(e.id).has(lens)))));
  const placed=[],unplaced=[];const seen=new Map();
  ev.forEach(e=>{const p=eventPoint(e);if(!p){unplaced.push(e);return}
    const key=p.pt.map(v=>Math.round(v*2)/2).join(','), k=seen.get(key)||0; seen.set(key,k+1);
    const a=k*2.4, r=k?0.55*Math.sqrt(k):0;                     // spread markers that share a spot
    placed.push({...e,pt:[p.pt[0]+r*Math.cos(a),p.pt[1]+r*Math.sin(a)],exact:p.exact})});
  return {all:ev,placed,unplaced};
}

// ---- heat-map globe, drawn on canvas from a 0.5-degree texture
const TW=720,TH=360,OCEAN=[133,160,194];
const HEAT_STOPS=['#fff4ee','#fde0d2','#fcbba1','#fc9272','#fb6a4a','#ef3b2c','#cb181d','#99000d','#5c0009'];
let HLUT=null;
function heatLUT(){if(HLUT)return HLUT;const f=d3.interpolateRgbBasis(HEAT_STOPS);HLUT=[];for(let i=0;i<256;i++){const c=d3.rgb(f(i/255));HLUT.push([c.r,c.g,c.b])}return HLUT}
function mulberry32(a){return()=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}

function buildLandRaster(){
  // paint each country in its own colour on a flat map, then read back which country each cell belongs to
  const c=document.createElement('canvas');c.width=TW;c.height=TH;const x=c.getContext('2d',{willReadFrequently:true});
  const pth=d3.geoPath(d3.geoEquirectangular().translate([TW/2,TH/2]).scale(TW/(2*Math.PI)),x);
  G.countries.forEach((f,i)=>{const id=i+1;x.fillStyle=`rgb(${id>>8},${id&255},0)`;x.beginPath();pth(f);x.fill()});
  const d=x.getImageData(0,0,TW,TH).data;G.landId=new Uint16Array(TW*TH);
  for(let k=0;k<TW*TH;k++)if(d[k*4+3]>127){const id=(d[k*4]<<8)|d[k*4+1];G.landId[k]=(id>=1&&id<=G.countries.length)?id:65535}
  // soft value noise gives the map a textured, raster look
  const rnd=mulberry32(11),GW=TW/8+2,GH=TH/8+2,g=Array.from({length:GW*GH},rnd);G.noise=new Float32Array(TW*TH);
  for(let y=0;y<TH;y++)for(let xx=0;xx<TW;xx++){const gx=xx/8,gy=y/8,x0=gx|0,y0=gy|0,fx=gx-x0,fy=gy-y0;
    const v=(g[y0*GW+x0]*(1-fx)+g[y0*GW+x0+1]*fx)*(1-fy)+(g[(y0+1)*GW+x0]*(1-fx)+g[(y0+1)*GW+x0+1]*fx)*fy;
    G.noise[y*TW+xx]=0.7*v+0.3*rnd()}
}

function buildHeat(){
  const heat=new Float32Array(TW*TH),vol=G.mode==='count';
  G.events.forEach(e=>{const s=e.max_severity||1,sig=1.6+0.55*s,R=Math.ceil(6*sig);
    const cx=Math.round((e.pt[0]+180)*2),cy=Math.round((90-e.pt[1])*2);
    for(let dy=-R;dy<=R;dy++){const y=cy+dy;if(y<0||y>=TH)continue;
      const lat=90-(y+.5)/2,cl=Math.max(.15,Math.cos(lat*Math.PI/180)),dl=lat-e.pt[1],Rx=Math.min(TW/2,Math.ceil(R/cl));
      for(let dx=-Rx;dx<=Rx;dx++){const x=((cx+dx)%TW+TW)%TW,lon=(x+.5)/2-180,dw=((lon-e.pt[0]+540)%360)-180;
        const k=Math.exp(-((dw*cl)**2+dl*dl)/(2*sig*sig));if(k<0.01)continue;const i=y*TW+x;
        if(vol)heat[i]+=k;else{const v=s*k;if(v>heat[i])heat[i]=v}}}});   // severity: the worst event nearby wins, never a sum
  if(vol){let mx=0;for(const v of heat)if(v>mx)mx=v;const q=Math.max(1,mx*0.6);for(let i=0;i<heat.length;i++)heat[i]=Math.min(5,5*heat[i]/q)}
  const lut=heatLUT(),tex=new Uint8ClampedArray(TW*TH*3);
  for(let i=0;i<TW*TH;i++){let c;
    if(G.landId[i]){const v=Math.max(0,Math.min(1,(heat[i]/5)*(0.86+0.28*G.noise[i])+0.04*(G.noise[i]-0.5)));c=lut[Math.round(v*255)]}
    else{const n=0.95+0.08*G.noise[i];c=[OCEAN[0]*n,OCEAN[1]*n,OCEAN[2]*n]}
    tex[i*3]=c[0];tex[i*3+1]=c[1];tex[i*3+2]=c[2]}
  G.tex=tex;
}

function globeBuild(){
  const cv=$('globe');G.proj=d3.geoOrthographic().clipAngle(90).precision(.5);G.mode='sev';
  buildLandRaster();
  const sens=0.25;let last={x:0,y:0,k:1};
  G.zoom=d3.zoom().scaleExtent([1,8]).on('zoom',ev=>{const t=ev.transform;
    if(Math.abs(t.k-last.k)>1e-6)G.k=t.k;
    else if(ev.sourceEvent){G.rot[0]+=(t.x-last.x)*sens/G.k;G.rot[1]=Math.max(-85,Math.min(85,G.rot[1]-(t.y-last.y)*sens/G.k))}
    last={x:t.x,y:t.y,k:t.k};globeDraw(false)});
  d3.select(cv).call(G.zoom).on('dblclick.zoom',null);
  cv.addEventListener('mousemove',ev=>{const f=countryAt(ev);
    if(f){const c=G.byCountry.get(f.properties.name);showTip(ev,`<b>${esc(f.properties.name)}</b><br>${c?`${plural(c.n,'event')}, highest severity ${c.max}`:'No events in this view'}`)}else hideTip();
    if(f!==G.hoverC){G.hoverC=f;globeDraw(true)}});
  cv.addEventListener('mouseleave',()=>{hideTip();if(G.hoverC){G.hoverC=null;globeDraw(true)}});
  cv.addEventListener('click',ev=>{const f=countryAt(ev);G.sel=null;G.selCountry=f?f.properties.name:null;globeDraw(true);globeSide()});
  $('gIn').onclick=()=>d3.select(cv).transition().duration(250).call(G.zoom.scaleBy,1.6);
  $('gOut').onclick=()=>d3.select(cv).transition().duration(250).call(G.zoom.scaleBy,1/1.6);
  $('gReset').onclick=()=>{G.sel=null;G.selCountry=null;d3.select(cv).call(G.zoom.transform,d3.zoomIdentity);last={x:0,y:0,k:1};G.k=1;flyTo(G.home);globeSide()};
  document.querySelectorAll('#gSev button').forEach(b=>b.onclick=()=>{G.minSev=+b.dataset.v;document.querySelectorAll('#gSev button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));globeUpdate()});
  $('gMode').onchange=()=>{G.mode=$('gMode').value;globeUpdate()};
  window.addEventListener('resize',()=>globeDraw(true));
}

function countryAt(ev){
  const cv=$('globe'),r=cv.getBoundingClientRect(),k=cv.width/r.width;
  const p=G.proj.invert([(ev.clientX-r.left)*k,(ev.clientY-r.top)*k]);
  if(!p||d3.geoDistance(p,[-G.rot[0],-G.rot[1]])>Math.PI/2)return null;
  const id=G.landId[Math.min(TH-1,Math.floor((90-p[1])*2))*TW+Math.min(TW-1,Math.floor((p[0]+180)*2))];
  return id&&id!==65535?G.countries[id-1]:null;
}

function globeUpdate(){
  const {all,placed,unplaced}=globeData();
  G.events=placed.filter(e=>e.max_severity>=G.minSev);
  G.byCountry=new Map();
  G.events.forEach(e=>{const n=mapName(e.country);if(!G.byName.has(n))return;const c=G.byCountry.get(n)||{n:0,max:0};c.n++;c.max=Math.max(c.max,e.max_severity);G.byCountry.set(n,c)});
  buildHeat();
  const lut=heatLUT();
  $('gLeg').innerHTML=`<div class="bar">${[0,1,2,3,4,5].map(v=>{const c=lut[Math.round(Math.min(1,(v+0.5)/5.5)*255)];return `<span style="background:rgb(${c})"></span>`}).join('')}</div>`
    +(G.mode==='sev'?'<div class="ticks"><span>0</span><span>1</span><span>2</span><span>3</span><span>4</span><span>5</span></div>':'<div class="ticks"><span>Fewer events</span><span>More</span></div>');
  const approx=placed.filter(e=>!e.exact).length;
  $('gNote').textContent=`${plural(all.length,'event')} in this view, ${G.events.length} at this severity. `+(G.mode==='sev'?'Each area takes the severity of the most serious event near it.':'Volume view: areas with more events glow hotter, whatever their severity.')+(approx?` ${approx} events without a precise location are placed at the centre of their country.`:'')+(unplaced.length?` ${unplaced.length} with no single location ${unplaced.length==1?'is':'are'} not shown.`:'');
  if(!G.home){const w=placed.filter(e=>e.max_severity>=4),pts=w.length?w:placed;
    if(pts.length){let x=0,y=0,z=0;pts.forEach(e=>{const l=e.pt[0]*Math.PI/180,p=e.pt[1]*Math.PI/180;x+=Math.cos(p)*Math.cos(l);y+=Math.cos(p)*Math.sin(l);z+=Math.sin(p)});
      G.home=[-Math.atan2(y,x)*180/Math.PI,-Math.max(-60,Math.min(60,Math.atan2(z,Math.hypot(x,y))*180/Math.PI))]}else G.home=[-20,-20];
    G.rot=[...G.home]}
  if(G.sel&&!G.events.find(e=>e.id===G.sel))G.sel=null;
  globeDraw(true);globeSide();
}

function globeDraw(full){
  const cv=$('globe');if(!cv||!G.tex)return;
  const box=cv.parentNode.getBoundingClientRect(),w=Math.max(280,box.width),h=Math.min(w,640),dpr=Math.min(1.5,devicePixelRatio||1);
  const W=Math.round(w*dpr),Hh=Math.round(h*dpr);
  if(cv.width!==W||cv.height!==Hh){cv.width=W;cv.height=Hh;cv.style.width=w+'px';cv.style.height=h+'px';G.img=null}
  const ctx=cv.getContext('2d'),R=(Math.min(W,Hh)/2-6*dpr)*G.k,cx=W/2,cy=Hh/2;
  G.proj.translate([cx,cy]).scale(R).rotate(G.rot);
  if(!G.img)G.img=ctx.createImageData(W,Hh);
  const data=G.img.data;data.fill(0);
  const lc=-G.rot[0]*Math.PI/180,pc=-G.rot[1]*Math.PI/180,sp=Math.sin(pc),cp=Math.cos(pc),D2R=180/Math.PI,tex=G.tex,step=full?1:3;
  const y0=Math.max(0,Math.floor(cy-R)),y1=Math.min(Hh,Math.ceil(cy+R)),x0=Math.max(0,Math.floor(cx-R)),x1=Math.min(W,Math.ceil(cx+R));
  for(let py=y0;py<y1;py+=step){const y=(cy-py)/R;
    for(let px=x0;px<x1;px+=step){const x=(px-cx)/R,r2=x*x+y*y;if(r2>1)continue;const z=Math.sqrt(1-r2);
      const phi=Math.asin(y*cp+z*sp),lam=lc+Math.atan2(x,z*cp-y*sp);                   // inverse orthographic projection
      let u=Math.floor(((lam*D2R+540)%360)*2),v=Math.floor((90-phi*D2R)*2);if(u>=TW)u=TW-1;if(v>=TH)v=TH-1;if(u<0)u=0;if(v<0)v=0;
      const ti=(v*TW+u)*3,sh=0.7+0.3*z,r=tex[ti]*sh,g=tex[ti+1]*sh,b=tex[ti+2]*sh;
      for(let by=0;by<step&&py+by<y1;by++)for(let bx=0;bx<step&&px+bx<x1;bx++){const o=((py+by)*W+px+bx)*4;data[o]=r;data[o+1]=g;data[o+2]=b;data[o+3]=255}}}
  ctx.putImageData(G.img,0,0);
  const path=d3.geoPath(G.proj,ctx);
  ctx.lineWidth=0.6*dpr;ctx.strokeStyle='rgba(70,30,30,.4)';ctx.beginPath();G.countries.forEach(f=>path(f));ctx.stroke();
  ctx.lineWidth=1.8*dpr;ctx.strokeStyle='#ffe14a';ctx.beginPath();G.countries.forEach(f=>{const c=G.byCountry.get(f.properties.name);if(c&&c.max>=5)path(f)});ctx.stroke();
  const hl=G.hoverC||(G.selCountry&&G.byName.get(G.selCountry));
  if(hl){ctx.lineWidth=2.2*dpr;ctx.strokeStyle='#ffffff';ctx.beginPath();path(hl);ctx.stroke()}
  ctx.lineWidth=dpr;ctx.strokeStyle='rgba(255,255,255,.3)';ctx.beginPath();path({type:'Sphere'});ctx.stroke();
  const e=G.sel&&G.events.find(x=>x.id===G.sel);
  if(e&&d3.geoDistance(e.pt,[-G.rot[0],-G.rot[1]])<Math.PI/2){const [x,y]=G.proj(e.pt);
    ctx.beginPath();ctx.arc(x,y,11*dpr,0,7);ctx.strokeStyle='#ffe14a';ctx.lineWidth=1.6*dpr;ctx.stroke();
    ctx.beginPath();ctx.arc(x,y,4.5*dpr,0,7);ctx.fillStyle='#ffe14a';ctx.fill();ctx.strokeStyle='#0e1631';ctx.lineWidth=1.5*dpr;ctx.stroke()}
  if(!full){clearTimeout(G.fullT);G.fullT=setTimeout(()=>globeDraw(true),140)}
}

function flyTo(pt){
  const from=[...G.rot],to=pt===G.home?pt:[-pt[0],-pt[1]];
  if(reduceMotion){G.rot=to;globeDraw(true);return}
  const i=d3.interpolate(from,to);
  d3.transition().duration(700).tween('rotate',()=>t=>{G.rot=i(t);globeDraw(t>=1)});
}

function globeSide(){
  const item=e=>`<li><button data-id="${esc(e.id)}"><svg width="22" height="22" aria-hidden="true"><circle cx="11" cy="11" r="${Math.min(10,SR[e.max_severity])}" fill="${HEXSEV[e.max_severity||1]}"/></svg><span><span class="t">${esc(e.name)}</span><br><span class="d">${esc(e.place||e.country)}, severity ${e.max_severity}</span></span></button></li>`;
  const bind=()=>$('gSide').querySelectorAll('button[data-id]').forEach(b=>b.onclick=()=>{const ev=G.events.find(x=>x.id===b.dataset.id);G.sel=ev.id;flyTo(ev.pt);globeSide()});
  const e=G.sel&&G.events.find(x=>x.id===G.sel);
  if(e){
    $('gSide').innerHTML=`<div class="gdetail"><div class="lead-meta">${stPill(e.status)}<span>Severity ${e.max_severity} of 5</span></div><h4>${esc(e.name)}</h4>
      <div class="sub">${esc(e.place||e.country)}. ${plural(e.reports,'report')} from ${plural(e.sources,'outlet')} since ${fmtDay(e.first_seen)}.</div>
      <ul>${e.headlines.slice(0,4).map(h=>`<li>${h.link?`<a href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.title)}</a>`:esc(h.title)} <span class="sub" style="display:inline">${esc(h.source)}, ${fmtDay(h.day)}</span></li>`).join('')}</ul>
      <button class="more" id="gBack">Back</button></div>`;
    $('gBack').onclick=()=>{G.sel=null;globeDraw(true);globeSide()};return;
  }
  const byS=(a,b)=>b.max_severity-a.max_severity||(b.last_seen>a.last_seen?1:-1)||b.reports-a.reports;
  if(G.selCountry){
    const list=G.events.filter(x=>mapName(x.country)===G.selCountry).sort(byS);
    $('gSide').innerHTML=`<h3>${esc(G.selCountry)}</h3>`+(list.length?`<ul class="glist">${list.slice(0,10).map(item).join('')}</ul>`:'<p class="note">No events here in this view.</p>')+'<button class="more" id="gBack">Back to the most severe events</button>';
    $('gBack').onclick=()=>{G.selCountry=null;globeDraw(true);globeSide()};bind();return;
  }
  const top=[...G.events].sort(byS).slice(0,8);
  $('gSide').innerHTML=`<h3>Most severe in this view</h3>`+(top.length?`<ul class="glist">${top.map(item).join('')}</ul>`:'<p class="note">No events match these filters.</p>');
  bind();
}

// ---------------------------------------------------------------- hero globe: city lights at night
const H={};
const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)').matches;
const HEXSEV=['#000','#f2c9a8','#eea06f','#e06d3f','#c0441f','#8c1d0b'];
function heroBuild(){
  H.cv=$('heroGlobe');H.ctx=H.cv.getContext('2d');
  H.proj=d3.geoOrthographic().clipAngle(90).precision(.7);H.path=d3.geoPath(H.proj,H.ctx);H.grat=d3.geoGraticule10();
  const sp=document.createElement('canvas');sp.width=sp.height=64;const sx=sp.getContext('2d'),gr=sx.createRadialGradient(32,32,0,32,32,32);
  gr.addColorStop(0,'rgba(255,248,214,1)');gr.addColorStop(.12,'rgba(255,224,140,.95)');gr.addColorStop(.35,'rgba(255,184,80,.35)');gr.addColorStop(1,'rgba(255,150,50,0)');
  sx.fillStyle=gr;sx.fillRect(0,0,64,64);H.sprite=sp;
  const ev=(D.events||[]).filter(e=>e.status!=='Quiet').map(e=>({...e,pp:eventPoint(e)})).filter(e=>e.pp);
  // each event becomes a small cluster of lights, like a town seen from orbit: more severe means more, brighter lights
  const rnd=mulberry32(7);H.lights=[];
  ev.forEach(e=>{const s=e.max_severity||1,n=1+s*2,spread=0.2+s*0.1,cl=Math.max(.3,Math.cos(e.pp.pt[1]*Math.PI/180));
    for(let i=0;i<n;i++){const a=rnd()*6.283,r=i?Math.sqrt(-2*Math.log(rnd()+1e-6))*spread*0.6:0;
      H.lights.push({pt:[e.pp.pt[0]+r*Math.cos(a)/cl,e.pp.pt[1]+r*Math.sin(a)],size:(i?0.45+rnd()*0.45:1)*(0.5+s*0.3),
        bright:(i?0.4+rnd()*0.4:1)*(0.3+s*0.14),ph:rnd()*6.283,sp:0.6+rnd()*2.4})}});
  const L=[...ev].sort((a,b)=>evScore(b)-evScore(a))[0];
  H.target=L?L.pp.pt:[30,25];H.lead=L;
  if(L)$('heroCap').innerHTML=`<div class="k">The globe has turned to today's most serious development</div><h2>${esc(L.name)}</h2><p>${esc(L.place||L.country)}. Severity ${L.recent_severity||L.max_severity} out of 5, ${plural(L.recent_reports,'report')} in the last three days.</p><a href="#overview">Read today's assessment</a>`;
  H.t0=performance.now();heroSize();heroDraw();
  addEventListener('scroll',heroTick,{passive:true});addEventListener('resize',()=>{heroSize();heroDraw()});
  if(!reduceMotion)(function spin(){if(scrollY<innerHeight*2.2)heroDraw();requestAnimationFrame(spin)})();
}
function heroSize(){
  const box=H.cv.parentNode.getBoundingClientRect(),css=innerWidth<=700?Math.round(innerWidth*1.5):Math.max(220,Math.floor(Math.min(box.width,box.height)));
  const dpr=Math.min(2,devicePixelRatio||1);H.cv.style.width=H.cv.style.height=css+'px';H.cv.width=H.cv.height=Math.round(css*dpr);H.S=H.cv.width;
}
let heroQueued=false;
function heroTick(){if(!heroQueued){heroQueued=true;requestAnimationFrame(()=>{heroQueued=false;heroDraw()})}}
function heroProgress(){const el=$('hero');return Math.max(0,Math.min(1,scrollY/Math.max(1,el.offsetHeight-innerHeight)))}
function heroDraw(){
  if(!H.proj)return;
  const p=heroProgress(),e=p*p*(3-2*p);
  const drift=reduceMotion?0:((performance.now()-H.t0)/1000*4)*(1-e);      // slow idle turn that fades out as you scroll
  const lam=-H.target[0]+(1-e)*200+drift,phi=-H.target[1]*e*0.85+(1-e)*-12;
  const S=H.S,c=H.ctx,R=S/2*0.9,m=S/2;H.proj.translate([m,m]).scale(R).rotate([lam,phi]);
  c.clearRect(0,0,S,S);
  const at=c.createRadialGradient(m,m,R*0.92,m,m,R*1.1);at.addColorStop(0,'rgba(80,135,210,.38)');at.addColorStop(1,'rgba(80,135,210,0)');
  c.fillStyle=at;c.beginPath();c.arc(m,m,R*1.1,0,7);c.fill();
  c.beginPath();H.path({type:'Sphere'});c.fillStyle='#08162a';c.fill();
  c.beginPath();H.path(H.grat);c.strokeStyle='rgba(70,110,160,.14)';c.lineWidth=S/1500;c.stroke();
  c.beginPath();G.countries.forEach(f=>H.path(f));c.fillStyle='#0f2139';c.fill();c.strokeStyle='rgba(80,120,170,.32)';c.lineWidth=S/1800;c.stroke();
  const lim=c.createRadialGradient(m-R*.3,m-R*.35,R*.15,m,m,R);lim.addColorStop(0,'rgba(0,0,0,0)');lim.addColorStop(1,'rgba(0,2,12,.55)');
  c.fillStyle=lim;c.beginPath();c.arc(m,m,R,0,7);c.fill();
  const t=performance.now()/1000,ctr=[-lam,-phi],u=S/1000;c.globalCompositeOperation='lighter';
  for(const L of H.lights){const d=d3.geoDistance(L.pt,ctr);if(d>Math.PI/2-0.01)continue;
    const edge=Math.min(1,(Math.PI/2-d)*3),tw=reduceMotion?1:0.62+0.38*Math.sin(t*L.sp+L.ph),[x,y]=H.proj(L.pt),r=L.size*11*u*(0.55+0.45*edge);
    c.globalAlpha=Math.min(1,L.bright*tw*edge);c.drawImage(H.sprite,x-r,y-r,r*2,r*2)}
  c.globalAlpha=1;c.globalCompositeOperation='source-over';
  $('heroText').style.transform=`translateY(${-e*30}px)`;$('heroText').style.opacity=String(1-e*0.12);
  document.querySelector('.hero-cue').style.opacity=p>0.04?'0':'1';
  $('heroCap').classList.toggle('on',p>0.78&&!!H.lead);
}

function drawLocator(){
  const el=$('locator'),L=G.leadEv;if(!el||!L||!G.ready)return;
  const p=eventPoint(L);if(!p)return el.remove();
  const svg=d3.select(el);svg.selectAll('*').remove();
  const proj=d3.geoOrthographic().translate([66,66]).scale(62).rotate([-p.pt[0],-p.pt[1]*0.8]).clipAngle(90),path=d3.geoPath(proj);
  svg.append('path').datum({type:'Sphere'}).attr('class','o').attr('d',path);
  svg.append('g').selectAll('path').data(G.countries).join('path').attr('class','l').attr('d',path);
  const [x,y]=proj(p.pt);
  svg.append('circle').attr('cx',x).attr('cy',y).attr('r',12).attr('fill',sevC(L.max_severity)).attr('opacity',.25);
  svg.append('circle').attr('cx',x).attr('cy',y).attr('r',5.5).attr('fill',sevC(L.max_severity)).attr('stroke','var(--surface)').attr('stroke-width',1.5);
}

// ---------------------------------------------------------------- side menu
(function menu(){
  const side=$('side'),btn=$('menuBtn'),scrim=$('scrim'),links=[...document.querySelectorAll('#sideNav a')];
  const past=()=>scrollY>$('hero').offsetHeight-innerHeight*0.55;
  const onScroll=()=>{const show=past();side.classList.toggle('show',show);btn.classList.toggle('show',show);if(!show)close()};
  const close=()=>{side.classList.remove('open');scrim.classList.remove('on');btn.setAttribute('aria-expanded','false')};
  btn.onclick=()=>{const o=!side.classList.contains('open');side.classList.toggle('open',o);scrim.classList.toggle('on',o);btn.setAttribute('aria-expanded',String(o))};
  scrim.onclick=close;links.forEach(a=>a.addEventListener('click',close));
  addEventListener('keydown',e=>{if(e.key==='Escape')close()});
  addEventListener('scroll',onScroll,{passive:true});onScroll();
  const io=new IntersectionObserver(es=>es.forEach(en=>{if(en.isIntersecting)links.forEach(a=>a.classList.toggle('on',a.dataset.sec===en.target.id))}),{rootMargin:'-35% 0px -60% 0px'});
  document.querySelectorAll('.sec').forEach(s=>io.observe(s));
})();

$('fRange').onchange=render;$('fRegion').onchange=render;$('fLens').onchange=render;render();globeOpen();
</script></body></html>"""

if __name__ == "__main__":
    build()
    print(f"Dashboard written to {config.DASHBOARD_PATH}")
