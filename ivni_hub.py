"""IVNI <-> Central Hub / Zerodha Kite adapter. READ-ONLY market data, PAPER ONLY. This module never calls any order API.
Everything here fails CLOSED: missing / stale / ambiguous data, an exception in the Risk Engine, or unverified contract metadata
means 'no entry'. It does not poll anything by itself: the Hub app passes in its own `kite` object and its existing state."""
import copy, datetime as dt, json, threading
import numpy as np
import pandas as pd
from ivni_core import CANDLE, load_config

IST = "Asia/Kolkata"
LOCK = threading.RLock()                       # one IVNI cycle at a time (two browser sessions must not interleave writes)


# ------------------------------------------------------------- time / candles
def to_naive_ist(idx):
    idx = pd.DatetimeIndex(pd.to_datetime(idx))
    return idx.tz_convert(IST).tz_localize(None) if idx.tz is not None else idx


def candles_from_rows(rows):
    """Kite historical_data rows -> DataFrame indexed by candle START, naive IST, OHLC(+volume). None when empty."""
    df = pd.DataFrame(rows)
    if df.empty or "date" not in df.columns:
        return None
    df.index = to_naive_ist(df["date"])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[[c for c in ("open", "high", "low", "close", "volume") if c in df.columns]].astype(float)


def fetch_5m(kite, token, now, days=7):
    now = pd.Timestamp(now)
    rows = kite.historical_data(int(token), (now - pd.Timedelta(days=days)).to_pydatetime(), now.to_pydatetime(), "5minute")
    return candles_from_rows(rows)


def fetch_vix_daily(kite, token, now, days=420):
    """{date: official daily close} for sessions strictly BEFORE today (percentile and previous close use past data only)."""
    now = pd.Timestamp(now)
    rows = kite.historical_data(int(token), (now - pd.Timedelta(days=days)).to_pydatetime(), now.to_pydatetime(), "day")
    out = {}
    for r in rows:
        d = pd.Timestamp(r["date"]).tz_localize(None).date() if pd.Timestamp(r["date"]).tzinfo is None else pd.Timestamp(r["date"]).tz_convert(IST).date()
        if d < now.date() and r.get("close") and float(r["close"]) > 0:
            out[d] = float(r["close"])
    return dict(sorted(out.items()))


def index_tokens(kite):
    q = kite.quote(["NSE:NIFTY 50", "NSE:INDIA VIX"])
    return int(q["NSE:NIFTY 50"]["instrument_token"]), int(q["NSE:INDIA VIX"]["instrument_token"])


# --------------------------------------------------------- contract metadata
def contract_master(inst, today, cfg, name="NIFTY"):
    """Authoritative-today metadata from the broker contract master (Kite NFO instruments): lot size, expiries, strike step.
    verified=True only when it is complete and unambiguous; otherwise the reason says why and entries stay blocked."""
    out = dict(verified=False, reason="", lot_size=None, expiries=[], strike_step=None, source="KITE_INSTRUMENTS_NFO", asof=str(today))
    try:
        d = inst[(inst["name"] == name) & inst["instrument_type"].isin(["CE", "PE"])].copy()
        if d.empty:
            out["reason"] = "no NIFTY option contracts in the instrument master"
            return out
        d["exp"] = pd.to_datetime(d["expiry"]).dt.date
        exps = sorted(e for e in d["exp"].unique() if e >= today)
        if not exps:
            out["reason"] = "no unexpired NIFTY expiry"
            return out
        near = d[d["exp"] == exps[0]]
        lots = sorted(set(int(x) for x in near["lot_size"]))
        strikes = np.sort(near["strike"].astype(float).unique())
        diffs = np.diff(strikes)
        step = float(pd.Series(diffs).mode().iloc[0]) if len(diffs) else None
        out.update(lot_size=lots[0] if len(lots) == 1 else None, expiries=exps, strike_step=step)
        if len(lots) != 1 or lots[0] <= 0:
            out["reason"] = f"lot size not unique/valid in master: {lots}"
        elif step is None or abs(step - cfg["contract"]["strike_step"]) > 1e-9:
            out["reason"] = f"strike step {step} differs from configured {cfg['contract']['strike_step']}"
        else:
            out.update(verified=True, reason="ok")
    except Exception as e:
        out["reason"] = f"contract master error {type(e).__name__}"
    return out


def apply_contract_metadata(cfg, meta):
    """Return a COPY of the config for TODAY's live session. The file config stays metadata_verified=false (offline runs never trade)."""
    c = copy.deepcopy(cfg)
    k = c["contract"]
    if meta.get("verified"):
        k["lot_size_by_date"] = [[meta["asof"], meta["lot_size"]]]
        k["metadata_verified"] = True
        k["metadata_source"] = f"{meta['source']} fetched {meta['asof']}"
    else:
        k["metadata_verified"] = False
        k["metadata_source"] = f"UNVERIFIED: {meta.get('reason')}"
    return c


