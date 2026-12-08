"""Iron Paw app: paper-trading terminal for ASX shares. Reads what the engine saved; writes only your Approve/Reject
decisions and Coach approvals. No login for now (it's a private link), and your real CommSec holdings are not shown.
"""
import html
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

import account
import data
import risk
import scanner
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


# ---------- Header ----------
open_now = asx_open(NOW)
st.markdown(f'<div class="row" style="justify-content:flex-start; gap:10px; margin-bottom:6px">{BEAR_SVG}<div><div class="brand">{APP_NAME}</div>'
            f'<div class="sub">{NOW.astimezone(SYD).strftime("%a %d %b, %H:%M")}</div></div>'
            f'<span class="chip" style="margin-left:auto">PAPER</span></div>'
            f'<div class="chips"><span class="chip"><span class="dot" style="background:{GREEN if open_now else GREY}"></span>'
            f'ASX {"open" if open_now else "closed"}</span><span class="chip">Prices delayed about 20 min</span></div>', unsafe_allow_html=True)

if A is None:
    st.markdown('<div class="card">The paper account starts on the engine&#39;s next run (every few minutes). Check back shortly.</div>', unsafe_allow_html=True)
    st.stop()

waiting = [r for r in RECS if status_of(r) == "pending"]
home, sig, pos, hist, lab_tab = st.tabs(["Home", f"Signals ({len(waiting)})" if waiting else "Signals", "Positions", "History", "Lab & Coach"])

# ---------- Home ----------
with home:
    v = account.value(A)
    last_b = next((x["b"] for x in reversed(A.get("history", [])) if x.get("b")), None)
    vas = account.pct(last_b) if last_b else None
    st.markdown(f'<div class="hero"><div class="sub">Account value</div><div class="big">${v:,.2f}</div>'
                f'<div class="row" style="margin-top:6px">{money(v - account.START_CASH)} <span class="mono">({account.pct(v):+.2f}%)</span>'
                f'<span class="sub" style="margin-left:auto">from ${account.START_CASH:,.0f}</span></div>'
                + (f'<div class="sub" style="margin-top:4px">Buy and Hold VAS: {vas:+.2f}%</div>' if vas is not None else "") + '</div>',
                unsafe_allow_html=True)
    hh = A.get("history", [])
    if len(hh) > 1:
        df = pd.DataFrame(hh)
        df["t"] = pd.to_datetime(df["t"]).dt.tz_convert(SYD)
        fig = go.Figure()
        if df["b"].notna().any():
            fig.add_scatter(x=df["t"], y=df["b"], name="Buy and Hold VAS", line=dict(color=GREY, width=1.5, dash="dot"))
        fig.add_scatter(x=df["t"], y=df["v"], name="Iron Paw", line=dict(color=GREEN, width=2))
        grid = dict(gridcolor="#1A201C", zeroline=False)
        fig.update_layout(height=220, margin=dict(l=6, r=6, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font=dict(color="#858D86", size=11), legend=dict(orientation="h", y=1.1, x=0), hovermode="x unified",
                          xaxis=grid, yaxis=dict(tickprefix="$", **grid))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    day = account.day_change(A, NOW)
    big = max((p["shares"] * p.get("mark", p["entry"]) for p in A["positions"]), default=0)
    st.markdown(f'<div class="kpis"><div class="kpi"><div class="sub">Waiting for you</div><div class="num">{len(waiting)} signal{"s" if len(waiting) != 1 else ""}</div></div>'
                f'<div class="kpi"><div class="sub">Open positions</div><div class="num">{len(A["positions"])}</div></div>'
                f'<div class="kpi"><div class="sub">Cash</div><div class="num">${A["cash"]:,.2f}</div></div>'
                f'<div class="kpi"><div class="sub">Today</div><div class="num">{money(day)}</div></div></div>'
                f'<div class="label">Risk today</div><div class="card">'
                + line("Daily loss limit", f'${max(-day, 0):,.0f} of ${SETTINGS["daily_loss_limit_pct"] / 100 * v:,.0f} used')
                + line("Biggest position", f'{big / v * 100:.0f}% <span class="sub">(max {SETTINGS["max_position_pct"]:g}%)</span>')
                + line("Risk per trade", f'{SETTINGS["risk_per_trade_pct"]:g}% of the account')
                + line("Fees paid so far", f'${A["fees_paid"]:,.2f}') + '</div>', unsafe_allow_html=True)

# ---------- Signals ----------
with sig:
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
with pos:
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


with hist:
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


with lab_tab:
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
