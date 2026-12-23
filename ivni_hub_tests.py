"""Integration tests for the Hub / Kite adapter using a STUB Kite (no network, no keys). They prove the wiring logic and the fail-closed
behaviour; they do NOT prove that the live Kite responses match the stub - that needs the first live session (see handoff blockers)."""
import datetime as dt, os, sys, unittest
import numpy as np
import pandas as pd
from ivni_core import load_config, CANDLE
from ivni_db import IvniDB
from ivni_agent import IvniAgent
import ivni_hub as H
from ivni_tests import m1_day, T0

try:
    import risk as RISK                                    # the Hub's real Risk Engine (sits next to app.py)
except ImportError:
    RISK = None

CFG = load_config()
EXPS = [dt.date(2025, 1, 9), dt.date(2025, 1, 16)]


def inst_df(lot=75, step=50, exps=EXPS, extra_lot=None):
    rows, tok = [], 1000
    for e in exps:
        for K in range(21600, 22500, step):
            for cp in ("CE", "PE"):
                tok += 1
                rows.append(dict(instrument_token=tok, tradingsymbol=f"NIFTY{e:%y%m%d}{K}{cp}", name="NIFTY", expiry=e, strike=float(K),
                                 instrument_type=cp, lot_size=lot if not (extra_lot and K == 22000) else extra_lot))
    return pd.DataFrame(rows)


class StubKite:
    def __init__(self, inst, bid=99.5, ask=100.5, vol=5000, quote_fail=False, hist_fail=False, ts=None):
        self.inst, self.bid, self.ask, self.vol, self.qf, self.hf, self.ts = inst, bid, ask, vol, quote_fail, hist_fail, ts
        self.calls = []

    def quote(self, syms):
        self.calls.append(("quote", tuple(syms)))
        if self.qf:
            raise RuntimeError("quote down")
        return {s: dict(depth=dict(buy=[dict(price=self.bid)], sell=[dict(price=self.ask)]), volume=self.vol, timestamp=self.ts) for s in syms}

    def historical_data(self, token, a, b, interval):
        self.calls.append(("hist", token, interval))
        if self.hf:
            raise RuntimeError("hist down")
        return [dict(date=(T0 + i * CANDLE).tz_localize("Asia/Kolkata"), open=100.0, high=100.0, low=100.0, close=100.0, volume=1000) for i in range(75)]


def gate_ctx(info):
    return dict(holiday_or_feed_down=False, event_soon=False, today_net=0.0, consec_losses=0, open_total=0)


@unittest.skipIf(RISK is None, "risk.py (Hub Risk Engine) not on the path")
class T_Gate(unittest.TestCase):
    NOW = pd.Timestamp(2025, 1, 6, 9, 40, 20)

    def mk(self, ctx_fn=gate_ctx, risk_mod=None, now=None, rcfg=None):
        db = IvniDB()
        return db, H.make_central_gate(risk_mod or RISK, rcfg or {}, lambda i: dict(ctx_fn(i), is_expiry_day=False, chain_ok=True, market_open=True),
                                       db, lambda: now or self.NOW)

    def info(self, **k):
        return dict(signal_key="k1", ts=pd.Timestamp(2025, 1, 6, 9, 40), vix=15.5, vix_chg=3.5, **k)

    def test_approves_clean_context(self):
        db, g = self.mk(); self.assertEqual(g(self.info())[0], True)

    def test_vetoes_reach_the_gate(self):
        db, g = self.mk(); i = self.info(); i["vix"] = 26.0
        ok, why = g(i); self.assertFalse(ok); self.assertIn("India VIX", why)
        db, g = self.mk(); i = self.info(); i["vix_chg"] = 12.0
        self.assertFalse(g(i)[0])

    def test_hub_state_vetoes(self):
        for k, v in (("event_soon", True), ("consec_losses", 3), ("today_net", -6000.0), ("open_total", 2), ("holiday_or_feed_down", True)):
            db, g = self.mk(lambda i, k=k, v=v: dict(gate_ctx(i), **{k: v})); self.assertFalse(g(self.info())[0], k)

    def test_fail_closed_on_exception_missing_and_ambiguous(self):
        class Boom:
            @staticmethod
            def check_global(c, cfg=None): raise RuntimeError("x")
        class Amb:
            @staticmethod
            def check_global(c, cfg=None): return None
        db, g = self.mk(risk_mod=Boom); ok, why = g(self.info()); self.assertFalse(ok); self.assertIn("error", why)
        db, g = self.mk(risk_mod=Amb); ok, why = g(self.info()); self.assertFalse(ok); self.assertIn("ambiguous", why)
        db, g = self.mk(lambda i: dict(event_soon=False)); self.assertFalse(g(self.info())[0])         # context incomplete
        db, g = self.mk(); i = self.info(); i["vix"] = None; self.assertFalse(g(i)[0])
        db = IvniDB(); g2 = H.make_central_gate(RISK, {}, lambda i: None, db, lambda: self.NOW); self.assertFalse(g2(self.info())[0])

    def test_stale_signal_rejected(self):
        db, g = self.mk(now=pd.Timestamp(2025, 1, 6, 10, 30)); ok, why = g(self.info()); self.assertFalse(ok); self.assertIn("old", why)

    def test_decision_is_taken_once(self):
        db, g = self.mk(); self.assertTrue(g(self.info())[0])
        i = self.info(); i["vix"] = 30.0
        self.assertTrue(g(i)[0])                                                                         # replay returns the stored decision
        self.assertEqual(db.con.execute("SELECT COUNT(*) FROM ivni_gate_log").fetchone()[0], 1)

    def test_core_rejects_non_explicit_gate_results(self):
        from ivni_tests import run, Scripted
        n, v = m1_day()
        for bad in (lambda i: None, lambda i: (1, "x"), lambda i: (True,), lambda i: (_ for _ in ()).throw(RuntimeError("boom"))):
            cfg = load_config(overrides={"contract": {"metadata_verified": True}, "hub_gates": {"enabled": True}})
            from ivni_core import DayRunner
            db = IvniDB(); DayRunner(cfg, db, Scripted(n), hub_gate=bad).run_day(n, v, 15.0, [14.0] * 200, finalize=True)
            self.assertEqual(db.trades(), [], bad)


