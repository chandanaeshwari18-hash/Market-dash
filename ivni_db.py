"""IVNI (Agent 11) storage. SQLite only, paper trading only. The one-active-trade lock is enforced HERE by a
partial unique index (see ivni_schema.sql), so even a bug in the strategy code cannot open two positions."""
import os, sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))


class LockError(Exception):
    """Raised when a second open position is attempted while one is active."""


class IvniDB:
    def __init__(self, path=":memory:", schema=None):
        self.con = sqlite3.connect(path, check_same_thread=False)   # Streamlit reruns arrive on different threads
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        schema_path = schema or os.path.join(HERE, "ivni_schema.sql")
        with open(schema_path, "r", encoding="utf-8") as f:
            self.con.executescript(f.read())
        self.con.commit()

    def close(self):
        """Close the SQLite connection; safe to call more than once."""
        if getattr(self, "con", None) is not None:
            self.con.close()
            self.con = None

    # ---- audit ----------------------------------------------------------
    def audit(self, ts, event, detail=""):
        self.con.execute("INSERT INTO ivni_audit_logs(ts,event,detail) VALUES (?,?,?)", (str(ts), event, str(detail)))
        self.con.commit()

    # ---- market data ----------------------------------------------------
    def save_candles(self, table, df):
        assert table in ("nifty_candles", "vix_ticks")
        cols = ["open", "high", "low", "close"]
        rows = [(str(i), *[None if c not in df.columns else float(r[c]) for c in cols]) for i, r in df.iterrows()]
        self.con.executemany(f"INSERT OR REPLACE INTO {table}(ts,open,high,low,close) VALUES (?,?,?,?,?)", rows)
        self.con.commit()

    def save_regime(self, ts, trade_date, r):
        self.con.execute("INSERT OR REPLACE INTO vix_regimes(ts,trade_date,vix_now,vix_prev_close,chg_pct,ups,downs,p25,regime,reason)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (str(ts), str(trade_date), r.get("vix_now"), r.get("prev_close"), r.get("chg_pct"),
                          r.get("ups"), r.get("downs"), r.get("p25"), r["regime"], r.get("reason")))

    def save_option_bars(self, df, expiry, strike, cp, source):
        rows = []
        for ts, r in df.iterrows():
            g = lambda k: float(r[k]) if k in df.columns and r[k] == r[k] else None
            rows.append((str(ts), str(expiry), float(strike), cp, g("open"), g("high"), g("low"), g("close"),
                         g("bid"), g("ask"), g("volume"), source))
        self.con.executemany("INSERT OR REPLACE INTO ivni_option_quotes(ts,expiry,strike,cp,open,high,low,close,bid,ask,volume,source)"
                             " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)

    # ---- signals (duplicate prevention) --------------------------------------
    def insert_signal(self, key, trade_date, model, side, level, level_kind, trigger_ts, status="PENDING", detail=""):
        """Returns the new signal id, or None when this signal_key already exists (duplicate)."""
        try:
            cur = self.con.execute("INSERT INTO ivni_signals(signal_key,trade_date,model,side,level,level_kind,trigger_ts,status,detail)"
                                   " VALUES (?,?,?,?,?,?,?,?,?)",
                                   (key, str(trade_date), model, side, float(level), level_kind, str(trigger_ts), status, detail))
            self.con.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def update_signal(self, sid, status, confirm_ts=None, quality=None, detail=None):
        self.con.execute("UPDATE ivni_signals SET status=?, confirm_ts=COALESCE(?,confirm_ts), quality=COALESCE(?,quality),"
                         " detail=COALESCE(?,detail) WHERE id=?",
                         (status, None if confirm_ts is None else str(confirm_ts), quality, detail, sid))
        self.con.commit()

    # ---- the lock ---------------------------------------------------------
    def active_position(self):
        return self.con.execute("SELECT * FROM ivni_positions WHERE lock_flag=1").fetchone()

    def open_position(self, p):
        try:
            cur = self.con.execute(
                "INSERT INTO ivni_positions(signal_id,trade_date,model,side,expiry,strike,lot_size,lots,entry_ts,entry_ref,entry_fill,"
                "sl,activation,trail_dist,peak,idx_invalid,status,lock_flag,source) VALUES "
                "(:signal_id,:trade_date,:model,:side,:expiry,:strike,:lot_size,:lots,:entry_ts,:entry_ref,:entry_fill,"
                ":sl,:activation,:trail_dist,:peak,:idx_invalid,'ACTIVE_LOCKED',1,:source)", p)
            self.con.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError as e:
            if "lock_flag" in str(e) or "uq_one_active_position" in str(e):
                raise LockError("an active IVNI position already exists") from e
            raise

    def update_position(self, pid, status, sl, peak):
        self.con.execute("UPDATE ivni_positions SET status=?, sl=?, peak=? WHERE id=?", (status, sl, peak, pid))
        self.con.commit()

    def close_position(self, pid, t):
        """Write the closed trade and release the lock in ONE transaction."""
        with self.con:
            self.con.execute("UPDATE ivni_positions SET status='CLOSED', lock_flag=0, sl=?, peak=? WHERE id=?",
                             (t["final_stop"], t["peak"], pid))
            self.con.execute(
                "INSERT INTO ivni_trades(position_id,trade_date,model,side,entry_ts,exit_ts,entry_fill,exit_fill,peak,final_stop,exit_reason,"
                "lots,lot_size,gross,charges,slippage_cost,net,trailing_was_active,source) VALUES "
                "(:position_id,:trade_date,:model,:side,:entry_ts,:exit_ts,:entry_fill,:exit_fill,:peak,:final_stop,:exit_reason,"
                ":lots,:lot_size,:gross,:charges,:slippage_cost,:net,:trailing_was_active,:source)", dict(t, position_id=pid))

    # ---- counters used by the daily limits ----------------------------------------
    def day_counters(self, trade_date, source=None):
        q = "SELECT net, exit_ts FROM ivni_trades WHERE trade_date=?" + (" AND source=?" if source else "") + " ORDER BY exit_ts"
        rows = self.con.execute(q, (str(trade_date), source) if source else (str(trade_date),)).fetchall()
        nets = [r["net"] for r in rows]
        losses = 0
        for n in reversed(nets):
            if n < 0:
                losses += 1
            else:
                break
        return dict(trades=len(nets), realized=sum(nets), consec_losses=losses, last_exit=rows[-1]["exit_ts"] if rows else None)

    def used_levels(self, trade_date, side):
        rows = self.con.execute("SELECT level FROM ivni_signals WHERE trade_date=? AND side=? AND status='ACCEPTED'",
                                (str(trade_date), side)).fetchall()
        return [r["level"] for r in rows]

    def trades(self, source=None):
        q = "SELECT * FROM ivni_trades" + (" WHERE source=?" if source else "") + " ORDER BY exit_ts"
        return [dict(r) for r in self.con.execute(q, (source,) if source else ())]

    def signals(self, trade_date=None):
        q = "SELECT * FROM ivni_signals" + (" WHERE trade_date=?" if trade_date else "") + " ORDER BY id"
        return [dict(r) for r in self.con.execute(q, (str(trade_date),) if trade_date else ())]

    def purge_day(self, trade_date, source):
        """Deterministic replay support: remove one session's rows for one source before it is replayed (idempotent, no duplicates)."""
        d = str(trade_date)
        with self.con:
            self.con.execute("DELETE FROM ivni_trades WHERE trade_date=? AND source=?", (d, source))
            self.con.execute("DELETE FROM ivni_positions WHERE trade_date=? AND source=?", (d, source))
            self.con.execute("DELETE FROM ivni_signals WHERE trade_date=? AND id NOT IN (SELECT signal_id FROM ivni_positions)", (d,))
            self.con.execute("DELETE FROM vix_regimes WHERE trade_date=?", (d,))

    # ---- central risk gate decisions (never purged: a decision is taken once and replayed identically) ----
    def gate_get(self, key):
        r = self.con.execute("SELECT ok, reason FROM ivni_gate_log WHERE signal_key=?", (key,)).fetchone()
        return None if r is None else dict(ok=bool(r["ok"]), reason=r["reason"])

    def gate_put(self, key, ts, ok, reason, ctx=""):
        self.con.execute("INSERT OR IGNORE INTO ivni_gate_log(signal_key,ts,ok,reason,ctx) VALUES (?,?,?,?,?)",
                         (key, str(ts), int(bool(ok)), str(reason)[:500], str(ctx)[:1500]))
        self.con.commit()

    # ---- live bid/ask snapshots of option contracts (REAL source; never purged) ----
    def put_snapshot(self, ts, expiry, strike, cp, bid, ask, volume):
        self.con.execute("INSERT OR IGNORE INTO ivni_option_quotes(ts,expiry,strike,cp,bid,ask,volume,source) VALUES (?,?,?,?,?,?,?, 'REAL')",
                         (str(ts), str(expiry), float(strike), cp, float(bid), float(ask), float(volume)))
        self.con.commit()

    def snapshots(self, expiry, strike, cp):
        rows = self.con.execute("SELECT ts,bid,ask,volume FROM ivni_option_quotes WHERE expiry=? AND strike=? AND cp=? AND source='REAL' AND bid IS NOT NULL",
                                (str(expiry), float(strike), cp)).fetchall()
        return {r["ts"]: (r["bid"], r["ask"], r["volume"]) for r in rows}

    def commit(self):
        self.con.commit()
