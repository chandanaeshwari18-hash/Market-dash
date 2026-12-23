"""Agent 11 - IVNI report card for the Central Hub. READ-ONLY, PAPER ONLY. Not wired into app.py (awaiting your approval).
The agent replays today's completed candles through the deterministic DayRunner on every call, so a Streamlit rerun cannot lose
the position / lock / counters, and replay never creates duplicates (signal_key is unique, the day is purged before replay)."""
import pandas as pd
from ivni_core import DayRunner, BsProxyProvider, CANDLE, at, load_config
from ivni_db import IvniDB

try:                                    # use the Hub's card format when hubcore.py sits next to this file
    from hubcore import card as _hub_card
except Exception:                       # standalone fallback with the same keys
    def _hub_card(agent, subject, status, summary, findings=None, score=None, data_asof=None, quality="OK"):
        return dict(agent=agent, subject=subject, status=status, summary=summary, findings=findings or [],
                    score=score, data_asof=data_asof, quality=quality)

NAME = "IVNI - India VIX & NIFTY Intelligence Agent (Agent 11)"


class IvniAgent:
    def __init__(self, cfg=None, db_path=":memory:", provider=None, stale_minutes=10, hub_gate=None, db=None):
        self.cfg = cfg or load_config()
        # The strategy PDF makes Central Risk Engine approval mandatory. Enforce
        # that rule in the Hub adapter even if the standalone research config
        # leaves the gate disabled for offline mechanics tests.
        self.cfg = {**self.cfg, "hub_gates": {**self.cfg.get("hub_gates", {}), "enabled": True}}
        self.db = db if db is not None else IvniDB(db_path)
        self.provider, self.stale, self.hub_gate = provider, stale_minutes, hub_gate

    def evaluate(self, nifty_5m, vix_5m, vix_prev_close, vix_hist_daily, now):
        """nifty_5m / vix_5m: 5-min candles indexed by candle START (IST, naive). now: naive IST timestamp."""
        now = pd.Timestamp(now)
        active = self.db.active_position()
        if active is not None and str(active["trade_date"]) != str(now.date()):
            return dict(card=_hub_card(NAME, "NIFTY", "WARN",
                        "Prior-session position lock remains active; manual recovery required; new entries blocked",
                        [f"Locked position id={active['id']} trade_date={active['trade_date']} status={active['status']}"],
                        quality="RECOVERY_REQUIRED"),
                        detail={"state": "DATA_ERROR", "recovery_required": True, "position_id": active["id"]})
        # The agent contract uses naive IST timestamps. Reject timezone-aware/mixed feeds
        # rather than silently comparing incompatible clocks.
        for label, frame in (("NIFTY", nifty_5m), ("VIX", vix_5m)):
            if frame is not None and len(frame) and getattr(frame.index, "tz", None) is not None:
                return dict(card=_hub_card(NAME, "NIFTY", "WARN", f"{label} timestamps must be naive IST", quality="INVALID"), detail={"state": "DATA_ERROR"})
        done = lambda df: df[df.index + CANDLE <= now] if df is not None and len(df) else df
        n, v = done(nifty_5m), done(vix_5m)
        n = n[n.index.date == now.date()] if n is not None and len(n) else n
        v = v[v.index.date == now.date()] if v is not None and len(v) else v
        if n is None or len(n) == 0:
            return dict(card=_hub_card(NAME, "NIFTY", "NA", "No completed 5-minute candle yet today", quality="INCOMPLETE"), detail={})
        asof = n.index[-1] + CANDLE
        in_session = at(now, self.cfg["session"]["open"]) <= now <= at(now, "15:30")
        v_asof = (v.index[-1] + CANDLE) if v is not None and len(v) else None
        stale = in_session and ((now - asof) > pd.Timedelta(minutes=self.stale) or v_asof is None or (now - v_asof) > pd.Timedelta(minutes=self.stale))
        prov = self.provider or BsProxyProvider(nifty_5m, vix_5m, self.cfg)
        out = DayRunner(self.cfg, self.db, prov, hub_gate=self.hub_gate).run_day(n, v, vix_prev_close, vix_hist_daily)
        d, st = now.date(), out["state"]
        cnt = out["counters"]
        reg = out["regime"] or {}
        sigs = self.db.signals(d)
        pos = out["position"]
        F = [f"State: {st}", f"VIX regime: {reg.get('regime')} - {reg.get('reason')}",
             f"Trades today {cnt['trades']}/{self.cfg['risk']['max_trades_day']}, realized net {cnt['realized']:.0f}, consecutive losses {cnt['consec_losses']}"]
        if pos is not None:
            F.append(f"OPEN {pos.model} {pos.side} {pos.strike:.0f} {pos.expiry} lots {pos.lots}: entry {pos.entry_fill:.2f}, stop {pos.sl:.2f}, "
                     f"peak {pos.peak:.2f}, trailing {'ON' if pos.activated_ts else 'off'}, index invalidation {pos.idx_invalid:.1f}")
        if out["pending"]:
            p = out["pending"]
            F.append(f"Setup waiting for next-candle confirmation: {p['model']} {p['side']} beyond {p['level']:.1f}")
        for s in sigs[-5:]:
            F.append(f"signal {s['trigger_ts'][11:16]} {s['model']} {s['side']} -> {s['status']}" + (f" q={s['quality']}" if s["quality"] else ""))
        if prov.source == "PROXY":
            F.append("Option premiums are a PROXY (Black-Scholes on VIX). Not real fills.")
        status = "WARN" if (st == "DATA_ERROR" or stale) else "OK"
        quality = "STALE" if stale else ("INVALID" if st == "DATA_ERROR" else "OK")
        last_q = next((s["quality"] for s in reversed(sigs) if s["quality"] is not None), None)
        summ = f"{st} | regime {reg.get('regime')} | trades {cnt['trades']}/{self.cfg['risk']['max_trades_day']}"
        if stale:
            summ += f" | data is {(now - asof).total_seconds() / 60:.0f} min old: NO NEW ENTRIES"
        return dict(card=_hub_card(NAME, "NIFTY", status, summ, F, last_q, asof, quality),
                    detail=dict(state=st, counters=cnt, regime=reg, signals=sigs, stale=bool(stale)))