class T_Meta(unittest.TestCase):
    def test_verified(self):
        m = H.contract_master(inst_df(), dt.date(2025, 1, 6), CFG)
        self.assertTrue(m["verified"]); self.assertEqual((m["lot_size"], m["strike_step"], m["expiries"][0]), (75, 50.0, EXPS[0]))
        c = H.apply_contract_metadata(CFG, m)
        self.assertTrue(c["contract"]["metadata_verified"]); self.assertFalse(CFG["contract"]["metadata_verified"])      # file config untouched

    def test_unverified_cases(self):
        for df, why in ((inst_df(extra_lot=65), "lot"), (inst_df(step=100), "step"), (inst_df().iloc[0:0], "no NIFTY"),
                        (inst_df(exps=[dt.date(2024, 1, 1)]), "unexpired")):
            m = H.contract_master(df, dt.date(2025, 1, 6), CFG)
            self.assertFalse(m["verified"], why); self.assertFalse(H.apply_contract_metadata(CFG, m)["contract"]["metadata_verified"])
        self.assertFalse(H.contract_master(pd.DataFrame({"x": [1]}), dt.date(2025, 1, 6), CFG)["verified"])


@unittest.skipIf(RISK is None, "risk.py not on the path")
class T_Live(unittest.TestCase):
    NOW = pd.Timestamp(2025, 1, 6, 9, 40, 20)
    VD = {dt.date(2025, 1, 1) + dt.timedelta(days=i): 14.0 + (i % 5) * 0.1 for i in range(200)}

    def cycle(self, kite=None, inst=None, ctx=gate_ctx, db=None, now=None, vd=None, nifty=None, vix=None):
        n, v = m1_day()
        inst = inst if inst is not None else inst_df()
        kite = kite or StubKite(inst, ts=self.NOW.to_pydatetime())
        db = db or IvniDB()
        vd = dict(self.VD if vd is None else vd); vd[dt.date(2025, 1, 3)] = 15.0                       # previous close 15.0
        out = H.live_cycle(IvniAgent, db, kite, inst, CFG, RISK, {}, ctx, now or self.NOW, n if nifty is None else nifty, v if vix is None else vix, vd)
        return out, db, kite

    def test_end_to_end_paper_entry(self):
        out, db, k = self.cycle()
        self.assertTrue(out["meta"]["verified"])
        self.assertEqual([s["status"] for s in db.signals()][:1], ["ACCEPTED"], db.signals())
        pos = db.active_position(); self.assertIsNotNone(pos); self.assertEqual(pos["source"], "REAL")
        self.assertAlmostEqual(pos["entry_ref"], 100.5)                                                 # ask of the stored live snapshot
        self.assertEqual(pos["lot_size"], 75); self.assertEqual(out["card"]["status"], "OK")
        self.assertTrue(all(c[0] in ("quote", "hist") for c in k.calls))                               # read-only calls only
        self.assertEqual(db.gate_get(db.signals()[0]["signal_key"])["ok"], True)

    def test_replay_stable_after_gate_and_snapshot_stored(self):
        out, db, k = self.cycle()
        a = [(s["signal_key"], s["status"]) for s in db.signals()]
        out2, _, _ = self.cycle(db=db, kite=StubKite(inst_df(), quote_fail=True))                      # quote feed now DOWN: stored snapshot + gate still reproduce
        self.assertEqual(a, [(s["signal_key"], s["status"]) for s in db.signals()])
        self.assertIsNotNone(db.active_position())

    def test_no_snapshot_no_entry(self):
        out, db, k = self.cycle(kite=StubKite(inst_df(), quote_fail=True))
        self.assertIsNone(db.active_position()); self.assertEqual(db.signals()[0]["status"], "BLOCKED_NO_QUOTE")

    def test_crossed_or_zero_volume_or_stale_quote_rejected(self):
        for kw in (dict(bid=101.0, ask=100.0), dict(vol=0), dict(bid=0.0), dict(ts=(self.NOW - pd.Timedelta(minutes=10)).to_pydatetime())):
            kite = StubKite(inst_df(), **dict(dict(ts=self.NOW.to_pydatetime()), **kw))
            out, db, k = self.cycle(kite=kite); self.assertIsNone(db.active_position(), kw)

    def test_unverified_metadata_blocks(self):
        out, db, k = self.cycle(inst=inst_df(extra_lot=65), kite=StubKite(inst_df(extra_lot=65), ts=self.NOW.to_pydatetime()))
        self.assertFalse(out["meta"]["verified"]); self.assertIsNone(db.active_position())
        self.assertIn("unverified", db.signals()[0]["detail"])

    def test_risk_veto_blocks_and_is_logged(self):
        out, db, k = self.cycle(ctx=lambda i: dict(gate_ctx(i), event_soon=True))
        self.assertIsNone(db.active_position()); self.assertEqual(db.signals()[0]["status"], "BLOCKED_LIMIT")
        self.assertIn("event", db.signals()[0]["detail"].lower())

    def test_expiry_day_blocked_by_central_gate(self):
        e = dt.date(2025, 1, 6)
        inst = inst_df(exps=[e, dt.date(2025, 1, 13)])
        out, db, k = self.cycle(inst=inst, kite=StubKite(inst, ts=self.NOW.to_pydatetime()))
        self.assertIsNone(db.active_position()); self.assertIn("Expiry", db.signals()[0]["detail"])

    def test_missing_vix_history_blocks(self):
        out, db, k = self.cycle(vd={})                                                                  # prev close from the 01-03 key only; percentile needs history
        # no 120-session history -> only the "<12" rule exists, but M1 does not need it; entry still allowed. Remove prev close too:
        n, v = m1_day(); vd = {}
        db2 = IvniDB(); out = H.live_cycle(IvniAgent, db2, StubKite(inst_df(), ts=self.NOW.to_pydatetime()), inst_df(), CFG, RISK, {}, gate_ctx, self.NOW, n, v, vd)
        self.assertIsNone(db2.active_position())

    def test_hist_feed_down_no_trade(self):
        out, db, k = self.cycle(kite=StubKite(inst_df(), hist_fail=True, ts=self.NOW.to_pydatetime()))
        self.assertIsNone(db.active_position())

    def test_tz_aware_feed_rejected(self):
        n, v = m1_day(); n2 = n.copy(); n2.index = n2.index.tz_localize("Asia/Kolkata")
        out, db, k = self.cycle(nifty=n2)
        self.assertEqual(out["card"]["status"], "WARN"); self.assertIsNone(db.active_position())

    def test_journal_rows_once(self):
        out, db, k = self.cycle(now=pd.Timestamp(2025, 1, 6, 9, 40, 20))
        seen = set(); self.assertEqual(H.journal_rows(db, dt.date(2025, 1, 6), seen), [])               # position still open
        db.con.execute("UPDATE ivni_positions SET lock_flag=0, status='CLOSED'")
        pid = db.con.execute("SELECT id FROM ivni_positions").fetchone()[0]
        db.con.execute("INSERT INTO ivni_trades(position_id,trade_date,model,side,entry_ts,exit_ts,entry_fill,exit_fill,peak,final_stop,exit_reason,lots,lot_size,gross,charges,slippage_cost,net,trailing_was_active,source)"
                       " VALUES (?, '2025-01-06','M1','CE','2025-01-06 09:40:00','2025-01-06 10:00:00',101,90,105,75,'INITIAL_SL',1,75,-800,100,10,-900,0,'REAL')", (pid,))
        r = H.journal_rows(db, dt.date(2025, 1, 6), seen); self.assertEqual(len(r), 1); self.assertEqual(len(r[0]), len(H.JOURNAL_HEADERS))
        self.assertEqual(H.journal_rows(db, dt.date(2025, 1, 6), seen), [])

    def test_adapter_has_no_order_calls(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ivni_hub.py")).read()
        for a, b in (("place_", "order"), ("modify_", "order"), ("cancel_", "order"), ("kite.", "orders"), ("bas", "ket"), ("convert_", "position")):
            self.assertNotIn(a + b, src)                  # words are split here so the package-wide source scan in ivni_tests.py stays strict


if __name__ == "__main__":
    unittest.main(verbosity=2)
