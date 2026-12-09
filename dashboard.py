"""Iron Paw app: paper-trading terminal for ASX shares. Reads what the engine saved; writes only your Approve/Reject
decisions and Coach approvals. No login for now (it's a private link), and your real CommSec holdings are not shown.
"""
import html
import os
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

import importlib
import sys


@st.cache_resource
def _loaded_times():
    return {}


# Streamlit Cloud keeps our helper modules in memory between code updates. Reload any whose file is newer than the copy in
# memory, in dependency order (data first), so new code never runs against an old helper. On 8 Dec 2026 a stale data.py
# caused "cannot import name CRYPTO".
_seen = _loaded_times()
for _name in ("data", "account", "strategy_lab", "risk", "scanner", "crypto"):
    _mod = sys.modules.get(_name)
    if _mod is None:
        _mod = importlib.import_module(_name)
    else:
        _t = os.path.getmtime(_mod.__file__)
        if _seen.get(_name) != _t:
            _mod = importlib.reload(_mod)
    _seen[_name] = os.path.getmtime(_mod.__file__)
import data  # noqa: E402
import account  # noqa: E402
import risk  # noqa: E402
import scanner  # noqa: E402
import crypto  # noqa: E402
from data import SYD, asx_open
from store import get, put

st.set_page_config(page_title="Iron Paw", page_icon="🐻", layout="wide", initial_sidebar_state="collapsed")

GREEN, RED, AMBER, GREY = "#9BFF57", "#FF5252", "#F59E0B", "#5E665F"

# Original angular robot-bear head, one glowing acid-green eye (inline SVG).
BEAR_SVG = ('<svg width="56" height="56" viewBox="0 0 64 64" fill="none" stroke-linejoin="miter" role="img" aria-label="Robot bear">'
            '<polygon points="6,13 12,6 22,6 27,13 22,22 10,22" fill="#1A201C" stroke="#2A322C" stroke-width="1.6"/>'
            '<polygon points="58,13 52,6 42,6 37,13 42,22 54,22" fill="#1A201C" stroke="#2A322C" stroke-width="1.6"/>'
            '<polygon points="12,13 15,10 19,10 21,14 18,18 13,18" fill="#080A09" stroke="#2A322C" stroke-width="1"/>'
            '<polygon points="52,13 49,10 45,10 43,14 46,18 51,18" fill="#080A09" stroke="#2A322C" stroke-width="1"/>'
            '<polygon points="13,22 22,12 42,12 51,22 51,43 41,55 23,55 13,43" fill="#1A201C" stroke="#2A322C" stroke-width="1.8"/>'
            '<polyline points="26,17 32,20 38,17" stroke="#2A322C" stroke-width="1.4"/>'
            '<polygon points="19,27 29,29 28,33 19,32" fill="#080A09" stroke="#2A322C" stroke-width="1.2"/>'
            '<polygon points="45,27 35,29 36,33 45,32" fill="#9BFF57" style="filter: drop-shadow(0 0 4px #9BFF57)"/>'
            '<polygon points="23,38 41,38 44,50 20,50" fill="#0D100E" stroke="#2A322C" stroke-width="1.4"/>'
            '<polygon points="28,40 36,40 32,45" fill="#39D353"/>'
            '<path d="M24 47H28M36 47H40M32 45V50" stroke="#2A322C" stroke-width="1.3"/>'
            '<circle cx="16.5" cy="40" r="1.3" fill="#2A322C"/><circle cx="47.5" cy="40" r="1.3" fill="#2A322C"/></svg>')
