# Iron Paw: status

Paper-trading terminal for ASX shares. Pretend money only, no broker, no real orders. Every trade needs Ty's Approve in the app;
the only automatic sale is a stop loss (the conditional order Ty sets in CommSec).

## How it fits together (rework, 8 Dec 2026)
One job per agent; each hands its output to the next and none can do another's job.

| Agent | File | Job | AI |
|---|---|---|---|
| Data | `data.py` | yfinance prices (delayed ~20 min), market clock, the 30-share list, VAS benchmark | no |
| Scanner | `scanner.py` | each trading evening after 4:30pm Sydney, applies the active Strategy Lab rule and drafts BUY/SELL recommendations | no |
| Risk | `risk.py` | sizes each draft (risk per trade %) and vetoes any that break the limits; never creates trades | no |
| Account | `account.py` | the A$10,000 paper account: fills, CommSec fees, 0.1% slippage, stops, VAS buy and hold, history | no |
| Notifier | `notify.py` | ntfy alert per recommendation (agreed format, fees included, CommSec steps, Open Iron Paw / Open CommSec buttons) + one daily summary | no |
| Lab | `strategy_lab.py` | Saturday: tests 8,208 ASX rule combinations with a luck test | no |
| Backtest | `backtest.py` | Sunday: replays the active rule on ~6 years with the lab engine, vs VAS and a luck bar | no |
| Coach | `coach.py` | Sunday night: weekly plain-English review, up to 3 suggestions to approve/dismiss; never trades | Sonnet |
| Engine | `alerter.py` | every 5 minutes: applies decisions, fills approved trades while the ASX is open, runs stops, triggers the evening scan, saves, alerts | no |
| App | `dashboard.py` | Home, Signals (Approve/Reject), Positions, History, Lab & Coach. Writes only `system/decisions` and Coach approvals | no |

Supabase (owner `system`): `ironpaw_account`, `recommendations`, `decisions` (app only), `settings` (optional, risk.DEFAULTS otherwise),
`active_rule` (optional, scanner.DEFAULT_RULE otherwise), `backtest_results`, `lab_results`, `coach_reports`.
Old data (`paper_account` from the first paper bot, `race_stocks`, `race_crypto`, `hall_of_fame`, `shadow_log`, holdings) is left in Supabase, unused.

