"""Self-contained HTML dashboard: every run, the models, the datasets and all metrics.

`cbench dashboard` scans results/ for run directories (any folder holding run_meta.json), refreshes each run's
report, and writes one HTML file with embedded data (no network, no external assets). Runs added later (relaxed
limits, Devstral, ...) appear automatically. Mock runs are included only with --include-mock and are bannered.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from ..util import REPO_ROOT, load_json, load_yaml, now_iso
from . import ledger
from .casefiles import build_case, to_markdown as case_markdown
from .metrics_catalog import catalog, to_markdown

MAX_TEXT = 7000
MAX_REASON = 1800


def _clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[:n] + f"\n... [{len(s) - n:,} more characters not shown]"


def find_runs(roots: list[Path], include_mock: bool = False) -> list[Path]:
    """Every run directory (a folder with run_meta.json) under the roots, ONE per run id: if the same run exists in several
    places (a finished export and a partial mid-run pull), keep the most complete copy (most case files, finished first)."""
    best: dict[str, tuple] = {}
    for root in roots:
        for meta in sorted(Path(root).glob("**/run_meta.json")):
            d = meta.parent
            if "_fixtures" in d.parts:
                continue
            try:
                m = load_json(meta)
            except Exception:
                continue
            if m.get("mock") and not include_mock:
                continue
            score = ((d / "run_summary.json").exists(), len(list((d / "cases").glob("*.json"))), (d / "run_meta.json").stat().st_mtime)
            if m["run_id"] not in best or score > best[m["run_id"]][0]:
                best[m["run_id"]] = (score, d)
    return [d for _, d in sorted(best.values(), key=lambda x: str(x[1]))]


def _series(path: Path, cols: dict[str, str], t0: str | None, max_points: int = 220) -> dict:
    if not path.exists():
        return {}
    from ..util import parse_iso

    rows = list(csv.DictReader(open(path, newline="")))
    if not rows:
        return {}
    base = parse_iso(t0 or rows[0]["ts"])
    step = max(1, len(rows) // max_points)
    out = {"t": [], **{k: [] for k in cols}}
    for r in rows[::step]:
        out["t"].append(round((parse_iso(r["ts"]) - base).total_seconds(), 1))
        for k, c in cols.items():
            try:
                out[k].append(float(r[c]))
            except (KeyError, ValueError, TypeError):
                out[k].append(None)
    return out


def _case_detail(run_dir: Path, pid: str, notes: dict) -> dict:
    case = load_json(run_dir / "cases" / f"{pid}.json")
    atts = sorted((run_dir / "attempts" / pid).glob("attempt-*.json")) if (run_dir / "attempts" / pid).exists() else []
    out = {}
    if atts:
        a = load_json(atts[-1])
        o = a.get("output") or {}
        calls = []
        for c in (o.get("calls") or [])[:14]:
            calls.append({"step": c.get("step"), "latency_s": c.get("latency_s"), "ttft_s": c.get("ttft_s"),
                          "prompt_tokens": c.get("prompt_tokens"), "completion_tokens": c.get("completion_tokens"),
                          "reasoning_tokens": c.get("reasoning_tokens"), "finish": c.get("finish_reason"),
                          "tool_calls": [(t.get("function") or {}).get("name") for t in (c.get("tool_calls") or [])],
                          "reasoning": _clip(c.get("reasoning_content"), MAX_REASON), "content": _clip(c.get("content"), 1500)})
        out = {"final_text": _clip(o.get("final_text"), MAX_TEXT), "calls": calls, "n_calls": len(o.get("calls") or []),
               "tool_events": [{"name": t.get("name"), "args": t.get("args_summary"), "ok": t.get("ok"),
                                "s": round(t.get("duration_s") or 0, 2), "err": t.get("error")} for t in (o.get("tool_events") or [])[:60]]}
    g = dict(case.get("grade") or {})
    det = g.get("detail") or {}
    g["detail"] = {k: (_clip(json.dumps(v), 900) if not isinstance(v, (str, int, float, bool, type(None))) else (_clip(v, 900) if isinstance(v, str) else v))
                   for k, v in list(det.items())[:14]}
    return {"case": {k: case.get(k) for k in ("pilot_id", "category", "subtask", "status", "termination", "timing", "usage",
                                                "agent", "limits", "infra_retries", "attempts")},
            "grade": g, "ai_notes": notes.get(pid), **out}


def build_data(runs: list[Path], pricing_path: Path, reports_dir: Path) -> dict:
    from . import model_report

    manifest_cache: dict[str, dict] = {}
    out_runs, models, case_status = [], {}, {}
    for d in runs:
        meta = load_json(d / "run_meta.json")
        session = d.parent / "session" if (d.parent / "session").exists() else REPO_ROOT / "results" / "session"
        rep_dir = reports_dir / meta["run_id"]
        try:
            bp = REPO_ROOT / "billing" / "latest.yaml"
            rep = model_report.build(d, pricing_path, rep_dir, session_dir=session, billing_path=bp if bp.exists() else None)
        except Exception as ex:  # keep the dashboard usable if one run cannot be reported
            rep = {"error": f"{type(ex).__name__}: {ex}", "run_id": meta["run_id"], "mock": meta.get("mock"), "model": meta["model"]}
        mpath = meta["manifest_path"]
        if mpath not in manifest_cache:
            try:
                manifest_cache[mpath] = load_json(mpath if Path(mpath).is_absolute() else REPO_ROOT / mpath)
            except Exception:
                manifest_cache[mpath] = {"cases": []}
        man = manifest_cache[mpath]
        notes_p = rep_dir / "ai_grading_notes.json"
        notes = load_json(notes_p) if notes_p.exists() else {}
        cases = {}
        for p in sorted((d / "cases").glob("*.json")):
            cases[p.stem] = _case_detail(d, p.stem, notes)
        tel = d / "telemetry"
        t0 = (rep.get("time") or {}).get("scoring_start") if isinstance(rep.get("time"), dict) else None
        first = next(iter(cases.values()), None)
        start = None
        try:
            ev = load_json(d / "run_summary.json")
            start = ev.get("started_at")
        except Exception:
            pass
        series = {"gpu": _series(tel / "gpu.csv", {"util": "utilization.gpu", "mem_mib": "memory.used", "power_w": "power.draw",
                                                   "temp_c": "temperature.gpu"}, None),
                  "sys": _series(tel / "system.csv", {"cpu": "cpu_pct", "mem_mb": "mem_used_mb"}, None),
                  "vllm": _series(tel / "vllm_metrics.csv", {"kv": "kv_cache_usage", "running": "requests_running",
                                                             "waiting": "requests_waiting"}, None)}
        try:
            cat = catalog(d, rep, session)
            (rep_dir / "metrics_by_category.md").write_text(to_markdown(cat, meta["run_id"]), encoding="utf-8")
        except Exception as ex:
            cat = [{"title": "Metrics catalog unavailable", "blurb": f"{type(ex).__name__}: {ex}", "rows": []}]
        casefiles = {}
        try:
            ents = {c["pilot_id"]: c for c in man.get("cases", [])}
            (rep_dir / "cases").mkdir(parents=True, exist_ok=True)
            for pid in cases:
                if pid in ents:
                    casefiles[pid] = build_case(pid, ents[pid], d, meta["run_config"], notes)
                    (rep_dir / "cases" / f"{pid}.md").write_text(case_markdown(casefiles[pid]), encoding="utf-8")
        except Exception as ex:
            casefiles = {"_error": str(ex)}
        out_runs.append({"chains": ledger.chain_steps(d), "casefiles": casefiles, "catalog": cat, "id": meta["run_id"], "mock": bool(meta.get("mock")), "created_at": meta.get("created_at"),
                         "model_id": meta["model"]["id"], "manifest": meta.get("manifest_name"), "manifest_sha": meta.get("manifest_sha256"),
                         "report": rep, "cases": cases, "series": series, "sampling": (meta["model"].get("sampling")),
                         "limits": meta["run_config"].get("limits"), "concurrency": meta.get("concurrency"), "host": meta.get("host")})
        models[meta["model"]["id"]] = meta["model"]
        for pid, c in cases.items():
            case_status.setdefault(pid, {})[meta["run_id"]] = c["case"]["status"]
    # manifest (latest used) for datasets
    man = next(iter(manifest_cache.values()), {"cases": []})
    ds: dict[str, dict] = {}
    for c in man.get("cases", []):
        s = c["source"]
        d_ = ds.setdefault(s.get("name"), {"name": s.get("name"), "dataset": s.get("dataset"), "url": s.get("url"),
                                           "version": s.get("version"), "cases": []})
        d_["cases"].append({"pilot_id": c["pilot_id"], "category": c["category"], "subtask": c["subtask"], "native_id": s.get("native_id"),
                            "config": s.get("config"), "grader": c["grader"], "support": c.get("support_status"),
                            "limits": (c.get("limits") or {}).get("context_tokens"),
                            "flags": [f["code"] for f in c.get("flags", []) if f["severity"] in ("warning", "decision", "blocker")]})
    cfg = {}
    for p in sorted((REPO_ROOT / "configs" / "models").glob("*.yaml")):
        y = load_yaml(p)
        cfg[y["id"]] = y
    ver = REPO_ROOT / "reports" / "grader_verification.json"
    fr = REPO_ROOT / "reports" / "full_run_cost_432.json"
    f9 = REPO_ROOT / "reports" / "forecast_plan" / "forecast_plan.json"
    sess_dir = REPO_ROOT / "results" / "session"
    led = {"sessions": ledger.sessions(sess_dir, load_yaml(pricing_path)) if sess_dir.exists() else [], "bill_observations": ledger.billing_observations(),
           "gold_checks": ledger.gold_checks()}
    reg = []
    try:
        from ..report.modelstatus import RUN_FOR
        plan = load_yaml(REPO_ROOT / "configs" / "forecast" / "plan10.yaml")
        fc = load_json(f9) if f9.exists() else {"models": []}
        byname = {x["name"]: x for x in fc["models"]}
        for mm in plan["models"]:
            x = byname.get(mm["name"], {})
            st = []
            for rid in RUN_FOR.get(mm["name"], []):
                rp = REPO_ROOT / "reports" / rid / "report.json"
                if rp.exists():
                    o = load_json(rp)["quality"]["overall"]
                    st.append(f"{rid}: {o['pass']}/{o['assigned']}" + (" chain" if "ag3" in rid else ""))
            prec = str(mm["precision"])
            cp = x.get("cost_public") or {}
            reg.append({"name": mm["name"], "checkpoint": mm["checkpoint"], "params": mm["params"], "moe": bool(mm.get("moe")),
                        "precision": prec, "quantized": not prec.upper().startswith("BF16"),
                        "hardware": f"{mm['hardware']['count']}x {mm['hardware']['gpu']}", "weights_gb": mm["weights_gb"]["value"],
                        "weights_basis": mm["weights_gb"]["basis"], "status": "; ".join(st) or "not run",
                        "cost_spot_base": ((cp.get("spot") or cp.get("spot_floor") or {}).get("base")),
                        "cost_od_base": (cp.get("on_demand") or {}).get("base")})
    except Exception as ex:      # the dashboard must still build
        reg = [{"name": f"registry unavailable: {ex}", "checkpoint": "", "params": "", "moe": False, "precision": "", "quantized": False,
                "hardware": "", "weights_gb": 0, "weights_basis": "", "status": "", "cost_spot_base": None, "cost_od_base": None}]
    gp = REPO_ROOT / "docs" / "REPO_GUIDE.md"
    return {"guide": (gp.read_text() if gp.exists() else ""), "registry": reg, "ledger": led, "forecast9": (load_json(f9) if f9.exists() else None), "fullrun": (load_json(fr) if fr.exists() else None), "generated_at": now_iso(), "runs": out_runs, "model_configs": cfg, "datasets": list(ds.values()),
            "manifest": {"name": man.get("name"), "status": man.get("freeze_status"), "sha": man.get("manifest_sha256")},
            "grader_verification": (load_json(ver)["cases"] if ver.exists() else {}), "case_status": case_status,
            "pricing": load_yaml(pricing_path)}


def render(data: dict) -> str:
    blob = json.dumps(data, default=str).replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", blob)


def build(out_html: Path, roots: list[Path], pricing_path: Path, reports_dir: Path, include_mock: bool = False) -> Path:
    runs = find_runs(roots, include_mock)
    data = build_data(runs, pricing_path, reports_dir)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(render(data), encoding="utf-8")
    return out_html


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>cbench dashboard</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--mute:#5d6877;--line:#e1e5ea;--acc:#2f5fd0;--pass:#1d7f4e;--fail:#c0392b;--warn:#b7791f;--info:#6b46c1;--pend:#6b7280}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1d2128;--ink:#e6e9ee;--mute:#9aa4b2;--line:#2b313a;--acc:#7da2ff;--pass:#4cc38a;--fail:#ff7b6b;--warn:#e6b450;--info:#b79cff;--pend:#9aa4b2}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
header{padding:14px 22px;border-bottom:1px solid var(--line);background:var(--card);display:flex;flex-wrap:wrap;gap:12px;align-items:baseline}
h1{font-size:18px;margin:0}h2{font-size:16px;margin:22px 0 8px}h3{font-size:14px;margin:16px 0 6px}
.sub{color:var(--mute);font-size:12px}
nav{display:flex;gap:4px;padding:0 22px;background:var(--card);border-bottom:1px solid var(--line);flex-wrap:wrap}
nav button{border:0;background:none;padding:10px 14px;color:var(--mute);font:inherit;cursor:pointer;border-bottom:2px solid transparent}
nav button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--acc);font-weight:600}
main{padding:18px 22px;max-width:1500px;margin:0 auto}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:8px 0 6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card .k{color:var(--mute);font-size:11px;text-transform:uppercase;letter-spacing:.04em}.card .v{font-size:20px;font-weight:600}.card .n{color:var(--mute);font-size:11px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{padding:6px 9px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:11px;color:var(--mute);text-transform:uppercase;letter-spacing:.04em;background:var(--bg);position:sticky;top:0}
tr.row{cursor:pointer}tr.row:hover td{background:var(--bg)}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;border:1px solid currentColor}
.s-pass{color:var(--pass)}.s-fail_model,.s-timeout,.s-infra_failure{color:var(--fail)}.s-context_limit,.s-unsupported,.s-budget_cutoff{color:var(--warn)}.s-pending_manual,.s-not_run{color:var(--pend)}
.banner{background:#fff4d6;color:#5a4300;border:1px solid #e6c36a;padding:8px 12px;border-radius:8px;margin:8px 0}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(600px,1fr));gap:14px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;overflow:auto}
pre{white-space:pre-wrap;word-break:break-word;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px;max-height:340px;overflow:auto;font:12px/1.4 ui-monospace,Menlo,monospace;margin:4px 0}
.detail td{background:var(--bg)}select{font:inherit;padding:4px 8px;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px}
.kv div{min-width:0;overflow-wrap:anywhere}a{color:var(--acc)}.cases-grid{display:grid;grid-template-columns:150px 1fr;gap:16px}.caselist{display:flex;flex-direction:column;gap:4px;position:sticky;top:8px;align-self:start;max-height:92vh;overflow:auto}.cbtn{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:6px;padding:4px 8px;font:inherit;cursor:pointer;text-align:left;display:flex;justify-content:space-between;gap:6px;align-items:center}.cbtn.on{border-color:var(--acc);background:var(--bg)}.lnk{display:inline-block;margin:2px 8px 2px 0;padding:3px 9px;border:1px solid var(--line);border-radius:14px;background:var(--card);text-decoration:none}.bar{height:8px;background:var(--line);border-radius:4px;overflow:hidden;min-width:70px}.bar i{display:block;height:100%;background:var(--pass)}
svg text{fill:var(--mute);font-size:10px}.mono{font-family:ui-monospace,Menlo,monospace;font-size:12px}.kv{display:grid;grid-template-columns:max-content 1fr;gap:3px 12px}.kv div:nth-child(odd){color:var(--mute)}
details{margin:4px 0}summary{cursor:pointer;color:var(--acc)}.flagpill{font-size:10px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:0 6px;margin-right:3px}
</style></head><body>
<header><h1>cbench dashboard</h1><span class="sub" id="gen"></span><span class="sub" id="mf"></span></header>
<nav id="tabs" role="tablist"></nav>
<main id="main"></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = (s, el=document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const n0 = x => (x==null||x==='unavailable'||typeof x==='string') ? (x==null?'n/a':esc(x)) : Math.round(x).toLocaleString();
const nf = (x,d=2) => (x==null||typeof x==='string') ? (x==null?'n/a':esc(x)) : x.toLocaleString(undefined,{maximumFractionDigits:d,minimumFractionDigits:d});
const usd = x => x==null ? 'undefined' : '$'+Number(x).toFixed(2);
const pct = x => x==null ? 'n/a' : (x*100).toFixed(1)+'%';
const usd4 = x => x==null ? 'undefined' : '$'+Number(x).toFixed(4);
const CAT = {understanding:'Understanding & Communication',generation:'Code Generation',maintenance:'Quality & Maintenance',agentic:'Agentic Programming'};
const STATUS = {pass:'passed',fail_model:'model failure',timeout:'timeout',context_limit:'context limit',unsupported:'unsupported',infra_failure:'infra failure',pending_manual:'pending grade',budget_cutoff:'budget cutoff',not_run:'not run'};
const pill = s => `<span class="pill s-${s}">${esc(STATUS[s]||s)}</span>`;
const card = (k,v,n='') => `<div class="card"><div class="k">${k}</div><div class="v">${v}</div><div class="n">${n}</div></div>`;
let state = {tab:'overview', run: (D.runs[0]||{}).id, open:{}, cat:'all', cid:null};
const _hh = decodeURIComponent(location.hash.slice(1)).split(':'); const _h=_hh[0]; if(_hh[1]) state.cid=_hh[1]; if(_hh[2]) state.run=_hh[2]; if(['overview','questions','guide','run','cases','metrics','fullrun','forecast9','ledger','compare','models','datasets','method'].includes(_h)) state.tab=_h;
document.getElementById('gen').textContent = 'generated ' + D.generated_at;
document.getElementById('mf').textContent = 'manifest ' + (D.manifest.name||'') + ' (' + (D.manifest.status||'') + ') ' + String(D.manifest.sha||'').slice(0,12);
const TABS = [['overview','Runs'],['questions','Questions (links)'],['guide','Repo guide'],['run','Run detail'],['cases','Cases: question, before/after'],['metrics','Metrics by category'],['fullrun','Full-run cost'],['forecast9','10-model forecast'],['ledger','Sessions & billing'],['compare','Compare'],['models','Models'],['datasets','Datasets'],['method','Metric coverage']];
window.addEventListener('hashchange',()=>{const h=decodeURIComponent(location.hash.slice(1)).split(':'); if(h[0]) state.tab=h[0]; if(h[1]) state.cid=h[1]; if(h[2]) state.run=h[2]; draw(); window.scrollTo(0,0);});
function renderTabs(){ $('#tabs').innerHTML = TABS.map(([k,l])=>`<button role="tab" aria-selected="${state.tab===k}" data-t="${k}">${l}</button>`).join('');
  $('#tabs').querySelectorAll('button').forEach(b=>b.onclick=()=>{state.tab=b.dataset.t;draw();}); }
const run = () => D.runs.find(r=>r.id===state.run) || D.runs[0];
function banner(r){ return r && r.mock ? `<div class="banner"><b>MOCK DATA</b> — scripted endpoint on synthetic fixtures; not benchmark performance.</div>` : ''; }
function catRows(r){ const bc=(r.report.quality||{}).by_category||{};
  return Object.keys(CAT).map(k=>{const v=bc[k]||{};return `<tr><td>${CAT[k]}</td><td class="num">${v.assigned??''}</td><td class="num"><b>${v.pass??''}</b></td><td class="num">${v.fail_model??''}</td><td class="num">${v.timeout??''}</td><td class="num">${v.context_limit??''}</td><td class="num">${v.unsupported??''}</td><td class="num">${v.infra_failure??''}</td><td class="num">${v.pending_manual??''}</td></tr>`}).join(''); }
function overview(){
  if(!D.runs.length) return '<p>No runs found in results/.</p>';
  const rows = D.runs.map(r=>{const q=(r.report.quality||{}), o=q.overall||{}, c=(r.report.cost||{}), m=c.model||{}, al=c.allocation||{}, L=r.report.latency||{}, u=r.report.usage||{};
    return `<tr class="row" data-r="${esc(r.id)}"><td><b>${esc(r.id)}</b>${r.mock?' <span class="flagpill">MOCK</span>':''}<div class="sub">${esc(r.created_at||'')}</div></td><td>${esc(r.model_id)}</td>
    <td class="num"><b>${o.pass??'?'}</b> / ${o.assigned??'?'}</td><td class="num">${pct(q.pass_rate_assigned)}</td><td>${r.report.complete?'complete':'<b>incomplete</b>'}${(o.pending_manual?` · ${o.pending_manual} pending`:'')}</td>
    <td class="num">${nf(m.assigned_gpu_hours)}</td><td class="num">${usd(m.gross_usd)}</td><td class="num">${usd(al.cost_per_success_usd)}</td>
    <td class="num">${nf((L.request_latency_s||{}).median,2)} s</td><td class="num">${n0(u.completion_tokens)}</td></tr>`}).join('');
  return `<h2>All runs</h2><table><tr><th>Run</th><th>Model</th><th class="num">Passed</th><th class="num">Rate</th><th>Status</th><th class="num">GPU-h</th><th class="num">Gross cost</th><th class="num">Cost / success</th><th class="num">Median latency</th><th class="num">Output tokens</th></tr>${rows}</table>
  <p class="sub">Click a run for its detail. Costs are estimates from the hosting timeline and the configured rate until the Nebius bill is imported. "Cost / success" is undefined at 0 passes.</p>`; }
function charts(r){
  const g=r.series.gpu||{}, v=r.series.vllm||{};
  return `<div class="grid2"><div class="panel"><h3>GPU utilisation (%) and memory (GiB)</h3>${line([['util',g.util,'#2f5fd0'],['mem GiB',(g.mem_mib||[]).map(x=>x==null?null:x/1024),'#c0392b']],g.t)}</div>
  <div class="panel"><h3>GPU power (W) and temperature (C)</h3>${line([['power W',g.power_w,'#b7791f'],['temp C',g.temp_c,'#6b46c1']],g.t)}</div>
  <div class="panel"><h3>Host CPU (%) and RAM (GiB)</h3>${line([['cpu %',(r.series.sys||{}).cpu,'#1d7f4e'],['RAM GiB',((r.series.sys||{}).mem_mb||[]).map(x=>x==null?null:x/1024),'#c0392b']],(r.series.sys||{}).t)}</div>
  <div class="panel"><h3>KV-cache usage (%) and running requests</h3>${line([['KV %',(v.kv||[]).map(x=>x==null?null:x*100),'#1d7f4e'],['running',v.running,'#2f5fd0']],v.t)}</div></div>`; }
function line(ser,t){
  if(!t||!t.length) return '<div class="sub">unavailable (no telemetry samples)</div>';
  const W=460,H=170,p=34; const all=ser.flatMap(s=>(s[1]||[]).filter(x=>x!=null)); const ymax=Math.max(1,...all), tmax=Math.max(...t,1);
  const X=x=>p+(W-p-8)*x/tmax, Y=y=>H-20-(H-34)*y/ymax; let out=`<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  for(let i=0;i<=4;i++){const y=ymax*i/4; out+=`<line x1="${p}" x2="${W-8}" y1="${Y(y)}" y2="${Y(y)}" stroke="var(--line)"/><text x="2" y="${Y(y)+3}">${y>=100?Math.round(y):y.toFixed(1)}</text>`;}
  out+=`<text x="${p}" y="${H-4}">0 s</text><text x="${W-40}" y="${H-4}">${Math.round(tmax)} s</text>`;
  ser.forEach(([n,a,c],k)=>{ if(!a) return; const pts=a.map((y,i)=>y==null?null:`${X(t[i]).toFixed(1)},${Y(y).toFixed(1)}`).filter(Boolean).join(' ');
    out+=`<polyline fill="none" stroke="${c}" stroke-width="1.5" points="${pts}"/><text x="${p+8+k*80}" y="12" style="fill:${c}">${n}</text>`;});
  return out+'</svg>'; }
function metricTables(r){ const R=r.report; if(R.error) return `<div class="banner">Report could not be built: ${esc(R.error)}</div>`;
  const T=R.time||{}, L=R.latency||{}, X=R.extra||{}, U=R.usage||{}, G=R.gpu||{}, C=R.caching||{}, M=(R.cost||{}).model||{}, S=(R.cost||{}).session||{}, AL=(R.cost||{}).allocation||{};
  const ld=X.latency_distribution||{}; const lrow=(n,x,d=3)=>x&&x.n!=null?`<tr><td>${n}</td><td class="num">${x.n}</td><td class="num">${nf(x.mean,d)}</td><td class="num">${nf(x.p50,d)}</td><td class="num">${nf(x.p95,d)}</td><td class="num">${typeof x.p99==='string'?esc(x.p99):nf(x.p99,d)}</td><td class="num">${nf(x.max,d)}</td></tr>`:`<tr><td>${n}</td><td colspan="6">unavailable</td></tr>`;
  const tb = Object.entries({'Model responses':T.model_responses_h,'Agent tools':T.tools_h,'Builds/tests in agent loops':T.builds_tests_h,'Grading':T.grading_h,'Runner overhead in cases':T.runner_overhead_in_cases_h,'Failed/retried attempts':T.failed_or_retried_attempts_h,'Startup (VM allocated to endpoint ready)':T.startup_h,'Smoke tests':T.smoke_tests_h,'Marked idle':T.idle_h,'Unattributed':T.unattributed_h,'Allocated to this model':T.assigned_allocated_h}).map(([k,v])=>`<tr><td>${k}</td><td class="num">${nf(v,3)}</td></tr>`).join('');
  const lp=(R.load_phases||[]).map(p=>`<tr><td>${esc(p.phase)}</td><td class="num">${nf(p.hours,3)}</td><td class="num">${p.gpu_cost_usd==null?'n/a':usd(p.gpu_cost_usd)}</td></tr>`).join('');
  const st=((R.storage||{}).snapshots||[]).map(s=>`<tr><td>${esc(s.label)}</td><td class="num">${s.disk_used_gb}</td><td class="num">${s.disk_free_gb}</td><td class="num">${esc((s.dirs_gb||{}).weights)}</td></tr>`).join('');
  const tc=Object.entries(X.tokens_by_category||{}).map(([k,v])=>`<tr><td>${CAT[k]||k}</td><td class="num">${v.cases}</td><td class="num">${n0(v.avg_input_per_case)}</td><td class="num">${n0(v.avg_output_per_case)}</td><td class="num">${n0(v.reasoning_tokens)}</td><td class="num">${v.tokens_per_successful_task==null?'undefined':n0(v.tokens_per_successful_task)}</td></tr>`).join('');
  const cc=Object.entries(AL.by_category||{}).map(([k,v])=>`<tr><td>${CAT[k]||k}</td><td class="num">${usd(v.direct_usd)}</td><td class="num">${usd(v.overhead_usd)}</td><td class="num">${usd(v.total_usd)}</td><td class="num">${v.passes}</td><td class="num">${usd(v.cost_per_success_usd)}</td></tr>`).join('');
  const ctx=(X.context_utilisation_top||[]).map(c=>`${esc(c.pilot_id)} ${n0(c.max_prompt_tokens)}/${n0(c.context_limit)} (${pct(c.utilisation)})`).join(', ');
  const vx=X.vllm_server||{}, gx=X.gpu_extra||{};
  return `<h2>Metrics</h2><div class="grid2">
  <div class="panel"><h3>Latency distribution</h3><table><tr><th>Metric</th><th class="num">n</th><th class="num">mean</th><th class="num">p50</th><th class="num">p95</th><th class="num">p99</th><th class="num">max</th></tr>${lrow('Request latency (s)',ld.request_latency_s)}${lrow('TTFT (s)',ld.ttft_s)}${lrow('Generation tokens/s',ld.generation_tps,1)}</table></div>
  <div class="panel"><h3>Where the allocated time went (hours)</h3><table>${tb}</table></div>
  ${(R.excluded&&R.excluded.items&&R.excluded.items.length)?`<div class="panel"><h3>Time excluded from this run's metrics (billed, not counted)</h3><table><tr><th>UTC</th><th>Phase</th><th class="num">Hours</th><th>What happened</th></tr>${R.excluded.items.map(x=>`<tr><td>${esc(x.ts.slice(11,19))}</td><td>${esc(x.phase)}</td><td class="num">${nf(x.hours,2)}${x.kind==='estimate'?' (est.)':''}</td><td class="sub">${esc(x.reason)}</td></tr>`).join('')}</table><p class="sub">Total ${nf(R.excluded.hours,2)} h, about ${usd(R.excluded.cost_usd)}.</p></div>`:''}
  <div class="panel"><h3>Model loading phases</h3><table><tr><th>Phase</th><th class="num">Hours</th><th class="num">GPU cost</th></tr>${lp}</table><p class="sub">Launch to ready ${nf(X.first_launch_to_ready_s,0)} s · restart after a stop ${nf(X.warm_restart_s,0)} s</p>${(R.startup_stages||[]).length?`<h3>vLLM startup stages</h3><table><tr><th>Stage</th><th class="num">Seconds</th></tr>${R.startup_stages.map(x=>`<tr><td>${esc(x.stage)}</td><td class="num">${nf(x.seconds,1)}</td></tr>`).join('')}</table>`:''}</div>
  <div class="panel"><h3>Tokens by category</h3><table><tr><th>Category</th><th class="num">Cases</th><th class="num">Avg in</th><th class="num">Avg out</th><th class="num">Reasoning</th><th class="num">Per success</th></tr>${tc}</table><p class="sub">Highest context use: ${ctx||'n/a'}</p></div>
  <div class="panel"><h3>Cost by category</h3><table><tr><th>Category</th><th class="num">Direct</th><th class="num">Overhead</th><th class="num">Total</th><th class="num">Passes</th><th class="num">Per success</th></tr>${cc}</table>
   <p class="sub">Gross ${usd(M.gross_usd)} · credits ${usd(M.credits_applied_usd)} · net ${usd(M.net_usd)} · GPU ${usd((S.lines_usd||{}).gpu)} · storage ${usd((S.lines_usd||{}).storage)} · rate ${usd(S.gpu_hourly_usd)}/GPU-h (${(S.placeholder_rates||[]).length?'placeholder':'quoted'})</p></div>
  <div class="panel"><h3>GPU, cache and storage</h3><div class="kv"><div>GPU utilisation</div><div>mean ${nf(G.util_mean_pct,1)}%, peak ${nf(G.util_peak_pct,0)}%</div><div>GPU memory peak</div><div>${n0(G.mem_peak_mib)} MiB</div>
   <div>Temperature / power</div><div>${gx.temperature_c?`mean ${nf(gx.temperature_c.mean,1)} C, max ${nf(gx.temperature_c.max,0)} C / mean ${nf(gx.power_w.mean,0)} W, max ${nf(gx.power_w.max,0)} W`:'unavailable'}</div>
   <div>KV-cache usage</div><div>${vx.kv_cache_usage?`mean ${nf(vx.kv_cache_usage.mean*100,1)}%, peak ${nf(vx.kv_cache_usage.max*100,1)}%`:'unavailable'}</div><div>Prefix cache</div><div>hit rate ${pct(C.prefix_cache_hit_rate)} (${n0(C.prefix_cache_hits)} / ${n0(C.prefix_cache_queries)})</div>
   <div>Queue / running</div><div>max running ${vx.requests_running_max??'n/a'}, max waiting ${vx.requests_waiting_max??'n/a'}, server queue ${nf(vx.server_queue_time_mean_s,4)} s</div>
   <div>Host CPU / RAM</div><div>${esc(((X.system_cpu_ram||{}).status)||'unavailable')}${X.system_cpu_ram&&X.system_cpu_ram.reason?' — '+esc(X.system_cpu_ram.reason):''}</div></div>
   <h3>Disk usage by stage (GB)</h3><table><tr><th>Stage</th><th class="num">Used</th><th class="num">Free</th><th class="num">Weights</th></tr>${st||'<tr><td colspan=4>unavailable</td></tr>'}</table></div>
  <div class="panel"><h3>Usage and reliability</h3><div class="kv"><div>Model calls / agent turns</div><div>${n0(U.model_calls)} / ${n0(U.agent_turns)}</div><div>Input / output / reasoning tokens</div><div>${n0(U.prompt_tokens)} / ${n0(U.completion_tokens)} / ${n0(U.reasoning_tokens)}</div>
   <div>Tool calls (errors / invalid)</div><div>${n0(U.tool_calls)} (${n0(U.tool_errors)} / ${n0(U.invalid_tool_calls)})</div><div>File edits / builds</div><div>${n0(U.file_edits)} / ${n0(U.builds_or_test_runs)}</div>
   <div>Cut at output limit</div><div>${n0(U.length_truncations)}</div><div>Infra retries</div><div>${n0(U.infra_retries)}</div></div></div></div>`; }
function runDetail(){
  const r=run(); if(!r) return '<p>No runs.</p>'; const R=r.report, q=R.quality||{}, o=q.overall||{};
  const sel=`<select id="runsel">${D.runs.map(x=>`<option value="${esc(x.id)}" ${x.id===r.id?'selected':''}>${esc(x.id)}</option>`).join('')}</select>`;
  const CH=Object.entries(r.chains||{}).map(([id,st])=>`<h3>Chain ${esc(id)}: ${st.filter(x=>x.status==='pass').length} of ${st.length} steps passed</h3><table><tr><th>Step</th><th>Result</th><th class="num">Reward</th><th>Ended by</th><th class="num">Agent s</th><th class="num">Verifier s</th><th class="num">Turns</th><th class="num">Output tok</th></tr>${st.map(x=>`<tr><td>${x.index}. ${esc(x.step)}</td><td>${pill(x.status==='fail'?'fail_model':x.status)}</td><td class="num">${x.reward??''}</td><td>${esc(x.termination||'')}</td><td class="num">${nf(x.agent_s,1)}</td><td class="num">${nf(x.verifier_s,1)}</td><td class="num">${x.turns??''}</td><td class="num">${n0(x.completion_tokens)}</td></tr>`).join('')}</table>`).join('');
  const mm=(R.cost||{}).model||{};
  let h=`${banner(r)}<h2>${sel} &nbsp;<span class="sub">${esc(r.model_id)} · revision ${esc(String((R.model||{}).revision||'').slice(0,12))} · concurrency ${r.concurrency} · ${r.limits?`context ${n0(r.limits.context_tokens)}, max output ${n0(r.limits.max_output_tokens)}`:''}</span></h2>
  <div class="cards">${card('Passed',`${o.pass??'?'} / ${o.assigned??'?'}`,pct(q.pass_rate_assigned))}${card('Model failures',o.fail_model??'?')}${card('Context limit',o.context_limit??'?')}${card('Pending grade',o.pending_manual??0)}${card('Infra failures',o.infra_failure??0)}
  ${card('Gross cost',usd(mm.gross_usd),'net '+usd(mm.net_usd))}${card('GPU-hours',nf(mm.assigned_gpu_hours))}${card('Cost / success',usd(((R.cost||{}).allocation||{}).cost_per_success_usd))}</div>
  <h3>By category</h3><table><tr><th>Category</th><th class="num">Assigned</th><th class="num">Passed</th><th class="num">Model fail</th><th class="num">Timeout</th><th class="num">Ctx limit</th><th class="num">Unsupp.</th><th class="num">Infra</th><th class="num">Pending</th></tr>${catRows(r)}</table>`;
  h+=CH;
  h+=`<h2>Cases</h2><div class="sub">Click a case for the answer, grader output and model calls.</div><table id="cases"><tr><th>ID</th><th>Category</th><th>Subtask</th><th>Status</th><th>Ended by</th><th class="num">Wall s</th><th class="num">Calls</th><th class="num">Out tok</th><th class="num">Tools</th><th>Grader</th></tr>`;
  Object.entries(r.cases).forEach(([pid,c])=>{const k=c.case,u=k.usage||{},t=k.timing||{},a=k.agent||{},g=k.grade||c.grade||{};
    h+=`<tr class="row" data-c="${esc(pid)}"><td><b>${esc(pid)}</b></td><td>${CAT[k.category]||k.category}</td><td>${esc(k.subtask)}</td><td>${pill(k.status)}</td><td>${esc(k.termination||'')}</td><td class="num">${nf(t.wall_s,1)}</td><td class="num">${u.model_calls??''}</td><td class="num">${n0(u.completion_tokens)}</td><td class="num">${a.tool_calls??''}</td><td>${esc((c.grade||{}).reason||'')}${c.ai_notes?' <span class="flagpill">AI-graded</span>':''}</td></tr>`;
    if(state.open[r.id+pid]) h+=`<tr class="detail"><td colspan="10">${caseDetail(pid,c)}</td></tr>`;});
  h+='</table>'+`<h2>Telemetry</h2>${charts(r)}`+metricTables(r);
  const P=R.projection_432; if(P&&P.by_category) h+=`<h2>432-case projection (this model)</h2><div class="sub">${esc(P.method)}</div><table><tr><th>Category</th><th class="num">Cases</th><th class="num">Hours low / base / high</th></tr>${Object.entries(P.by_category).map(([k,v])=>`<tr><td>${CAT[k]||k}</td><td class="num">${v.cases}</td><td class="num">${nf(v.hours.low,1)} / ${nf(v.hours.base,1)} / ${nf(v.hours.high,1)}</td></tr>`).join('')}</table><p>Total ${nf(P.total_hours.low,1)} / ${nf(P.total_hours.base,1)} / ${nf(P.total_hours.high,1)} h, ${usd(P.total_cost_usd.low)} / ${usd(P.total_cost_usd.base)} / ${usd(P.total_cost_usd.high)} at ${usd(P.rate_usd_per_gpu_hour)}/GPU-h.</p>`;
  return h; }
function caseDetail(pid,c){ const g=c.grade||{}, k=c.case||{};
  let h=`<div class="grid2"><div><h3>Grader</h3><div class="kv"><div>Status</div><div>${pill(k.status)}</div><div>Grader</div><div>${esc(g.grader)}</div><div>Reason</div><div>${esc(g.reason)}</div><div>Tests</div><div>${g.tests_passed??'n/a'} / ${g.tests_total??'n/a'}</div><div>Score</div><div>${g.score??'n/a'}</div><div>Limits</div><div>context ${n0((k.limits||{}).context_tokens)}, max turns ${(k.limits||{}).max_turns}</div></div>`;
  if(c.ai_notes) h+=`<h3>AI grading (${esc(c.ai_notes.reviewer)})</h3><p>score ${nf(c.ai_notes.score,3)} — ${c.ai_notes.pass?'pass':'fail'}</p><p>${esc(c.ai_notes.rationale)}</p><div class="sub">Rubric items: ${esc(JSON.stringify(c.ai_notes.items||c.ai_notes.matched))}; unsupported claims: ${c.ai_notes.unsupported_claims??0}</div>`;
  const det=g.detail||{}; if(Object.keys(det).length) h+=`<details><summary>Grader detail</summary><pre>${esc(JSON.stringify(det,null,1))}</pre></details>`;
  h+=`</div><div><h3>Final answer</h3><pre>${esc(c.final_text||'(none)')}</pre></div></div>`;
  if((c.tool_events||[]).length) h+=`<details><summary>${c.tool_events.length} tool events</summary><table>${c.tool_events.map(t=>`<tr><td>${esc(t.name)}</td><td class="mono">${esc(t.args)}</td><td>${t.ok?'ok':'<b>error</b> '+esc(t.err||'')}</td><td class="num">${t.s}s</td></tr>`).join('')}</table></details>`;
  h+=`<details><summary>Model calls (${c.n_calls||0}${(c.calls||[]).length<(c.n_calls||0)?', first '+c.calls.length+' shown':''})</summary>${(c.calls||[]).map(x=>`<div class="sub">step ${x.step} · ${nf(x.latency_s,2)} s · ttft ${nf(x.ttft_s,2)} s · in ${n0(x.prompt_tokens)} · out ${n0(x.completion_tokens)} (reasoning ${n0(x.reasoning_tokens)}) · ${esc(x.finish)} ${x.tool_calls&&x.tool_calls.length?'· tools: '+esc(x.tool_calls.join(', ')):''}</div>${x.reasoning?`<details><summary>reasoning</summary><pre>${esc(x.reasoning)}</pre></details>`:''}${x.content?`<pre>${esc(x.content)}</pre>`:''}`).join('')}</details>`;
  return h; }
const STAT = {measured:['measured','var(--pass)'],derived:['derived','var(--acc)'],estimate:['estimate','var(--warn)'],partial:['partial','var(--warn)'],pending:['pending','var(--info)'],not_measured:['not measured','var(--fail)'],'n/a':['n/a','var(--pend)']};
const stat = s => { const [l,c]=STAT[s]||[s,'var(--pend)']; return `<span class="pill" style="color:${c}">${l}</span>`; };
function metrics(){ const r=run(); if(!r) return '<p>No runs.</p>'; const cat=r.catalog||[];
  const sel=`<select id="runsel">${D.runs.map(x=>`<option value="${esc(x.id)}" ${x.id===r.id?'selected':''}>${esc(x.id)}</option>`).join('')}</select>`;
  const cnt={}; cat.forEach(s=>s.rows.forEach(x=>cnt[x.status]=(cnt[x.status]||0)+1));
  const legend=Object.entries(cnt).map(([k,v])=>`${stat(k)} ${v}`).join(' &nbsp; ');
  const jump=cat.map((s,i)=>`<a href="#sec${i}" onclick="document.getElementById('sec${i}').scrollIntoView();return false">${esc(s.title.split('. ')[1]||s.title)}</a>`).join(' · ');
  const byCat=Object.keys(CAT).map(k=>{const cs=Object.values(r.cases).filter(c=>c.case.category===k); const w=cs.map(c=>(c.case.timing||{}).wall_s||0).sort((a,b)=>a-b);
    const sum=f=>cs.reduce((a,c)=>a+(f(c.case)||0),0); const pass=cs.filter(c=>c.case.status==='pass').length;
    return `<tr><td>${CAT[k]}</td><td class="num">${cs.length}</td><td class="num"><b>${pass}</b> (${pct(pass/cs.length)})</td><td class="num">${nf(w[Math.floor(w.length/2)],1)}</td><td class="num">${nf(w[w.length-1],1)}</td><td class="num">${nf(sum(c=>(c.timing||{}).wall_s),0)}</td><td class="num">${n0(sum(c=>(c.usage||{}).prompt_tokens))}</td><td class="num">${n0(sum(c=>(c.usage||{}).completion_tokens))}</td><td class="num">${n0(sum(c=>(c.usage||{}).model_calls))}</td><td class="num">${n0(sum(c=>(c.agent||{}).tool_calls))}</td></tr>`}).join('');
  return `<h2>${sel} &nbsp;<span class="sub">metrics by category (your checklist)</span></h2><p>${legend}</p><p class="sub">Jump to: ${jump}</p>
  <h3>By benchmark category</h3><table><tr><th>Category</th><th class="num">Cases</th><th class="num">Passed</th><th class="num">Median wall s</th><th class="num">Max wall s</th><th class="num">Total wall s</th><th class="num">Input tok</th><th class="num">Output tok</th><th class="num">Model calls</th><th class="num">Tool calls</th></tr>${byCat}</table>
  ${cat.map((s,i)=>`<h2 id="sec${i}">${esc(s.title)}</h2>${s.blurb?`<div class="sub">${esc(s.blurb)}</div>`:''}<table><tr><th style="width:26%">Metric</th><th style="width:34%">Value</th><th style="width:10%">Status</th><th>Note</th></tr>${s.rows.map(x=>`<tr><td>${esc(x.metric)}</td><td><b>${esc(x.value)}</b></td><td>${stat(x.status)}</td><td class="sub">${esc(x.note)}</td></tr>`).join('')}</table>`).join('')}`; }
function qLinks(pid, runId){ return `<a href="#cases:${encodeURIComponent(pid)}:${encodeURIComponent(runId)}">open question here</a> · <a href="${encodeURIComponent(runId)}/cases/${encodeURIComponent(pid)}.md" target="_blank">case file (.md)</a> · <a href="../data/cases/${encodeURIComponent(pid)}/visible.json" target="_blank">raw prompt (.json)</a>`; }
function questionsTab(){ const byId={};
  for(const r of D.runs){ const cf=r.casefiles||{}; for(const pid of Object.keys(cf)){ if(pid[0]==='_') continue; const c=cf[pid];
    const e=byId[pid]||(byId[pid]={pid, category:c.category, subtask:c.subtask, dataset:c.dataset, native:c.native_id, links:c.links||[], runs:{}}); e.runs[r.id]=c.status; } }
  const ids=Object.keys(byId).sort((a,b)=>(a.startsWith('AG')-b.startsWith('AG'))||a.localeCompare(b));
  const runIds=D.runs.map(r=>r.id);
  const head=runIds.map(id=>`<th>${esc(id)}</th>`).join('');
  const rows=ids.map(pid=>{const e=byId[pid];
    const cells=runIds.map(rid=>e.runs[rid]?`<td><a href="#cases:${encodeURIComponent(pid)}:${encodeURIComponent(rid)}">${pill(e.runs[rid])}</a></td>`:'<td class="sub">not in this run</td>').join('');
    const first=runIds.find(rid=>e.runs[rid]);
    const src=e.links.map(l=>`<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a>`).join('<br>');
    return `<tr><td><b>${esc(pid)}</b><div class="sub">${esc(CAT[e.category]||e.category)} · ${esc(e.subtask)}</div></td><td>${esc(e.dataset)}<div class="sub mono">${esc(e.native||'')}</div></td>${cells}<td>${qLinks(pid, first)}</td><td class="sub">${src||'none'}</td></tr>`;}).join('');
  return `<h2>The exact questions, with links</h2><p class="sub">Every question asked in every run. Click a result to open that run's question, the model's answer or patch and the reference in this dashboard. "Case file" and "raw prompt" open the files in the repo (the dashboard must be opened from <span class="mono">reports/</span> for these to work). The full list in one file: <a href="QUESTIONS.md" target="_blank">reports/QUESTIONS.md</a>. The model never saw the hidden answers (<span class="mono">data/hidden/&lt;ID&gt;/hidden.json</span>).</p>
  <table><tr><th>Case</th><th>Dataset / source ID</th>${head}<th>Links</th><th>Original source record</th></tr>${rows}</table>`; }
function caseExplorer(){ const r=run(); if(!r) return '<p>No runs.</p>'; const cf=r.casefiles||{}; const ids=Object.keys(cf).filter(k=>k[0]!=='_').sort();
  if(!ids.length) return '<p>No case files for this run.</p>';
  const sel=`<select id="runsel">${D.runs.map(x=>`<option value="${esc(x.id)}" ${x.id===r.id?'selected':''}>${esc(x.id)}</option>`).join('')}</select>`;
  const catsel=`<select id="catsel"><option value="all">all categories</option>${Object.keys(CAT).map(k=>`<option value="${k}" ${state.cat===k?'selected':''}>${CAT[k]}</option>`).join('')}</select>`;
  const shown=ids.filter(i=>state.cat==='all'||cf[i].category===state.cat); if(!state.cid||!cf[state.cid]||!shown.includes(state.cid)) state.cid=shown[0]; const c=cf[state.cid]; const qlinks=c?`<p class="sub">Links for ${esc(state.cid)}: ${qLinks(state.cid, r.id)}${(c.links||[]).map(l=>` · <a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a>`).join('')}</p>`:'';
  const list=shown.map(i=>`<button class="cbtn ${i===state.cid?'on':''}" data-cid="${i}"><b>${i}</b> ${pill(cf[i].status)}</button>`).join('');
  const box=(t,x)=>`<div class="panel"><h3>${esc(t)}</h3><pre>${esc(x)}</pre></div>`;
  const a=c.ai_notes;
  return `<h2>${sel} ${catsel}</h2><div class="cases-grid"><div class="caselist">${list}</div><div>
   <h2>${esc(c.pilot_id)} · ${esc(c.subtask)} ${pill(c.status)}</h2>${qlinks}
   <div class="sub">${CAT[c.category]} · dataset <b>${esc(c.dataset)}</b> · record <span class="mono">${esc(c.native_id)}</span> · ended by ${esc(c.termination)}</div>
   <h3>Links to the question's source</h3><div>${(c.links||[]).map(l=>`<a class="lnk" href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)} ↗</a>`).join('')||'none'}</div>
   <h3>The exact question asked</h3>${c.question_note?`<div class="sub">${esc(c.question_note)}</div>`:''}<div class="sub">tools offered: ${(c.tools_offered||[]).join(', ')||'none'}</div>
   ${c.question.map(m=>`<div class="sub"><b>${esc(m.role)}</b></div><pre>${esc(m.content)}</pre>`).join('')}
   ${(c.before.text||'').length>40 && c.question.some(m=>m.content.includes((c.before.text||'').slice(0,300)))?`<details><summary>Before: ${esc(c.before.title)} (already part of the question above)</summary><pre>${esc(c.before.text)}</pre></details>`:`<h3>Before: ${esc(c.before.title)}</h3><pre>${esc(c.before.text)}</pre>`}
   <h3>After</h3><div class="grid2">${box(c.model.title,c.model.text)}${box(c.expected.title,c.expected.text)}</div>
   <h3>Result</h3><div class="kv"><div>Status</div><div>${pill(c.status)}</div><div>Grader</div><div>${esc(c.grade.reason)}</div><div>Tests</div><div>${c.grade.tests_passed??'n/a'} / ${c.grade.tests_total??'n/a'}</div></div>
   ${a?`<h3>AI grading</h3><p>score ${nf(a.score,3)} (${a.pass?'pass':'fail'}) — ${esc(a.rationale)}</p>`:''}
   <details><summary>Source files</summary><pre>${esc(Object.entries(c.source_files).map(([k,v])=>k+': '+v).join('\n'))}</pre></details></div></div>`; }
function ledgerTab(){ const Lg=D.ledger||{}; const S=Lg.sessions||[]; const RATE=((D.pricing||{}).gpu||{}).hourly_usd;
  const hh=x=>x==null?'n/a':Number(x).toFixed(2); const t=x=>String(x||'').slice(5,16).replace('T',' ');
  const rows=S.map(x=>`<tr><td>${x.n}</td><td>${t(x.start)} to ${t(x.end)} UTC</td><td class="num">${hh(x.hours)}</td><td class="num">${usd(x.gpu_usd)}</td><td>${(x.runs||[]).map(r=>`<b>${esc(r.run_id)}</b> (${hh(r.scoring_h)} h scoring)`).join('<br>')||'<span class="sub">setup and verification only</span>'}</td><td class="num">${hh(x.excluded_h)}</td></tr>`).join('');
  const ex=S.flatMap(x=>(x.excluded||[]).map(e=>`<tr><td>${esc(t(e.start))}</td><td>${esc(e.phase)}</td><td class="num">${hh(e.hours)}</td><td>${esc(e.basis||'')}</td><td>${esc(e.reason)}</td></tr>`)).join('');
  const tot=S.reduce((a,x)=>a+(x.hours||0),0), totx=S.reduce((a,x)=>a+(x.excluded_h||0),0);
  const B=(Lg.bill_observations||[]).map(o=>`<tr><td>${o.screen}</td><td>${esc(String(o.covers_to_utc).slice(5,16).replace('T',' '))} UTC</td><td class="num">${hh(o.gpu_hours)}</td><td class="num">${usd(o.gpu_usd)}</td><td class="num">${usd(o.disk_usd)}</td><td class="num"><b>${usd(o.total_usd)}</b></td><td class="num">${usd(o.balance_usd)}</td><td>${esc(o.note)}</td></tr>`).join('');
  const G=(Lg.gold_checks||[]).map(g=>`<h3>Harness check ${esc(g.plan_id)} (reference solution through our verifier path): ${g.all_ok?'<span class="pill" style="color:var(--pass)">all as expected</span>':'<b>FAILED</b>'}</h3><table><tr><th>Kind</th><th>Step</th><th class="num">Reward</th><th>Expected</th><th class="num">Verifier s</th></tr>${g.results.map(r=>`<tr><td>${esc(r.kind)}</td><td>${esc(r.step)}</td><td class="num">${r.reward}</td><td>${esc(r.expected)}</td><td class="num">${r.verifier_s}</td></tr>`).join('')}</table>`).join('');
  return `<h2>VM sessions</h2><table><tr><th>#</th><th>Running</th><th class="num">Hours</th><th class="num">GPU cost (estimate)</th><th>What ran</th><th class="num">Excluded h</th></tr>${rows}<tr><td></td><td><b>Total</b></td><td class="num"><b>${hh(tot)}</b></td><td class="num"><b>${usd(tot*RATE)}</b></td><td></td><td class="num"><b>${hh(totx)}</b></td></tr></table>
  <p class="sub">GPU cost is hours x the quoted ${usd(RATE)} per GPU-hour. The 400 GiB disk bills about 4 cents an hour all the time, including while the VM is stopped. Excluded time is billed but removed from each run's metrics.</p>
  <h3>Time excluded from run metrics (billed, not counted)</h3><table><tr><th>When (UTC)</th><th>Phase</th><th class="num">Hours</th><th>Basis</th><th>What happened</th></tr>${ex}</table>
  <h2>Nebius Billing, Usage page readings</h2><table><tr><th>Screen</th><th>Page covers to</th><th class="num">GPU-h</th><th class="num">GPU cost</th><th class="num">Disk cost</th><th class="num">Total</th><th class="num">Balance</th><th>Note</th></tr>${B}</table>
  <p class="sub">Observations, not an imported bill: the page lags the clock. Latest reading: sessions A and B agree with the timeline within 0.01 GPU-h; day 1 billed 0.25 h more than my timeline. The final bill is still to be imported.</p>${G}`; }
function mdToHtml(md){ const out=[]; let tbl=null;
  const inline=t=>esc(t).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<span class="mono">$1</span>');
  for(const line of md.split('\n')){
    if(line.startsWith('|')){ const cells=line.slice(1,-1).split('|').map(c=>c.trim()); if(cells.every(c=>/^-+$/.test(c))) continue;
      if(!tbl){tbl=[];out.push(null);} tbl.push(cells); out[out.length-1]=tbl; continue; }
    tbl=null;
    if(line.startsWith('## ')) out.push('<h3>'+inline(line.slice(3))+'</h3>');
    else if(line.startsWith('# ')) out.push('<h2>'+inline(line.slice(2))+'</h2>');
    else if(line.trim()) out.push('<p>'+inline(line)+'</p>'); }
  return out.map(x=>Array.isArray(x)?'<table>'+x.map((r,i)=>'<tr>'+r.map(c=>(i?'<td>':'<th>')+inline(c)+(i?'</td>':'</th>')).join('')+'</tr>').join('')+'</table>':x).join(''); }
function guideTab(){ return D.guide?mdToHtml(D.guide):'<p>docs/REPO_GUIDE.md is missing.</p>'; }
function forecast9Tab(){ const m=D.forecast9; if(!m) return '<p>No forecast yet: run <span class="mono">cbench forecast10</span>.</p>';
  const L=['low','base','high']; const tri=(o,f)=>L.map(l=>f(o[l])).join(' / ');
  const cost=r=>{const c=r.cost_public; return r.gpu==='H100'?tri(c.spot,usd)+' spot<br>'+tri(c.on_demand,usd)+' on-demand':tri(c.on_demand,usd)+' on-demand $9.50<br>'+tri(c.spot_floor,usd)+' at the $0.99 floor';};
  const ev=r=>r.evidence.includes('measured')&&r.evidence.length===1?'<span class="pill" style="color:var(--pass)">measured</span>':'<span class="pill" style="color:var(--warn)">'+esc(r.evidence.join(', '))+'</span>';
  const rows=m.models.map(r=>`<tr><td>${esc(r.name)}<div class="sub">${esc(r.params||'')}</div></td><td>${esc(r.hardware)}, ${esc(r.precision)}</td><td class="num">${tri(r.tok_s_single_stream,v=>nf(v,0))}</td><td class="num">${tri(r.gpu_hours_public,v=>nf(v,1))}</td><td class="num"><b>${cost(r)}</b></td><td class="num">${nf(r.hours.chains.base,1)}</td><td class="num">${nf(r.hours.setup.base,2)}</td><td>${ev(r)}</td></tr>`).join('');
  const t=m.totals, s=m.scope, c=m.credits, g=m.gpu_hours_by_type;
  return `<h2>10 models: cost forecast (H100 80 GB and B300 288 GB)</h2><p class="sub">${s.public_attempts_per_model} public attempts per model (${s.main_public} cases + ${s.chains} Klavis chains), plus ${s.fresh} fresh cases = ${s.full_per_model}; ${s.models} models = ${s.public_all.toLocaleString()} public attempts, ${s.full_all.toLocaleString()} in full. H100 spot ${usd(m.rates.h100_spot)}, on-demand ${usd(m.rates.h100_on_demand)}; B300 on-demand ${usd(m.rates.b300_on_demand)}. All Nebius cash. GPU counts are preliminary.</p>
  <table><tr><th>Scope</th><th>H100 spot + B300 on-demand<br>low / base / high</th><th>Everything on-demand</th><th>B300 at the 0.99 spot floor (lower bound)</th></tr>
  <tr><td>Public (3,680 attempts)</td><td class="num"><b>${tri(t.public.mixed,usd)}</b></td><td class="num">${tri(t.public.all_on_demand,usd)}</td><td class="num">${tri(t.public.b300_spot_floor,usd)}</td></tr>
  <tr><td>Full with 66 fresh (4,340 attempts)</td><td class="num"><b>${tri(t.full.mixed,usd)}</b></td><td class="num">${tri(t.full.all_on_demand,usd)}</td><td class="num">${tri(t.full.b300_spot_floor,usd)}</td></tr></table>
  <p class="sub">GPU-hours, public scope: H100 ${tri(g.public.H100,v=>nf(v,1))}; B300 ${tri(g.public.B300,v=>nf(v,1))}. Credits about ${usd(c.remaining_estimate_usd)} of ${usd(c.credits_usd)} left (timeline estimate): the H100 models fit, the B300 models are cash.</p>
  <table><tr><th>Model</th><th>Hardware, precision</th><th class="num">Single-stream tok/s</th><th class="num">GPU-hours, public<br>low / base / high</th><th class="num">Cost, public<br>low / base / high</th><th class="num">2 chains, hours (base)</th><th class="num">Setup, hours (base)</th><th>Evidence</th></tr>${rows}</table>
  <h3>Notes</h3><p class="sub">${m.notes.map(esc).join('<br>')}</p>`; }
function fullRun(){ const m=D.fullrun; if(!m) return '<p>No cost model yet: run <span class="mono">cbench cost-model</span>.</p>';
  const names=m.rates.map(r=>r[0]); const L=['low','base','high'];
  const rows=m.rows.map(r=>{const b=r.by_level; return `<tr><td>${esc(r.label)}<div class="sub">${esc(r.note)}</div></td><td>${r.source==='measured'?'<span class="pill" style="color:var(--pass)">measured</span>':'<span class="pill" style="color:var(--warn)">assumption</span>'}</td><td class="num">${L.map(l=>nf(b[l].gpu_hours,2)).join(' / ')}</td>${names.map(n=>`<td class="num"><b>${L.map(l=>usd(b[l].cost_usd[n])).join(' / ')}</b></td>`).join('')}<td class="num">${usd4(b.base.per_case_usd[names[0]])}</td><td class="num">${r.cost_per_pass_usd?usd(r.cost_per_pass_usd[names[0]]):'after the run'}</td></tr>`}).join('');
  const o=m.one_time_fresh_vm;
  return `<h2>Full-run cost model (${m.cases_total} cases)</h2><p class="sub">Cases by category: ${esc(JSON.stringify(m.cases_by_category))}. One full model run on a VM that already exists. GPU inference, KV cache and model calls are inside the GPU rate.</p>
  <table><tr><th>Run</th><th>Source</th><th class="num">GPU-hours (low / base / high)</th>${names.map(n=>`<th class="num">${esc(n)}<br>low / base / high</th>`).join('')}<th class="num">Per case (base, spot)</th><th class="num">Per passed case (base, spot)</th></tr>${rows}</table>
  <h3>One-time cost of a fresh VM (shared by all runs in that session)</h3><table><tr><th></th><th class="num">GPU-hours</th>${names.map(n=>`<th class="num">${esc(n)}</th>`).join('')}</tr><tr><td>Boot, bootstrap, grader images and verification</td><td class="num">${L.map(l=>nf(o.total_h[l],2)).join(' / ')}</td>${names.map(n=>`<td class="num">${L.map(l=>usd(o.cost_usd[n][l])).join(' / ')}</td>`).join('')}</tr></table><p class="sub">${esc(o.note)}</p>
  <h3>Marginal cost of one extra case</h3><p>${names.map(n=>`${esc(n)}: ${nf(m.marginal_per_extra_case_usd_base[n],4)} USD`).join(' · ')}</p>
  <h3>Notes</h3><ul>${m.notes.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`; }
function compare(){ if(D.runs.length<2) return `<h2>Compare</h2><p>Only one run so far. When a second run exists (relaxed-limits Qwen, Devstral), this tab shows the paired outcome of every case side by side and the cases that changed.</p>`;
  const ids=D.runs.map(r=>r.id); const pids=Object.keys(D.case_status).sort();
  const head=ids.map(i=>`<th>${esc(i)}</th>`).join(''); let diff=0;
  const body=pids.map(p=>{const s=D.case_status[p]; const vals=ids.map(i=>s[i]); const ch=new Set(vals.filter(Boolean)).size>1; if(ch) diff++;
    return `<tr ${ch?'style="background:rgba(183,121,31,.12)"':''}><td><b>${p}</b></td>${ids.map(i=>`<td>${s[i]?pill(s[i]):'—'}</td>`).join('')}<td>${ch?'changed':''}</td></tr>`}).join('');
  return `<h2>Compare runs</h2><p>${diff} of ${pids.length} cases have different outcomes across runs (highlighted).</p><table><tr><th>Case</th>${head}<th></th></tr>${body}</table>`; }
function registryTable(){ const R=D.registry||[]; if(!R.length) return '';
  const rows=R.map(r=>`<tr><td><b>${esc(r.name)}</b><div class="sub mono">${esc(r.checkpoint)}</div></td><td>${esc(r.params)}</td><td>${r.moe?'MoE':'dense'}</td><td>${esc(r.precision)}</td><td>${r.quantized?'<span class="pill" style="color:var(--warn)">quantized</span>':'<span class="pill">full BF16</span>'}</td><td>${esc(r.hardware)}</td><td class="num">${nf(r.weights_gb,0)}<div class="sub">${esc(r.weights_basis)}</div></td><td>${esc(r.status)}</td><td class="num">${usd(r.cost_spot_base)}<br><span class="sub">${usd(r.cost_od_base)} on-demand</span></td></tr>`).join('');
  return `<h2>All 10 models (benchmark plan)</h2><p class="sub">H100 80 GB and B300 288 GB only; GPU counts are preliminary. Cost = base estimate for 368 cases + 4 h greenfield (spot: H100 at the 0.79 rate, B300 at the 0.99 floor). Quantized = loaded from the publisher's pre-quantized checkpoint; nothing is quantized by us. KV cache is BF16 for every model.</p>
  <table><tr><th>Model</th><th>Parameters (total / active)</th><th>Type</th><th>Precision</th><th>Quantized?</th><th>GPUs</th><th class="num">Weights GB</th><th>Benchmarked so far</th><th class="num">Cost (base)</th></tr>${rows}</table>
  <h2>Configured for serving</h2>`; }
function models(){ const cfg=D.model_configs; const used=new Set(D.runs.map(r=>r.model_id));
  return registryTable()+`<div class="grid2">${Object.values(cfg).filter(m=>used.has(m.id)||m.id!=='mock-model').map(m=>{const s=m.serving||{}, w=m.weights||{}, p=m.precision||{};
   const runs=D.runs.filter(r=>r.model_id===m.id).map(r=>esc(r.id)).join(', ')||'<i>not run yet</i>';
   return `<div class="panel"><h3>${esc(m.display_name||m.id)}</h3><div class="kv"><div>Repository</div><div class="mono">${esc(m.hf_repo)}</div><div>Revision</div><div class="mono">${esc(m.revision)}</div><div>License</div><div>${esc(m.license)}</div>
   <div>Stored weights</div><div>${esc(w.stored_dtype)} · ${w.download_bytes?nf(w.download_bytes/1e9,1)+' GB':''}</div><div>Weight / compute / KV-cache precision</div><div>${esc(p.weights)} / ${esc(p.compute_dtype)} / ${esc(p.kv_cache_dtype)}</div>
   <div>Serving</div><div>${esc(s.engine)} · ${esc(s.image)}</div><div>Image digest (amd64)</div><div class="mono">${esc(s.image_amd64_digest)}</div><div>GPU</div><div>${esc(((s.gpu||{}).count))}× ${esc((s.gpu||{}).type)} · max_model_len ${n0(s.max_model_len)}</div>
   <div>Reasoning</div><div>${esc((m.reasoning||{}).mode)}</div><div>Sampling</div><div class="mono">${esc(JSON.stringify(m.sampling))}</div><div>Runs</div><div>${runs}</div></div>
   <details><summary>vLLM arguments</summary><pre>${esc((s.args||[]).join('\n'))}</pre></details></div>`}).join('')}</div>`; }
function datasets(){ const ver=D.grader_verification||{}; const groups=D.datasets;
  const pr=(name,rid)=>{ const r=D.runs.find(x=>x.id===rid); const ds=groups.find(g=>g.name===name); if(!r||!ds) return ''; const ids=ds.cases.map(c=>c.pilot_id); const ok=ids.filter(i=>(r.cases[i]||{case:{}}).case.status==='pass').length; return `${ok}/${ids.length}`; };
  return `<h2>Datasets</h2><p class="sub">${D.datasets.reduce((a,g)=>a+g.cases.length,0)} pilot cases from ${D.datasets.length} sources. Pass counts are per run (passed / cases).</p>
  <table><tr><th>Source</th><th>Dataset and version</th><th class="num">Cases</th>${D.runs.map(r=>`<th class="num">${esc(r.id)}</th>`).join('')}</tr>
  ${groups.map(g=>`<tr class="row" data-d="${esc(g.name)}"><td><b>${esc(g.name)}</b></td><td><a href="${esc(g.url)}" target="_blank" rel="noopener">${esc(g.dataset)}</a><div class="sub mono">${esc(String(g.version||'').slice(0,40))}</div></td><td class="num">${g.cases.length}</td>${D.runs.map(r=>`<td class="num">${pr(g.name,r.id)}</td>`).join('')}</tr>
  ${state.open['d'+g.name]?`<tr class="detail"><td colspan="${3+D.runs.length}"><table><tr><th>ID</th><th>Category</th><th>Subtask</th><th>Native ID</th><th>Grader</th><th>Grader check</th><th>Flags</th></tr>${g.cases.map(c=>`<tr><td><b>${c.pilot_id}</b></td><td>${CAT[c.category]}</td><td>${esc(c.subtask)}</td><td class="mono">${esc(c.native_id)}</td><td>${esc(c.grader)}</td><td>${esc((ver[c.pilot_id]||{}).status||'n/a')}</td><td>${c.flags.map(f=>`<span class="flagpill">${esc(f)}</span>`).join('')}</td></tr>`).join('')}</table></td></tr>`:''}`).join('')}</table>`; }
function method(){ const rows=[
 ['Quality & success','measured','pass rate overall/by category, test counts, compile errors; rubric and PR-review cases graded blind (AI grader, spot-check advised)'],
 ['Code generation','measured','unit tests, syntax/compile errors, patch validity; coverage only where a harness reports it'],
 ['Understanding & communication','measured','rubric scores for 8 cases (AI-graded, notes saved); 2 hit the context limit'],
 ['Quality & maintenance','partial','smell presence (MLCQ) and PR-review issue recall measured; bug precision/recall and false-positive rate are not measured (no bug-finding task in the 40 cases)'],
 ['Agentic / tool use','measured','tool calls, errors, invalid calls, turns, edits, builds, loop terminations, BFCL final-state checks'],
 ['Speed & latency','measured','TTFT and request latency p50/p95/p99/max, task wall time by category, cold start and warm restart'],
 ['Tokens & throughput','measured','input/output/reasoning tokens, tokens/s, per category, context utilisation'],
 ['GPU & infrastructure','partial','GPU util/memory/power/temperature, KV-cache, prefix cache, disk; host CPU/RAM not sampled in run 1'],
 ['Reliability','measured','failure classes kept separate, retries, smoke tests; resume was only exercised on the mock server'],
 ['Hosting cost','estimate','from the timeline and configured rate; real Nebius bill to be imported (--billing)'],
 ['Operational','measured','run id, revisions, manifest hash, grader verification, concurrency, order, timestamps']];
 return `<h2>Metric coverage</h2><table><tr><th>Group</th><th>Status</th><th>Notes</th></tr>${rows.map(r=>`<tr><td>${r[0]}</td><td><b>${r[1]}</b></td><td>${r[2]}</td></tr>`).join('')}</table>`; }
function draw(){ renderTabs(); const m=$('#main'); const v={overview,questions:questionsTab,guide:guideTab,run:runDetail,cases:caseExplorer,metrics,fullrun:fullRun,forecast9:forecast9Tab,ledger:ledgerTab,compare,models,datasets,method}[state.tab]; m.innerHTML=v();
  m.querySelectorAll('tr.row[data-r]').forEach(tr=>tr.onclick=()=>{state.run=tr.dataset.r;state.tab='run';draw();});
  m.querySelectorAll('tr.row[data-c]').forEach(tr=>tr.onclick=()=>{const k=state.run+tr.dataset.c; state.open[k]=!state.open[k]; draw();});
  m.querySelectorAll('tr.row[data-d]').forEach(tr=>tr.onclick=()=>{const k='d'+tr.dataset.d; state.open[k]=!state.open[k]; draw();});
  const s=$('#runsel'); if(s) s.onchange=()=>{state.run=s.value;draw();};
  const cs=$('#catsel'); if(cs) cs.onchange=()=>{state.cat=cs.value;draw();};
  m.querySelectorAll('.cbtn').forEach(b=>b.onclick=()=>{state.cid=b.dataset.cid;draw();window.scrollTo(0,0);}); }
draw();
</script></body></html>
"""