# -------------------------------------------------- live option data provider
class KiteOptionProvider:
    """source = REAL. Candles (OHLC+volume) from kite.historical_data of the option token; bid/ask from live depth snapshots that THIS class
    stores in the DB at decision time (Kite has no historical bid/ask). Entry selection therefore needs a stored fresh two-sided quote."""
    source = "REAL"

    def __init__(self, kite, inst, db, meta, cfg, now_fn, ttl_s=20, max_quote_age_s=90):
        d = inst[(inst["name"] == "NIFTY") & inst["instrument_type"].isin(["CE", "PE"])].copy()
        d["exp"] = pd.to_datetime(d["expiry"]).dt.date
        self.inst, self.kite, self.db, self.meta, self.cfg, self.now_fn = d, kite, db, meta, cfg, now_fn
        self.ttl, self.max_age, self.cache, self.last_snapshot_ok = ttl_s, max_quote_age_s, {}, False

    def expiries(self, date):
        d = pd.Timestamp(date).date()
        return [e for e in self.meta.get("expiries", []) if e >= d]

    def _row(self, expiry, strike, cp):
        m = self.inst[(self.inst["exp"] == pd.Timestamp(expiry).date()) & (self.inst["strike"].astype(float) == float(strike)) & (self.inst["instrument_type"] == cp)]
        return None if m.empty else m.iloc[0]

    def bars(self, date, expiry, strike, cp):
        r = self._row(expiry, strike, cp)
        if r is None:
            return None
        key, now = (int(r["instrument_token"]), pd.Timestamp(date).date()), self.now_fn()
        hit = self.cache.get(key)
        if hit is None or (now - hit[0]).total_seconds() > self.ttl:
            try:
                d0 = dt.datetime.combine(key[1], dt.time(9, 15))
                rows = self.kite.historical_data(key[0], d0, now.to_pydatetime() if hasattr(now, "to_pydatetime") else now, "5minute")
                df = candles_from_rows(rows)
            except Exception:
                df = None                                   # fail closed: no bars -> no quote -> no entry / data-error handling in the manager
            hit = (now, df)
            self.cache[key] = hit
        df = hit[1]
        if df is None:
            return None
        df = df.copy()
        snaps = self.db.snapshots(expiry, strike, cp)
        df["bid"] = [snaps.get(str(t), (np.nan,))[0] for t in df.index]
        df["ask"] = [snaps.get(str(t), (np.nan, np.nan))[1] for t in df.index]
        return df

    def snapshot(self, spot, candle_ts, now):
        """Store a fresh two-sided quote for the contracts the strategy may pick (ATM, +1 ITM) under the latest completed candle."""
        self.last_snapshot_ok = False
        exps = self.expiries(now.date())
        if not exps:
            return 0
        step = self.cfg["contract"]["strike_step"]
        atm = int(np.floor(spot / step + 0.5) * step)
        mode = self.cfg["trade"]["contract"]
        picks = []
        for cp in ("CE", "PE"):
            itm = atm - step if cp == "CE" else atm + step
            for K in ([atm] if mode == "ATM" else [itm] if mode == "ITM1" else [atm, itm]):
                r = self._row(exps[0], K, cp)
                if r is not None:
                    picks.append((cp, K, str(r["tradingsymbol"])))
        if not picks:
            return 0
        try:
            q = self.kite.quote(["NFO:" + p[2] for p in picks])
        except Exception:
            return 0
        n = 0
        for cp, K, sym in picks:
            x = q.get("NFO:" + sym)
            try:
                bid, ask = float(x["depth"]["buy"][0]["price"]), float(x["depth"]["sell"][0]["price"])
                vol = float(x.get("volume") or 0)
                ts = x.get("timestamp") or x.get("last_trade_time")
                fresh = ts is not None and abs((now - pd.Timestamp(ts).tz_localize(None)).total_seconds()) <= self.max_age
            except Exception:
                continue
            if bid > 0 and ask >= bid and vol > 0 and fresh:
                self.db.put_snapshot(candle_ts, exps[0], K, cp, bid, ask, vol)
                n += 1
        self.last_snapshot_ok = n > 0
        return n


# ------------------------------------------------ Central Risk Engine adapter
REQUIRED_CTX = ("market_open", "holiday_or_feed_down", "chain_ok", "is_expiry_day", "event_soon", "today_net", "consec_losses", "open_total")