APP_NAME = "IRONPAW"

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@400;500;600;700&family=Share+Tech+Mono&display=swap');
#MainMenu, footer {visibility: hidden;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding: 0.8rem 0.8rem 3rem;}
@media (min-width: 768px) {.block-container {padding: 1.4rem 2.5rem 3rem;}}
.card {background: #111512; border: 1px solid #2A322C; border-radius: 14px; padding: 10px 14px; margin-bottom: 8px;}
.hero {background: linear-gradient(135deg, #9BFF572E, #9BFF570F); border: 1px solid #9BFF5799; box-shadow: 0 0 20px #9BFF574D; border-radius: 16px; padding: 14px 16px; margin-bottom: 10px;}
.big {font-size: 2.2rem; font-weight: 800; line-height: 1.1; color: #E6EAE6; text-shadow: 0 0 10px #9BFF5780; font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;}
.brand {font-family: 'Chakra Petch', 'Eurostile', sans-serif; font-weight: 900; font-size: 1.15rem; letter-spacing: 0.18em; color: #E6EAE6; text-shadow: 0 0 8px #9BFF5799;}
.sub {color: #858D86; font-size: 0.8rem;}
.row {display: flex; justify-content: space-between; align-items: center; gap: 8px;}
.word {padding: 4px 12px; border-radius: 999px; font-weight: 800; font-size: 0.8rem; letter-spacing: 0.08em;}
.chips {display: flex; gap: 6px; overflow-x: auto; margin-bottom: 8px; padding-bottom: 2px;}
.chip {flex: 0 0 auto; background: #111512; border: 1px solid #2A322C; border-radius: 999px; padding: 4px 10px; font-size: 0.72rem; white-space: nowrap;}
.dot {display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px;}
.stButton button {border-radius: 12px; width: 100%; min-height: 46px; font-weight: 700; border: 1px solid #2A322C; box-shadow: 0 0 8px #9BFF5733;}
.stButton button:hover {border-color: #9BFF57; box-shadow: 0 0 14px #9BFF5780;}
.stButton button[kind="primary"], .stButton button[data-testid="stBaseButton-primary"] {color: #FFFFFF;}
button[data-baseweb="tab"] {font-size: 0.95rem; font-weight: 700;}
button[data-baseweb="tab"][aria-selected="true"], [data-testid="stTab"][aria-selected="true"] {color: #9BFF57; text-shadow: 0 0 8px #9BFF57CC;}
div[data-baseweb="tab-highlight"] {background-color: #9BFF57; box-shadow: 0 0 8px #9BFF57;}
div[data-baseweb="tab-border"] {background-color: #2A322C;}
div[data-baseweb="input"], div[data-baseweb="select"] > div {border-radius: 12px; border: 1px solid #2A322C;}
[data-testid="stExpander"] details {border: 1px solid #2A322C; border-radius: 12px;}
h4 {margin: 10px 0 4px; font-size: 1rem;}
.lb-row {display: grid; grid-template-columns: 22px 1fr auto; gap: 10px; align-items: center; padding: 9px 8px; border-bottom: 1px solid #2A322C;}
.lb-row:last-child {border-bottom: none;}
.lb-row.lead {background: #9BFF571F; border-radius: 10px;}
.lb-rank, .lb-val {font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;}
.lb-val {font-weight: 800; font-size: 1.05rem;}
.lb-right {text-align: right; line-height: 1.25;}
.swatch {display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 8px; vertical-align: middle;}
.kpis {display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin-bottom: 8px;}
.kpi {background: #111512; border: 1px solid #2A322C; border-radius: 12px; padding: 8px 12px;}
.kpi .label {margin: 0 0 4px;}
.num {font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 1.2rem; font-weight: 800; line-height: 1.15;}
.bigv {font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 1.5rem; font-weight: 800; margin-top: 8px;}
[data-testid="stPlotlyChart"] {background: #111512; border: 1px solid #2A322C; border-radius: 18px; padding: 10px 8px 4px; margin-bottom: 12px;}
.champ {font-size: 0.62rem; font-weight: 800; letter-spacing: 0.08em; color: #F5C542; background: #F5C5421F; border: 1px solid #F5C54266; border-radius: 999px; padding: 2px 8px; margin-left: 6px; vertical-align: middle;}
.grid {display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 8px; margin-bottom: 8px; align-items: start;}
.grid .card {margin: 0;}
.label {color: #858D86; font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.08em; margin: 12px 0 4px;}
.trade {border-top: 1px solid #2A322C; padding-top: 6px; margin-top: 6px;}
.diary {font-style: italic; font-size: 0.85rem;}
.mini {display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 0.85rem; padding: 0.35rem 0; border-bottom: 1px solid #2A322C;}
.mini:last-child {border-bottom: none;}
.mini .word {font-size: 0.6rem; padding: 2px 7px;}
h1, h2, h3, h4 {font-family: 'Chakra Petch', 'Eurostile', sans-serif !important; letter-spacing: 0.04em;}
details.more > summary {list-style: none; cursor: pointer;}
details.more > summary::-webkit-details-marker {display: none;}
details.more > summary .tap {color: #858D86; font-size: 0.7rem;}
details.more > summary .tap::after {content: "▾ details";}
details.more[open] > summary .tap::after {content: "▴ less";}
.st-key-topbar [data-testid="stHorizontalBlock"] {flex-wrap: nowrap; gap: 8px;}
.st-key-topbar [data-testid="stColumn"] {min-width: 0 !important; width: auto !important;}
.st-key-topbar [data-testid="stColumn"]:last-child {flex: 0 0 auto !important;}
.card b {font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;}
/* ---------- Neo punk layer: acid on black, cut-steel panels ---------- */
:root {--bg: #080A09; --s1: #111512; --s2: #1A201C; --acid: #9BFF57; --phos: #39D353; --ink: #E6EAE6; --mute: #858D86; --loss: #FF5252; --line: #2A322C;}
.stApp {background: var(--bg) repeating-linear-gradient(0deg, rgba(155,255,87,0.025) 0 1px, transparent 1px 4px);}
.stMarkdown, .stMarkdown p, .stMarkdown div, .stMarkdown span:not([data-testid]), label p, button p, input, .stRadio label, .stToggle label {font-family: 'Chakra Petch', 'Eurostile', sans-serif;}
.card, .kpi, .hero, [data-testid="stPlotlyChart"], [data-testid="stExpander"] details, .pn, .bc {
  border-radius: 0 !important; position: relative;
  clip-path: polygon(0 0, calc(100% - 12px) 0, 100% 12px, 100% 100%, 12px 100%, 0 calc(100% - 12px));}
.card::before, .kpi::before, .pn::before {content: ""; position: absolute; top: 0; left: 0; width: 22px; height: 2px; background: var(--acid);}
.card, .kpi {background: linear-gradient(180deg, var(--s2) 0, var(--s1) 38px); border: 1px solid var(--line);}
.hero {background: linear-gradient(120deg, rgba(155,255,87,0.10), rgba(155,255,87,0.02) 60%), var(--s1); border: 1px solid rgba(155,255,87,0.45); box-shadow: none;}
.big, .bigv, .num, .lb-val {letter-spacing: 0.02em; font-variant-numeric: tabular-nums;}
.big {text-shadow: 0 0 14px rgba(155,255,87,0.35);}
.brand {font-weight: 700; letter-spacing: 0.32em; font-size: 1.2rem; text-shadow: 0 0 10px rgba(155,255,87,0.55);}
.label, .pn-h {letter-spacing: 0.12em; color: var(--mute);}
.label::before {content: "// "; color: var(--phos);}
.lb-row {border-bottom: 1px dashed var(--line);}
.lb-row.lead {background: linear-gradient(90deg, rgba(155,255,87,0.16), transparent 75%); border-radius: 0; box-shadow: inset 2px 0 0 var(--acid);}
.word {border-radius: 2px !important; letter-spacing: 0.14em;}
.chip, .mchip {border-radius: 2px; background: var(--s1);}
.stButton button, [data-testid="stPopover"] button {border-radius: 0 !important; border: 1px solid var(--line); box-shadow: none; text-transform: none;
  clip-path: polygon(0 0, calc(100% - 8px) 0, 100% 8px, 100% 100%, 8px 100%, 0 calc(100% - 8px));}
.stButton button:hover, [data-testid="stPopover"] button:hover {border-color: var(--acid); color: var(--acid); box-shadow: none;}
.stButton button[kind="primary"], .stButton button[data-testid="stBaseButton-primary"] {background: var(--acid); color: #061003; border-color: var(--acid);}
button[data-baseweb="tab"][aria-selected="true"], [data-testid="stTab"][aria-selected="true"] {color: var(--acid); text-shadow: 0 0 8px rgba(155,255,87,0.6);}
div[data-baseweb="tab-highlight"] {background-color: var(--acid); box-shadow: 0 0 10px var(--acid); height: 2px;}
div[data-baseweb="input"], div[data-baseweb="select"] > div {border-radius: 0; border: 1px solid var(--line);}
*:focus-visible {outline: 2px solid var(--acid) !important; outline-offset: 2px;}
.dot {border-radius: 1px;}
@media (prefers-reduced-motion: no-preference) {
  .chip .dot[style*="9BFF57"], .mchip .dot[style*="9BFF57"] {animation: pulse 2.4s ease-in-out infinite;}
  @keyframes pulse {50% {box-shadow: 0 0 0 3px rgba(155,255,87,0.18);}}
}
.mono {font-family: 'Share Tech Mono', 'JetBrains Mono', ui-monospace, monospace; font-variant-numeric: tabular-nums;}
</style>
""", unsafe_allow_html=True)


# ---------- Data (all saved by the engine; the app only writes your decisions, coach approvals and settings) ----------
st_autorefresh(interval=120000, key="refresh")
NOW = datetime.now(timezone.utc)


def load(name, default):
    try:
        v = get("system", name, None)
        return default if v is None else v
    except Exception as e:
        print("Load failed:", name, e)
        return default


A = load(account.DOC, None)
RECS = load("recommendations", {}).get("items", [])
DECISIONS = load("decisions", {})
SETTINGS = risk.settings(load("settings", None))
RULE = load("active_rule", None) or scanner.DEFAULT_RULE


def h(x):
    return html.escape(str(x))


def money(x, sign=True):
    c = GREEN if x > 0 else RED if x < 0 else "inherit"
    s = ("+" if x > 0 else "-" if x < 0 else "") if sign else ""
    return f'<span class="mono" style="color:{c}">{s}${abs(x):,.2f}</span>'


def line(left, right):
    return f'<div class="row" style="margin-top:6px"><span class="sub">{left}</span><span class="mono">{right}</span></div>'


def pill(word):
    c = GREEN if word == "BUY" else RED if word == "SELL" else GREY
    return f'<span class="word" style="background:{c}22; color:{c}; border:1px solid {c}66;">{word}</span>'


def when(iso):
    return datetime.fromisoformat(iso).astimezone(SYD).strftime("%a %d %b, %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def status_of(r):
    d = DECISIONS.get(r["id"])
    if r["status"] == "pending" and d:
        return "approved" if d.get("decision") == "approve" else "rejected"
    return r["status"]


def decide(rec_id, decision):
    try:
        d = get("system", "decisions", None) or {}
        d[rec_id] = {"decision": decision, "time": datetime.now(timezone.utc).isoformat()}
        put("system", "decisions", d)
        st.toast("Approved. It fills at the next market price while the ASX is open." if decision == "approve" else "Rejected.")
    except Exception:
        st.error("Couldn't save that. Try again.")


# ---------- Header and menu ----------
open_now = asx_open(NOW)
PAGES = ["Home", "Signals", "Crypto", "Positions", "History", "Lab"]
if st.session_state.get("nav") not in PAGES:
    st.session_state["nav"] = "Home"
page = st.session_state["nav"]


def go_to(p):
    st.session_state["nav"] = p


st.markdown(f'<div class="row" style="justify-content:flex-start; gap:10px; margin-bottom:2px">{BEAR_SVG}<div class="brand">{APP_NAME}</div>'
            f'<span class="chip" style="margin-left:auto">PAPER</span></div>'
            f'<div class="sub" style="margin:0 0 10px 2px"><span class="dot" style="background:{GREEN if open_now else GREY}"></span>'
            f'ASX {"open" if open_now else "closed"} · prices delayed about 20 min · {NOW.astimezone(SYD).strftime("%a %d %b, %-I:%M%p").replace("AM", "am").replace("PM", "pm")}</div>',
            unsafe_allow_html=True)

if A is None:
    st.markdown('<div class="card">The paper account starts on the engine&#39;s next run (every few minutes). Check back shortly.</div>', unsafe_allow_html=True)
    st.stop()

waiting = [r for r in RECS if status_of(r) == "pending"]

# ---------- Home: what needs you first ----------
if page == "Home":
    v = account.value(A)
    last_b = next((x["b"] for x in reversed(A.get("history", [])) if x.get("b")), None)
    vas = account.pct(last_b) if last_b else None
    locks = [p for p in A["positions"] if p.get("trail_on")]
    queued = [r for r in RECS if status_of(r) == "approved"]
    st.markdown('<div class="label">Needs you</div>', unsafe_allow_html=True)
    with st.container(key="needs"):
        if not (waiting or locks):
            st.markdown('<div class="card sub">Nothing needs you right now. New share signals arrive after 4:30pm on trading days.</div>',
                        unsafe_allow_html=True)
        for r in waiting:
            detail = (f'{r["shares"]} shares · risk ${r["max_loss"]:,.0f}' if r["side"] == "BUY"
                      else f'est. {"+" if r["est_pnl"] >= 0 else "-"}${abs(r["est_pnl"]):,.0f}')
            st.button(f'{r["side"]}  {data.code(r["ticker"])}    {detail}  ›', key="n-" + r["id"], on_click=go_to, args=("Signals",), width="stretch")
        for p in locks:
            up = (p.get("mark", p["entry"]) / p["entry"] - 1) * 100
            st.button(f'LOCK  {data.code(p["ticker"])}    up {up:.0f}%, raise your stop  ›', key="l-" + p["ticker"], on_click=go_to,
                      args=("Positions",), width="stretch")
    if queued:
        st.markdown(f'<div class="sub" style="margin:4px 2px">{len(queued)} approved, waiting to fill when the ASX opens.</div>', unsafe_allow_html=True)
    day = account.day_change(A, NOW)
    st.markdown(f'<div class="row" style="margin:16px 2px 2px"><span class="mono" style="font-size:1.7rem">${v:,.2f}</span>'
                f'<span class="mono" style="color:{GREEN if v >= account.START_CASH else RED}">{account.pct(v):+.2f}%</span></div>'
                f'<div class="sub" style="margin:0 2px 6px">' + (f'VAS {vas:+.2f}% · ' if vas is not None else "")
                + f'cash ${A["cash"]:,.0f} · today {money(day)}</div>', unsafe_allow_html=True)
    if A["positions"]:
        st.markdown('<div class="label">Holding</div><div class="card">' + "".join(
            f'<div class="mini"><b>{data.code(p["ticker"])}</b>{money((p.get("mark", p["entry"]) - p["entry"]) * p["shares"])}</div>'
            for p in A["positions"]) + '</div>', unsafe_allow_html=True)
    ca = load(crypto.DOC, None)
    if ca:
        cv = crypto.value(ca)
        st.button(f'Crypto  ${cv:,.0f}  ({(cv / crypto.START_CASH - 1) * 100:+.1f}%)  ·  {len(ca["positions"])} open  ›', key="n-crypto",
                  on_click=go_to, args=("Crypto",), width="stretch")

# ---------- Signals ----------
if page == "Signals":
    st.markdown(f'<div class="sub" style="margin-bottom:6px">Rule: {h(scanner.plain(RULE))} Evidence: {h(scanner.EVIDENCE.get(RULE.get("evidence", "weak"), ""))}</div>',
                unsafe_allow_html=True)
    if RULE.get("paused"):
        st.markdown(f'<div class="card"><b>Buy signals are paused.</b><div class="sub" style="margin-top:4px">{h(RULE.get("paused_why", ""))}</div></div>',
                    unsafe_allow_html=True)
    if not waiting:
        st.markdown('<div class="card sub">Nothing waiting. The scanner checks the ASX each trading evening after the close.</div>', unsafe_allow_html=True)
    for r in waiting:
        if r["side"] == "BUY":
            body = (f'<div class="sub">{h(r["name"])} · ${r["entry"]:,.2f} last close (delayed) · valid until {when(r["valid_until"])}</div>'
                    f'<div style="margin:8px 0; font-size:0.9rem">{h(r["reason"])}</div>'
                    + (line("Rank", f'{r["rank"]} today · {r["strength_3m_pct"]:+.1f}% over 3 months') if r.get("rank") else "")
                    + line("Entry (limit)", f'${r["entry"]:,.2f} (up to ${r["limit"]:,.2f})')
                    + line("Stop loss", f'<span style="color:{RED}">${r["stop"]:,.2f}</span> ({(r["stop"] / r["entry"] - 1) * 100:.1f}%)')
                    + line("Target", f'<span style="color:{GREEN}">${r["target"]:,.2f}</span>' if r.get("target") else "None: hold until the stop")
                    + line("Position size", f'{r["shares"]} shares · ${r["cost"]:,.0f}')
                    + line("Max dollar risk", f'${r["max_loss"]:,.2f} ({r["risk_pct_of_account"]:.1f}% of account)')
                    + line("CommSec fees", f'${r["fee_in"]:g} in + ${r["fee_out"]:g} out')
                    + line("Risk / reward", f'1 : {r["rr"]:.1f}' if r.get("rr") else "n/a (no fixed target)"))
        else:
            body = (f'<div class="sub">{h(r["name"])} · you hold {r["shares"]} · ${r["entry"]:,.2f} delayed · valid until {when(r["valid_until"])}</div>'
                    f'<div style="margin:8px 0; font-size:0.9rem">{h(r["reason"])}</div>'
                    + line("Estimated result after fees", money(r["est_pnl"])))
        st.markdown(f'<div class="card"><div class="row"><b style="font-size:1.2rem">{data.code(r["ticker"])}</b>{pill(r["side"])}</div>{body}</div>',
                    unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        if c1.button("Approve", key="ok-" + r["id"], type="primary", width="stretch"):
            decide(r["id"], "approve")
            st.rerun()
        if c2.button("Reject", key="no-" + r["id"], width="stretch"):
            decide(r["id"], "reject")
            st.rerun()
    queued = [r for r in RECS if status_of(r) == "approved"]
    if queued:
        st.markdown('<div class="label">Approved, waiting to fill</div><div class="card">' + "".join(
            line(f'{pill(r["side"])} {data.code(r["ticker"])}', h(r.get("note") or "Fills at the next market price while the ASX is open.")) for r in queued)
            + '</div>', unsafe_allow_html=True)
    if A.get("last_vetoed"):
        with st.expander(f"Vetoed by the risk check at the last scan ({len(A['last_vetoed'])})"):
            for x in A["last_vetoed"]:
                st.markdown(f'<div class="mini"><b>{data.code(x["ticker"])}</b><span class="sub">{h(" ".join(x.get("veto") or []))}</span></div>',
                            unsafe_allow_html=True)

# ---------- Positions ----------
if page == "Positions":
    if not A["positions"]:
        st.markdown('<div class="card sub">No open positions.</div>', unsafe_allow_html=True)
    for p in A["positions"]:
        mark = p.get("mark", p["entry"])
        gain = (mark - p["entry"]) * p["shares"]
        st.markdown(f'<div class="card"><div class="row"><b style="font-size:1.2rem">{data.code(p["ticker"])}</b>'
                    f'<span>{money(gain)} <span class="mono">({(mark / p["entry"] - 1) * 100:+.1f}%)</span></span></div>'
                    + line("Holding", f'{p["shares"]} @ ${p["entry"]:,.2f}') + line("Now", f'${mark:,.2f}')
                    + line("Stop", f'${p["stop"]:,.2f}' + (' <span class="sub">trailing</span>' if p.get("trail") else ""))
                    + (line("Target", f'${p["target"]:,.2f}') if p.get("target") else "") + line("Opened", when(p["opened"])) + '</div>',
                    unsafe_allow_html=True)
    v = account.value(A)
    day = account.day_change(A, NOW)
    big = max((p["shares"] * p.get("mark", p["entry"]) for p in A["positions"]), default=0)
    st.markdown('<div class="label">Risk today</div><div class="card">'
                + line("Daily loss limit", f'${max(-day, 0):,.0f} of ${SETTINGS["daily_loss_limit_pct"] / 100 * v:,.0f} used')
                + line("Biggest position", f'{big / v * 100:.0f}% <span class="sub">(max {SETTINGS["max_position_pct"]:g}%)</span>')
                + line("Risk per trade", f'{SETTINGS["risk_per_trade_pct"]:g}% of the account') + '</div>', unsafe_allow_html=True)
    s_ = account.stats(A)
    st.markdown('<div class="label">Track record</div><div class="card">' + line("Closed trades", s_["closed"])
                + line("Win rate", f'{s_["wins"]} of {s_["closed"]} ({s_["win_rate"]:.0f}%)' if s_["closed"] else "no closed trades yet")
                + line("Realised profit/loss", money(s_["realised"])) + line("Fees paid", f'${s_["fees"]:,.2f}')
                + line("Worst drop", f'{s_["worst_drop_pct"]:.1f}%') + '</div>', unsafe_allow_html=True)

# ---------- History ----------
STATUS_WORD = {"approved": ("Approved, waiting to fill", GREEN), "filled": ("Done", GREEN), "rejected": ("Rejected", GREY),
               "expired": ("Expired", GREY), "cancelled": ("Cancelled", AMBER)}


def outcome(r):
    """How a handled signal turned out: the fill, then the open position or the closing sale."""
    buy = next((t for t in A["trades"] if t.get("rec_id") == r["id"] and t["side"] == "BUY"), None)
    if r["side"] == "SELL":
        sale = next((t for t in A["trades"] if t["side"] == "SELL" and t["ticker"] == r["ticker"] and r.get("filled") and t["time"] == r["filled"]), None)
        return (line("Sold", f'{sale["shares"]} @ ${sale["price"]:,.2f} on {when(sale["time"])}') + line("Result after fees", money(sale["pnl"]))) if sale else ""
    if not buy:
        return ""
    out = line("Bought", f'{buy["shares"]} @ ${buy["price"]:,.2f} on {when(buy["time"])}') + line("Buy fee", f'${buy["fee"]:,.2f}')
    pos = next((p for p in A["positions"] if p.get("rec_id") == r["id"]), None)
    if pos:
        mark = pos.get("mark", pos["entry"])
        out += (line("Now", f'${mark:,.2f} (still open)') + line("Stop now", f'${pos["stop"]:,.2f}')
                + line("Profit/loss so far", f'{money((mark - pos["entry"]) * pos["shares"])} <span class="sub">before the sell fee</span>'))
    else:
        sale = next((t for t in A["trades"] if t["side"] == "SELL" and t.get("rec_id") == r["id"]), None) or next(
            (t for t in A["trades"] if t["side"] == "SELL" and t["ticker"] == r["ticker"] and t["time"] > buy["time"]), None)
        if sale:
            out += (line("Sold", f'{sale["shares"]} @ ${sale["price"]:,.2f} on {when(sale["time"])}')
                    + line("Why it sold", "Stop loss" if sale.get("how") == "stop" else "You approved a sell")
                    + line("Result after fees", money(sale["pnl"])))
    return out


def signal_card(r):
    st_, d = status_of(r), DECISIONS.get(r["id"]) or {}
    word, col = STATUS_WORD.get(st_, (st_, GREY))
    plan = ""
    if r["side"] == "BUY":
        plan = (line("Entry (limit)", f'${r["entry"]:,.2f} (up to ${r["limit"]:,.2f})')
                + line("Stop loss", f'${r["stop"]:,.2f} ({(r["stop"] / r["entry"] - 1) * 100:.1f}%)')
                + (line("Trailing stop", f'{r["trail"] * 100:g}% below the high') if r.get("trail") else "")
                + line("Target", f'${r["target"]:,.2f}' if r.get("target") else "None")
                + line("Size", f'{r["shares"]} shares · ${r["cost"]:,.0f}')
                + line("Max dollar risk", f'${r["max_loss"]:,.2f} ({r.get("risk_pct_of_account", 0):.1f}% of account)')
                + line("CommSec fees", f'${r["fee_in"]:g} in + ${r["fee_out"]:g} out')
                + line("Risk / reward", f'1 : {r["rr"]:.1f}' if r.get("rr") else "n/a (no fixed target)"))
    else:
        plan = line("Sell", f'{r["shares"]} shares at about ${r["entry"]:,.2f}') + line("Estimated result", money(r["est_pnl"]))
    you = line("You " + ("approved" if d.get("decision") == "approve" else "rejected"), when(d["time"])) if d.get("time") else ""
    res = outcome(r)
    return (f'<details class="card more"><summary><div class="row"><span>{pill(r["side"])} <b style="font-size:1.1rem">{data.code(r["ticker"])}</b></span>'
            f'<span style="color:{col}; font-size:0.8rem">{word}</span></div>'
            f'<div class="row"><span class="sub">Signal {when(r["created"])}</span><span class="tap"></span></div></summary>'
            f'<div class="sub" style="margin-top:6px">{h(r.get("name", ""))}' + (f' · evidence: {h(r["evidence"])}' if r.get("evidence") else "") + '</div>'
            f'<div style="margin:6px 0; font-size:0.88rem">{h(r["reason"])}</div>'
            f'<div class="label">The plan</div>{plan}'
            f'<div class="label">What happened</div>{you}{res or line("Result", h(r.get("note") or word))}'
            + (line("Note", h(r["note"])) if r.get("note") and res else "") + '</details>')


if page == "History":
    handled = [r for r in reversed(RECS) if status_of(r) != "pending"][:60]
    st.markdown('<div class="label">Your signals · tap one for the details</div>', unsafe_allow_html=True)
    if not handled:
        st.markdown('<div class="card sub">Nothing yet. Signals you approve or reject land here with their full details.</div>', unsafe_allow_html=True)
    for r in handled:
        st.markdown(signal_card(r), unsafe_allow_html=True)
    trades = list(reversed(A["trades"]))[:50]
    if trades:
        st.markdown('<div class="label">All paper trades</div><div class="card">' + "".join(
            f'<div class="mini"><span>{pill(t["side"])} <b>{data.code(t["ticker"])}</b> {t["shares"]} @ ${t["price"]:,.2f}<br>'
            f'<span class="sub">{when(t["time"])}{" · stop loss" if t.get("how") == "stop" else ""}</span></span>'
            f'<span>{money(t["pnl"]) if "pnl" in t else ""}</span></div>' for t in trades) + '</div>', unsafe_allow_html=True)

# ---------- Lab & Coach ----------
LAB_VERDICT = {"promising": (GREEN, "Promising: far more winners than luck explains"), "weak": (AMBER, "Weak: not clearly more than luck"),
               "none": (RED, "Nothing beat Buy and Hold")}


def coach_mark(report_id, sugg_id, status):
    try:
        reports = get("system", "coach_reports", None) or []
        for r in reports:
            if r.get("id") == report_id:
                for s in r.get("suggestions", []):
                    if s.get("id") == sugg_id:
                        s["status"] = status
        put("system", "coach_reports", reports)
    except Exception:
        st.error("Couldn't save that. Try again.")


if page == "Lab":
    st.markdown('<div class="label">Active rule</div>', unsafe_allow_html=True)
    ln = RULE.get("lab_numbers", {})
    st.markdown(f'<div class="card"><div>{h(scanner.plain(RULE))}</div><div class="sub" style="margin-top:6px">'
                f'{h(scanner.EVIDENCE.get(RULE.get("evidence", "weak"), ""))}</div>'
                + (line("Lab unseen test", f'{ln["test_return_pct"]:+.1f}% over {ln["test_trades"]} trades') if ln else "") + '</div>', unsafe_allow_html=True)
    bt = load("backtest_results", None)
    if bt and "result" in bt:
        r, bh = bt["result"], bt["buy_and_hold"]
        st.markdown('<div class="label">Backtest of the active rule</div><div class="card">'
                    + line("Practice", f'{r["practice"]["return_pct"]:+.1f}% vs VAS {bh["practice"]:+.1f}%')
                    + line("Unseen test", f'{r["test"]["return_pct"]:+.1f}% vs VAS {bh["test"]:+.1f}% ({r["test"]["trades"]} trades)')
                    + line("Luck bar", f'{bt["luck_bar_test_pct"]:+.1f}%') + line("Verdict", h(bt["verdict"]))
                    + f'<div class="sub" style="margin-top:6px">Run {when(bt["run"])}</div></div>', unsafe_allow_html=True)
    lab = load("lab_results", None)
    m = (lab or {}).get("markets", {}).get("stocks", {}).get("fees", {}).get("commsec")
    if m:
        c, bh = m["counts"], m["buy_and_hold"]
        col, word = LAB_VERDICT.get(m.get("verdict"), (GREY, ""))
        best = "".join(f'<div class="trade"><div class="row"><b>{s_["test"]["return_pct"]:+.1f}%</b><span class="sub">{s_["test"]["trades"]} trades · '
                       f'worst drop {s_["test"]["max_drop_pct"]:.0f}%</span></div><div class="sub">{h(s_["plain"])}</div></div>' for s_ in m.get("survivors", [])[:3])
        st.markdown(f'<div class="label">Strategy Lab · ASX</div><details class="card more"><summary><div class="row"><b>Run {when(lab["run"])}</b>'
                    f'<span class="tap"></span></div><div style="color:{col}; margin-top:4px; font-weight:700">{word}</div></summary>'
                    + line("Tested", f'{c["tested"]:,}') + line("Survived unseen test + luck test", f'{c["survived"]} (luck alone: about {c["expected_by_luck"]:g})')
                    + line("Buy and Hold VAS in the test period", f'{bh["test"]:+.1f}%' if bh.get("test") is not None else "n/a")
                    + (("<div class=label>Best survivors</div>" + best) if best else "") + '</details>', unsafe_allow_html=True)
    reports = load("coach_reports", [])
    rep = reports[-1] if reports else None
    if rep:
        st.markdown(f'<div class="label">Coach · {when(rep["time"])}</div><div class="card">{h(rep.get("summary", ""))}</div>', unsafe_allow_html=True)
        for s in rep.get("suggestions", []):
            area = s.get("area") or f'{s.get("bot")} ({s.get("race")})'
            st.markdown(f'<div class="card"><div class="row"><b>{h(area)}</b><span class="sub">{h(s.get("status", "new"))} · {h(s.get("confidence", ""))} confidence</span></div>'
                        f'<div style="margin-top:6px">{h(s["change"])}</div><div class="sub" style="margin-top:4px">{h(s["why"])}</div></div>', unsafe_allow_html=True)
            if s.get("status", "new") == "new":
                c1, c2 = st.columns(2)
                if c1.button("Approve", key="ca-" + s["id"], width="stretch"):
                    coach_mark(rep["id"], s["id"], "approved")
                    st.rerun()
                if c2.button("Dismiss", key="cd-" + s["id"], width="stretch"):
                    coach_mark(rep["id"], s["id"], "dismissed")
                    st.rerun()


# ---------- Crypto: live while open (refreshes every minute), its own paper account, no phone alerts ----------
@st.cache_data(ttl=55, show_spinner=False)
def crypto_bars(interval, period):
    return crypto.bars(data.CRYPTO, interval, period)


@st.cache_data(ttl=55, show_spinner=False)
def crypto_5m(tickers):
    return crypto.bars(list(tickers), "5m", "2d") if tickers else {}


def crypto_save(ca):
    ca["app_saved"] = datetime.now(timezone.utc).isoformat()
    put("system", crypto.DOC, ca)


def cp(x):
    """A crypto price in plain dollars: $150,234.50, $98.87, $0.2134."""
    return f"${x:,.2f}" if x >= 1 else f"${x:,.4f}"


@st.fragment(run_every=60)
def crypto_page():
    now = datetime.now(timezone.utc)
    rule = load("crypto_rule", None) or crypto.DEFAULT_RULE
    hourly = crypto_bars(rule["interval"], "60d")
    btc = hourly.get(data.CRYPTO_BENCH)
    btc_px = float(btc["Close"].iloc[-1]) if btc is not None and len(btc) else None
    try:
        ca = crypto.load_account(get, now, btc_px)
    except Exception:
        st.error("Couldn't load the crypto account. It retries in a minute.")
        return
    five = crypto_5m(tuple(sorted(p["ticker"] for p in ca["positions"])))
    prices = {t: float(df["Close"].iloc[-1]) for t, df in {**hourly, **five}.items() if len(df)}
    done = crypto.tick(ca, now, five, prices)
    crypto.snapshot(ca, now, btc_px)
    try:
        crypto_save(ca)
    except Exception:
        st.warning("Couldn't save just now. It retries in a minute.")
    for t in done:
        st.toast(f'{crypto.code(t["ticker"])} sold: {t["reason"]} Result {"+" if t["pnl"] >= 0 else "-"}${abs(t["pnl"]):,.2f}')

    cv, bv = crypto.value(ca), crypto.bench_value(ca, btc_px)
    nxt = (pd.Timestamp(now).floor("h") + pd.Timedelta(hours=1)).tz_convert(SYD)
    st.markdown(f'<div class="hero"><div class="row"><span class="sub">Crypto account (paper)</span><span class="sub">updated {now.astimezone(SYD).strftime("%-I:%M:%S%p").lower()}</span></div>'
                f'<div class="big">${cv:,.2f}</div><div class="row" style="margin-top:4px">'
                f'<span class="mono" style="color:{GREEN if cv >= crypto.START_CASH else RED}">{(cv / crypto.START_CASH - 1) * 100:+.2f}%</span>'
                + (f'<span class="sub">Bitcoin {(bv / crypto.START_CASH - 1) * 100:+.2f}%</span>' if bv else "") + '</div></div>'
                f'<div class="sub" style="margin:2px 2px 8px">Rule: {h(crypto.plain(rule))} {h(crypto.EVIDENCE.get(rule.get("evidence"), ""))} '
                f'CoinSpot Markets fees (0.1%) and 0.1% slippage included. New signals can appear when each hour closes (next {nxt.strftime("%-I:%M%p").lower()}).</div>',
                unsafe_allow_html=True)

    sigs, vetoed = crypto.signals(rule, hourly, ca, now)
    st.markdown('<div class="label">Signals</div>', unsafe_allow_html=True)
    if not sigs:
        st.markdown('<div class="card sub">No signal right now. This rule waits for a coin to drop 10% or more within 10 hours.</div>', unsafe_allow_html=True)
    for s in sigs:
        px = prices.get(s["ticker"], s["entry"])
        st.markdown(f'<div class="card"><div class="row"><b style="font-size:1.2rem">{crypto.code(s["ticker"])}</b>{pill("BUY")}</div>'
                    f'<div class="sub">Now about {cp(px)} · valid until {when(s["valid_until"])}</div>'
                    f'<div style="margin:6px 0; font-size:0.9rem">{h(s["reason"])}</div>'
                    + line("Buy", f'{s["shares"]:.6g} {crypto.code(s["ticker"])} · ${s["cost"]:,.2f}')
                    + line("Stop loss", f'<span style="color:{RED}">{cp(s["stop"])}</span> (-{rule["exit"]["stop"] * 100:g}%)')
                    + line("Sell by", f'{s["hold_bars"]} hours after buying' if s.get("hold_bars") else "the stop")
                    + line("Max loss incl. fees", f'${s["max_loss"]:,.2f}') + '</div>', unsafe_allow_html=True)
        if st.button(f'Buy {crypto.code(s["ticker"])} now', key="cb-" + s["id"], type="primary", width="stretch"):
            if px > s["limit"]:
                st.warning(f'The price has run to {cp(px)}, more than 1% above the signal. Skipped.')
            else:
                t, why_not = crypto.buy(ca, s, px, now)
                if t:
                    crypto_save(ca)
                    st.toast(f'Bought {t["shares"]:.6g} {crypto.code(t["ticker"])} at {cp(t["price"])} (paper).')
                    st.rerun(scope="fragment")
                else:
                    st.warning(why_not)

    due = {p["ticker"] for p in crypto.time_exits(ca, now)}
    if ca["positions"]:
        st.markdown('<div class="label">Open</div>', unsafe_allow_html=True)
    for p in list(ca["positions"]):
        mark = p.get("mark", p["entry"])
        gain = (mark - p["entry"]) * p["shares"]
        st.markdown(f'<div class="card"><div class="row"><b style="font-size:1.1rem">{crypto.code(p["ticker"])}</b>'
                    f'<span>{money(gain)} <span class="mono">({(mark / p["entry"] - 1) * 100:+.2f}%)</span></span></div>'
                    + line("Holding", f'{p["shares"]:.6g} @ {cp(p["entry"])}') + line("Now", f'{cp(mark)}') + line("Stop", f'{cp(p["stop"])}')
                    + (f'<div style="color:{AMBER}; margin-top:6px">Time is up: the rule sells now.</div>' if p["ticker"] in due else "")
                    + '</div>', unsafe_allow_html=True)
        if st.button(f'Sell {crypto.code(p["ticker"])} now', key="cs-" + p["ticker"], type="primary" if p["ticker"] in due else "secondary",
                     width="stretch"):
            t = crypto.sell(ca, p, mark, "Sold by you." if p["ticker"] not in due else "Time limit reached.", now, "approved")
            crypto_save(ca)
            st.toast(f'Sold {crypto.code(t["ticker"])}: {"+" if t["pnl"] >= 0 else "-"}${abs(t["pnl"]):,.2f} after fees (paper).')
            st.rerun(scope="fragment")

    if vetoed:
        with st.expander(f"Held back by the risk limits ({len(vetoed)})"):
            for x in vetoed:
                st.markdown(f'<div class="mini"><b>{crypto.code(x["ticker"])}</b><span class="sub">{h(" ".join(x["veto"]))}</span></div>', unsafe_allow_html=True)
    st_ = crypto.stats(ca)
    trades = list(reversed(ca["trades"]))[:30]
    st.markdown('<div class="label">Crypto trades</div><div class="card">'
                + line("Closed", f'{st_["closed"]}' + (f' · won {st_["wins"]} ({st_["win_rate"]}%)' if st_["closed"] else ""))
                + line("Profit/loss after fees", money(st_["realised"])) + line("Fees paid", f'${st_["fees"]:,.2f}')
                + "".join(f'<div class="mini"><span>{pill(t["side"])} <b>{crypto.code(t["ticker"])}</b> @ {cp(t["price"])}<br>'
                          f'<span class="sub">{when(t["time"])}{" · " + t["how"] if t.get("how") in ("stop", "target") else ""}</span></span>'
                          f'<span>{money(t["pnl"]) if "pnl" in t else ""}</span></div>' for t in trades) + '</div>', unsafe_allow_html=True)


if page == "Crypto":
    crypto_page()

# ---------- Bottom menu ----------
st.markdown("""<style>
.block-container {padding-bottom: 96px !important;}
.st-key-navbar {position: fixed; bottom: 0; left: 0; right: 0; z-index: 999; background: #0B0E0C; border-top: 1px solid #2A322C;
  padding: 8px 6px calc(8px + env(safe-area-inset-bottom));}
.st-key-navbar .stElementContainer, .st-key-navbar [data-testid="stButtonGroup"] {width: 100% !important;}
.st-key-navbar [role="radiogroup"] {display: flex !important; width: 100% !important; max-width: none !important; min-width: 100% !important; flex: 1 1 auto !important; flex-wrap: nowrap !important; gap: 0 !important;}
.st-key-navbar [role="radio"] {flex: 1 1 0 !important; width: auto !important; min-width: 0 !important; max-width: none !important; padding: 8px 0 !important; border-radius: 0 !important; clip-path: none !important;
  background: transparent !important; border: none !important; box-shadow: none !important;}
.st-key-navbar [role="radio"] * {max-width: none !important; overflow: visible !important; text-overflow: clip !important;}
.st-key-navbar [role="radio"] > div {width: 100%; justify-content: center;}
.st-key-navbar [role="radio"] p {font-size: 0.7rem !important; white-space: nowrap; color: #858D86; letter-spacing: 0; text-align: center;}
.st-key-navbar [role="radio"][aria-checked="true"] p {color: #9BFF57; text-shadow: 0 0 8px rgba(155,255,87,0.6); font-weight: 700;}
.st-key-needs button {justify-content: flex-start; text-align: left; background: #111512; border: 1px solid #2A322C; margin-bottom: 2px;
  font-family: 'Share Tech Mono', monospace; letter-spacing: 0.02em; min-height: 48px;}
.st-key-needs button p {text-align: left; width: 100%;}
</style>""", unsafe_allow_html=True)
with st.container(key="navbar"):
    st.segmented_control("Menu", PAGES, key="nav", label_visibility="collapsed",
                         format_func=lambda p: f"Signals {len(waiting)}" if p == "Signals" and waiting else p)