### Recommendation flow
1. Evening scan on finished daily bars -> draft -> risk check -> `pending` + phone alert (vetoed drafts are listed in the app, never alerted).
2. Ty taps Approve/Reject (valid until the next trading day's 4pm). A ticker isn't re-recommended within 7 days.
3. Approved BUY fills at the delayed market price while the ASX is open, only up to the limit (entry + 2%); re-checked by risk at fill time.
4. Stops (fixed or trailing) sell by themselves on 5-minute bars. Take-profit and time exits come as SELL recommendations to approve.

### Active rule (scanner.DEFAULT_RULE): ON again 8 Dec 2026 (practice, unproven)
From the Strategy Lab run of 5 Dec 2026, the best ASX survivor that doesn't need Bitcoin data: buy when RSI(14) is under 35, stop 5%,
no target, no time limit. Lab: practice +52.3% (30 trades), unseen test +66.45% (17 trades, worst drop 15.3%). Lab verdict for ASX
overall: **weak** (5 survivors vs ~4.9 by luck). Every signal says so.
Backtest on real prices (8 Dec, Jun 2021 to Dec 2026): practice +3.95% vs VAS +23.75% (46 trades, win rate 8.7%, worst drop 49.6%);
unseen test +60.3% vs VAS +19.41% (17 trades, win rate 23.5%), luck bar +58.0%. Verdict: does not hold up (fails practice).
A few big winners carry it; treat as unproven.
ASX-only lab rerun (8 Dec, start 6 days later): 0 survivors of 8,208; Buy and Hold VAS +23.8% practice, +19.6% test. Buy signals are
paused (`paused: True`); take-profit/time exits and stops still run. Widened search (8 Dec): the lab and scanner now use the ASX 200 (`data.UNIVERSE`, 199 codes, today's members, so some survivorship
bias), up to 12 years of history, a sturdiness test (beat VAS from 8+ of 10 start dates in practice and test), and a new monthly momentum
rotation family (18 variants, own simulator, random-pick luck copies, rebalance-day sturdiness). Calibrated on made-up prices: noise gave
0 sturdy rotations, a planted edge gave 12.
LAB BUG FIXED 8 Dec: same-day entries were ordered by exit day (peeking at the future), which favoured quick take-profit trades.
Every lab result before 8 Dec (ASX and crypto) was inflated by it; it exploded with 200 shares (+5,185% practice). Ties now use a
neutral hash of share + day (test: LabNoPeeking). Also added a point-in-time tradeability filter (price $1+, 60-day median turnover
$5M+ a day) to every lab rule, the rotation and the live scanner, to limit survivorship bias from using today's ASX 200 list.
Corrected wide run (8 Dec; ASX 200, Jun 2015 to Dec 2026, split Jul 2023): rule grid 2 survivors of 8,208 (luck alone ~4), 0 sturdy;
rotation 0 of 18 survived (the best made +152% on the test but -15% in practice, worst drop 55%). Buy and Hold VAS: +76.8% practice,
+39.4% test. Conclusion: no sturdy rule beats holding VAS on ASX shares.
Ty chose to switch signals back ON for practice (paper money). New rule: buy an ASX 200 share in an uptrend (above its 20-day, 20-day
above the 50-day and rising) when it dips back to within 2% of its 20-day; stop 5%, trailing stop 20%, no target, no time limit. Lab
(corrected): practice +235.9% (87 trades) vs VAS +76.8%; test +84.1% (36 trades, worst drop 11%) vs VAS +39.4%; failed sturdiness
(test wins from 7 of 10 start dates). Every signal is labelled "unproven, practice only". The alert tells Ty to set a 5% stop, then
swap to a 20% trailing stop once the price is ~19% up.

### Risk defaults (risk.DEFAULTS)
1% of the account at risk per trade (fees included), max 25% in one share, max 4 open (incl. waiting), max 50% in one sector,
no new buys after a 3% down day or while 15% below the peak, no trade if fees > 2%, limit = entry + 2%.

## Done
- 9 Dec (night): max open positions 4 -> 6 (Ty's request). Tested ranking signals best first (3-month rise, `lab.rank_score`,
  lab `G["rank"]="momentum"`) with `python backtest.py --compare`: list order 4 slots test +82.9% (holds up); best first 4 slots +32.9%
  (fails); list order 6 slots +60.4% (holds up, but less than 4); best first 6 slots +17.0% (fails). VAS test +38.3%.
  Ranking is therefore OFF in the scanner (list order, as tested). 6 slots kept for now; Ty to decide 4 vs 6. Android app checks
  `version.json` on the apk branch at launch and offers the newer APK (Update / Later). Tests: best signal gets the last slot.
- 9 Dec: GitHub was starting the */5 engine runs hours late (none in market hours), so approved buys sat unfilled. alerter.py --loop now keeps a run going every 5 min from 9:55am to 4:50pm Sydney on weekdays (max ~5h45m; the next queued run carries on). Tests: BusyWindow.
- 8 Dec 2026 (evening): Crypto section (`crypto.py`, Crypto page): its own A$5,000 paper account vs Buy and Hold Bitcoin, live while
  the app is open (refreshes every minute, `st.fragment(run_every=60)`), no phone alerts. Rule = best sturdy survivor of the lab's
  new 1-hour crypto market: buy a coin after a 10%+ drop over 10 hourly bars; stop 5%; sell after 8 hours. Lab: practice +6.87% (89
  trades) vs BTC -32.9%; test +7.17% (27 trades, worst drop 2.8%) vs BTC -35.4%; 68 survivors vs ~8.8 by luck, sturdy. Small edge in a
  falling market. CoinSpot Markets 0.1% fee + 0.1% slippage. Tap "Buy now" fills at once (skipped if the price ran >1% above the
  signal); stops fill from 5-minute bars (by the app while open, by the 5-minute engine otherwise: `alerter.run_crypto`, which stays
  out while the app saved in the last 3 min); "Sell now" any time, and highlighted at the 8-hour limit. Limits: 1% risk per trade,
  25% max per coin, 4 open, 5% daily loss limit, 15% loss brake. The lab now also tests `crypto_15m` (60 days) and `crypto_1h`
  (2 years) markets with intraday exits (`--markets` to run a subset; partial runs keep the other markets' results).
- Home redesigned (option B, "Needs you first"): tap rows for waiting signals and lock-in-profit, one-line value vs VAS, holdings,
  a Crypto row. Fixed bottom menu (Home, Signals, Crypto, Positions, History, Lab) via `st.segmented_control`; risk panel moved to
  Positions. Checked with real Streamlit screenshots on GitHub (real crypto prices).
- 8 Dec 2026: Android app (APK) in `android/`: a full-screen WebView onto the Streamlit app, bear icon, fixed signing key (`android/ironpaw.keystore`,
  so updates install over the top), built by `.github/workflows/apk.yml` onto the `apk` branch. Download:
  https://github.com/hintzt-beep/asx-hub/raw/apk/IronPaw.apk. It answers `ironpaw://open`, which the alerts' "Open Iron Paw" button uses.
  Don't share it until logins exist: it contains the app link and the app has no login.
- 8 Dec 2026: History tab lists every handled signal; tap for the plan, your decision time, the fill, and the open or closing result.
  Instant phone alerts for stop-loss/trailing-stop sales ("SOLD") and when the trailing stop takes over ("LOCK IN PROFIT", once per
  position), with CommSec steps. Sells now carry the buy's rec_id.
- 8 Dec 2026, Phase 1 of the rework: removed crypto (race, lab, backtest, Coach), the Insiders tab, the login, the multi-bot race,
  bots, Coach's Picks, Hall of Fame, the shadow bot and the AI risk manager; added the modules above and a single A$10,000 account
  vs Buy and Hold VAS; interim app screens.
- Before Dec: cloud setup (Supabase, GitHub Actions, Streamlit Cloud), Strategy Lab, neo punk look (acid green #9BFF57, cut-corner
  panels, Chakra Petch / Share Tech Mono, robot bear). Full history is in git.

## Gmail agent (separate from Iron Paw: `gmail_agent/`, `.github/workflows/gmail.yml`)
- Rule-based, no AI: reads headers and labels only (never bodies). Scope `gmail.modify` (never permanent delete). Setup: `gmail_agent/SETUP.md`; login via `connect-gmail.bat` on Ty's PC (`C:\Users\User\trading-dashboard\gmail-setup`).
- Sorts mail into `Agent/<category>` labels plus `Agent/Needs action`, `Agent/Needs reply`, `Agent/Review`.
- Increment 4 (10 Dec): goal "never lose an important email". `Agent/Important` = protected senders (bank, bills, work, security), urgent, needs reply, people Ty has emailed (from Sent mail, stored as sha256 hashes in Supabase `Ty/gmail_contacts`, refreshed weekly), starred, or Gmail-important non-marketing. Spam rescue: recent Spam checked every run; moved back to Inbox with `Agent/Rescued from spam` only if from a protected sender's real domain with DMARC pass, or a verified contact. Never re-rescues mail Ty put back in Spam. Daily 7am ntfy summary (NTFY_TOPIC_TY): important list, needs action/reply, rescues; tells the phone if the Gmail login has expired. Schedule: every 30 min `run` (labels + rescue), 7am `digest`; scheduled runs change Gmail only when repo variable `GMAIL_DRY_RUN` = 0. Every change logged first in Supabase `Ty/gmail_audit`; `undo` reverses labels and rescues. Deliberately not built: deleting, archiving, auto-moving to Spam, sending replies.
- Labels applied once by hand on 25 Oct (36 labels). Paused 26 Oct to 10 Dec, so the Google login (Testing mode, 7-day expiry) needs renewing: publish the app to Production, re-run connect-gmail.bat, update GMAIL_REFRESH_TOKEN.
- Tests: 121 Gmail checks (`python -m unittest tests.test_actions tests.test_classifier tests.test_gmail_agent tests.test_important`).

## Tests
- `python -m unittest discover -s tests -t .` : `tests/test_ironpaw.py` covers fees, sizing, every risk veto, the scanner (signal,
  unfinished bar ignored, repeat suppression, target/time exits), the engine end to end (scan -> alert -> approve -> limit wait -> fill
  -> stop-out -> summary once; reject; expiry; no scan before the close), alert buttons, and the backtest on made-up prices.
- Real prices can't be reached from the dev sandbox, so real-price checks and app screenshots run on GitHub (`ui-check` branch).
  8 Dec: 95 tests pass on GitHub; engine, scanner (all 31 tickers had data, no signal that day) and backtest ran on real prices against a
  fake database; every app tab rendered with no errors at phone width, and Approve worked.

## Next steps
- Phase 2: screens as in the approved mock-up (bottom nav, Settings screen for the risk limits, risk/reward bar).
- Alert buttons open the Android app via ironpaw://open (no secret needed; `IRONPAW_URL` would override it with a web link).
- Choosing a new active rule from the lab is manual for now (write `system/active_rule`).
- Rotate the Supabase key (exposed in chat earlier).
