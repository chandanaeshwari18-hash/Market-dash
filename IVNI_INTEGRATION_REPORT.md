# IVNI Agent 11 – Hub / Kite integration report (2026-12-23)

Status: **integrated for PAPER testing, entries fail-closed. NOT validated on live Kite data yet. NOT production / live-use ready.**
Base: the reviewed handoff package (70 tests, unchanged). Added: `ivni_hub.py` (adapter), `ivni_hub_tests.py` (21 tests), small additive edits to `ivni_core.py`, `ivni_db.py`, `ivni_agent.py`, `ivni_schema.sql`, and a guarded IVNI tab in `app.py`.

## 1. What was connected (handoff items 1–7)
| Item | Done | How |
|---|---|---|
| 1 Hub inspection | yes | real `app.py` (v11), `risk.py`, `hubcore.py`: naive IST timestamps (`now()` → tz stripped), Kite `historical_data` 5-min candles, Hub journal in Google Sheet |
| 2 NIFTY/VIX candles | yes | `fetch_5m` via the Hub's own `kite` object (spot token from `quote`), converted to naive IST, completed candles only. IVNI-specific extra calls: NIFTY 5m, VIX 5m, VIX daily (once/day), option 5m bars, one `quote` for depth; throttled to once per 30 s |
| 3 Central Risk Engine | yes | `make_central_gate` calls the Hub's real `risk.check_global` (market open, feed, option-chain freshness, NIFTY expiry day, VIX ≥ 25 or +10%, event ≤ 4 h, Hub daily loss, consecutive losses, no entry before 09:30 / after 14:30, open positions ≤ 2). **Fail-closed:** exception, missing context key, non-list result, `None`, stale signal (> 10 min old) → rejection. The core additionally rejects anything except an explicit `(True, reason)`. Decision is stored once per signal (`ivni_gate_log`) so a replay can never flip it |
| 4 Contract metadata | yes, for today | `contract_master()` reads lot size, expiries, strike step from Kite's NFO instrument master; `verified` only if lot size unique, an unexpired expiry exists and the strike step equals the configured 50. The file config stays `metadata_verified=false`; the verified flag is set only on an in-memory copy for today's session, with source + date. Date-effective history for old backtests is NOT provided by this (see blockers) |
| 5 Real quotes | yes | entry needs a stored fresh (≤ 90 s) two-sided quote with bid > 0, ask ≥ bid, volume > 0 (taken from Kite depth at decision time) plus valid option candle; otherwise `BLOCKED_NO_QUOTE`. Proxy data stays labelled PROXY |
| 6 Persistence / restart | partly | lock + counters persisted in SQLite; prior-session open lock → recovery warning and entries blocked (handoff hardening); replay is deterministic and idempotent; closed trades are copied to Sheet tab `IVNI_journal` (skip duplicates). **Streamlit Cloud disk is temporary**: after an app restart the day's SQLite is gone, and an open trade is not recoverable (stale old signals are rejected by the 10-minute rule, so nothing is re-entered). |
| 7 Tests | yes | 70 + 21 tests pass, no existing test weakened; the source scan for order-placement calls covers the new adapter too |

## 2. Rules that are now effectively ON because Central Risk Engine approval is mandatory (your decision needed)
These were "proposals" before. Since the PDF says approval is mandatory and the Hub's engine is the only engine, they now apply to IVNI:
1. No new entry after **14:30** (was A-12/P-2) and none before **09:30**.
2. **NIFTY expiry day is blocked** (was P-6, "allowed").
3. **India VIX ≥ 25 or +10% on the day blocks entries.** This will suppress Model 1 on exactly the biggest VIX-up days.
4. **High-impact event within 4 hours blocks entries.**
5. The Hub's 1% daily-loss rule uses Hub net + IVNI net combined; IVNI still keeps its own 0.75% / 2 trades / 2 losses rules.
6. IVNI uses only `check_global`. `check_trade` (min reward:risk 2, stop ≤ 40% of premium) is **not** applied because IVNI has no fixed target by design.
If you want any of 1–4 removed for IVNI, say which; that is a deliberate rule change and I will not do it silently.

## 3. Fail-closed matrix (each row has a test)
unverified/ambiguous lot size · strike-step mismatch · no NIFTY contracts · quote feed down · crossed / zero bid / zero volume / stale quote · option history feed down · VIX history missing · tz-aware feed · risk context incomplete · risk engine exception · ambiguous risk result · stale signal · expiry day · event within 4 h · VIX ≥ 25 or +10% · Hub losses/net/open-position limits · prior-session lock · missing gate callback.

## 4. Remaining blockers (unchanged from the handoff unless stated)
1. **Not run against live Kite.** The stub matches the Kite fields I know (`depth.buy/sell[0].price`, `volume`, `timestamp`, `instrument_token`, `historical_data` rows with tz-aware dates). First live session may reveal differences (e.g. quote `timestamp` format). A failure then means "no entry", never a wrong entry.
2. **Historical, date-effective metadata** (lot size / expiry weekday for every backtest date) is still unverified placeholders → backtests over past years remain `PROXY` or need vendor data.
3. **Expired-option historical premiums** (real, with bid/ask): not available from Kite as far as I know; vendor not selected or verified.
4. **Two-year backtest and 30 paper sessions** not done. Nothing here is evidence of profitability.
5. **Operational:** restart recovery of an open trade (temporary disk), Sheet journal untested against the real Sheet, rate limits under load, timestamps of the first live quotes.
6. Capital for IVNI is ₹15 lakh paper (needed by the 0.25% rule); not changed.

## 5. Files to upload (runtime) and what changes in the app
Upload to the repo root: `app.py` (3 existing lines changed + 2 new blocks, nothing else), `ivni_core.py`, `ivni_db.py`, `ivni_agent.py`, `ivni_hub.py`, `ivni_schema.sql`, `ivni_config.json`. Existing agents / `risk.py` / `hub.py` / `sheets_log.py` are untouched. If the IVNI files are missing or fail to load, the app runs exactly as before and the IVNI tab shows the reason. Optional (offline use): `ivni_backtest.py`, `ivni_synth.py`, `ivni_fetch_history.py`, tests.
Rollback: re-upload the previous `app.py`.