def make_central_gate(risk_mod, risk_cfg, ctx_fn, db, now_fn, max_age_min=10):
    """Mandatory Central Risk Engine approval for Agent 11 (PDF section 7). Uses risk.check_global (the Hub's real engine).
    Fail closed: stale signal, missing context key, exception, or a non-list result = rejection. The decision for a signal is taken ONCE
    and stored (replaying the session later can never flip it)."""
    def gate(info):
        key = info["signal_key"]
        prev = db.gate_get(key)
        if prev is not None:
            return prev["ok"], prev["reason"]
        ok, reason, ctx_s = False, "", ""
        try:
            age = (now_fn() - pd.Timestamp(info["ts"])).total_seconds() / 60
            if age > max_age_min:
                reason = f"signal is {age:.0f} min old: paper entries only on live signals"
            else:
                ctx = dict(ctx_fn(info) or {})
                missing = [k for k in REQUIRED_CTX if ctx.get(k) is None]
                if missing or info.get("vix") is None or info.get("vix_chg") is None:
                    reason = f"risk context incomplete: {missing or 'vix'}"
                else:
                    ctx.update(now=pd.Timestamp(info["ts"]).to_pydatetime(), vix=float(info["vix"]), vix_chg=float(info["vix_chg"]))
                    ctx_s = json.dumps({k: (v if isinstance(v, (int, float, bool, str)) else str(v)) for k, v in ctx.items()})
                    v = risk_mod.check_global(ctx, risk_cfg)
                    if not isinstance(v, list):
                        reason = "risk engine returned an ambiguous result"
                    elif v:
                        reason = "; ".join(str(x) for x in v)
                    else:
                        ok, reason = True, "approved by Central Risk Engine"
        except Exception as e:
            ok, reason = False, f"risk engine error {type(e).__name__}"
        db.gate_put(key, info["ts"], ok, reason, ctx_s)
        return ok, reason
    return gate


# ------------------------------------------------------------- Sheet journal
JOURNAL_HEADERS = ["date", "entry_time", "exit_time", "model", "side", "strike", "expiry", "lots", "entry_fill", "exit_fill", "exit_reason",
                   "gross", "charges", "net", "source"]


def journal_rows(db, today, already):
    """New CLOSED paper trades of `today` not yet journaled. `already` = set of keys (mutated)."""
    out = []
    for t in db.trades("REAL"):
        if str(t["trade_date"]) != str(today):
            continue
        k = (t["entry_ts"], t["exit_ts"])
        if k in already:
            continue
        already.add(k)
        pos = db.con.execute("SELECT strike, expiry FROM ivni_positions WHERE id=?", (t["position_id"],)).fetchone()
        out.append([str(today), str(t["entry_ts"])[11:16], str(t["exit_ts"])[11:16], t["model"], t["side"], pos["strike"], pos["expiry"],
                    t["lots"], round(t["entry_fill"], 2), round(t["exit_fill"], 2), t["exit_reason"], round(t["gross"]), round(t["charges"]),
                    round(t["net"]), t["source"]])
    return out


# ------------------------------------------------------------- one live cycle
def live_cycle(*a, **k):
    with LOCK:
        return _live_cycle(*a, **k)


def _live_cycle(agent_cls, db, kite, inst, base_cfg, risk_mod, risk_cfg, ctx_fn, now, nifty_5m, vix_5m, vix_daily):
    """Run one Hub refresh for Agent 11. Returns the agent result dict (card + detail) plus the contract metadata used."""
    now = pd.Timestamp(now)
    meta = contract_master(inst, now.date(), base_cfg)
    cfg = apply_contract_metadata(base_cfg, meta)
    prov = KiteOptionProvider(kite, inst, db, meta, cfg, lambda: now)
    naive = nifty_5m is not None and len(nifty_5m) and getattr(nifty_5m.index, "tz", None) is None   # tz-aware feeds are rejected by the agent
    done = nifty_5m[nifty_5m.index + CANDLE <= now] if naive else None
    if done is not None and len(done):
        prov.snapshot(float(done["close"].iloc[-1]), done.index[-1], now)
    prev_vix = None
    hist = [v for d, v in vix_daily.items() if d < now.date()]
    prev_vix = hist[-1] if hist else None

    def ctx_wrapped(info):
        c = dict(ctx_fn(info) or {})
        c["is_expiry_day"] = now.date() in meta.get("expiries", [])        # NIFTY's own expiry, not the index selected in the Hub
        c["chain_ok"] = prov.last_snapshot_ok
        c["market_open"] = dt.time(9, 15) <= now.time() <= dt.time(15, 30)
        return c
    gate = make_central_gate(risk_mod, risk_cfg, ctx_wrapped, db, lambda: now)
    ag = agent_cls(cfg=cfg, provider=prov, hub_gate=gate, db=db)
    out = ag.evaluate(nifty_5m, vix_5m, prev_vix, hist, now)
    out["meta"] = meta
    return out
