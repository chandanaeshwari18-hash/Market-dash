"""IVNI - India VIX & NIFTY Intelligence Agent (Agent 11), Strategy Method v1.1.
PAPER ONLY. No broker order calls exist in this package. Every rule that is NOT written in the PDF is marked
'ASSUMPTION A-n' / 'PROPOSED P-n' and is documented in IVNI_DEFINITIONS.md.
Pure, deterministic and causal: a decision at candle k uses only candles <= k (+ the single confirmation candle k+1 for entries)."""
import copy, datetime as dt, json, math, os
import numpy as np
import pandas as pd
from ivni_db import IvniDB, LockError

HERE = os.path.dirname(os.path.abspath(__file__))
CANDLE = pd.Timedelta(minutes=5)


# ---------------------------------------------------------------- config ----
def load_config(path=None, overrides=None):
    config_path = path or os.path.join(HERE, "ivni_config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for sect, values in (overrides or {}).items():
        if isinstance(values, dict):
            cfg.setdefault(sect, {}).update(values)
        else:
            cfg[sect] = values
    if cfg.get("mode") != "PAPER_ONLY":
        raise AssertionError("IVNI refuses to run unless mode is PAPER_ONLY")
    required = ("session", "regime", "setup", "trade", "risk", "quality", "contract", "proxy", "costs", "backtest", "hub_gates")
    missing = [key for key in required if key not in cfg]
    if missing:
        raise ValueError(f"configuration missing sections: {', '.join(missing)}")
    if cfg["session"].get("candle_min") != 5:
        raise ValueError("IVNI currently supports completed 5-minute candles only")
    if cfg["trade"].get("premium_sl_pct", 0) <= 0 or cfg["trade"].get("premium_sl_pct", 0) >= 100:
        raise ValueError("trade.premium_sl_pct must be between 0 and 100")
    if cfg["risk"].get("paper_capital", 0) <= 0:
        raise ValueError("risk.paper_capital must be positive")
    if cfg["risk"].get("risk_per_trade_pct", 0) <= 0:
        raise ValueError("risk.risk_per_trade_pct must be positive")
    return cfg


def hm(s):
    h, m = str(s).split(":")
    return dt.time(int(h), int(m))


def at(date, s):
    return pd.Timestamp.combine(pd.Timestamp(date).date(), hm(s))


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def by_date(table, date):
    """Pick the value valid on `date` from [[from_date, value], ...] (latest from_date <= date)."""
    d = str(pd.Timestamp(date).date())
    val = None
    for f, v in table:
        if f <= d:
            val = v
    return val


# ----------------------------------------------------------------- costs ----
def round_trip_costs(buy_val, sell_val, cfg, orders=2):
    c = cfg["costs"]
    brok = c["brokerage_per_order"] * orders
    exch = c["exchange_pct"] / 100 * (buy_val + sell_val)
    sebi = c["sebi_pct"] / 100 * (buy_val + sell_val)
    ipft = c["ipft_pct"] / 100 * (buy_val + sell_val)
    gst = c["gst_pct"] / 100 * (brok + exch + sebi + ipft)
    return brok + c["stt_sell_pct"] / 100 * sell_val + exch + sebi + ipft + c["stamp_buy_pct"] / 100 * buy_val + gst


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(S, K, T, sig, r, cp):
    if T <= 0 or sig <= 0:
        return max(0.0, S - K) if cp == "CE" else max(0.0, K - S)
    s = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sig * sig) * T) / s
    d2 = d1 - s
    if cp == "CE":
        return S * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


# ---------------------------------------------------------------- regime ----
def vix_regime(closes, prev_close, hist_daily, cfg):
    """Item 2. closes = completed SAME-DAY 5-min India VIX closes up to and including the evaluated candle (oldest first).
    prev_close = official previous-session VIX close. hist_daily = daily VIX closes of PAST sessions only.
    chg% = (vix_now / prev_close - 1) * 100 ; ups/downs counted over the last `direction_candles` consecutive differences."""
    r = cfg["regime"]
    out = dict(regime="NONE", reason="", vix_now=None, prev_close=prev_close, chg_pct=None, ups=None, downs=None, p25=None)
    if not closes or any(c is None or not np.isfinite(c) for c in closes) or prev_close is None or not prev_close > 0:
        out.update(regime="DATA_ERROR", reason="VIX or previous close missing / invalid")
        return out
    now = float(closes[-1])
    chg = (now / float(prev_close) - 1.0) * 100.0
    out.update(vix_now=now, chg_pct=chg)
    n = r["direction_candles"]
    if len(closes) >= n + 1:
        diffs = np.diff(np.asarray(closes[-(n + 1):], float))
        out["ups"], out["downs"] = int((diffs > 0).sum()), int((diffs < 0).sum())
    h = np.asarray(hist_daily if hist_daily is not None else [], float)
    h = h[np.isfinite(h)][-r["pct_lookback_sessions"]:]
    if len(h) >= r["pct_min_sessions"]:
        out["p25"] = float(np.percentile(h, r["low_percentile"]))      # linear interpolation, past sessions only
    need = r["direction_min_count"]
    EPS = 1e-9                                            # float tolerance so that exactly +3.00% / -3.00% is on the boundary
    if chg >= r["rise_pct"] - EPS:
        if out["ups"] is None:
            out["reason"] = f"VIX {chg:+.2f}% but fewer than {n + 1} same-day VIX candles"
        elif out["ups"] >= need:
            out.update(regime="M1", reason=f"VIX {chg:+.2f}% >= {r['rise_pct']}% and {out['ups']}/{n} candles up")
        else:
            out["reason"] = f"VIX {chg:+.2f}% but only {out['ups']}/{n} candles up"
        return out
    if chg <= r["fall_pct"] + EPS:
        if out["downs"] is None:
            out["reason"] = f"VIX {chg:+.2f}% but fewer than {n + 1} same-day VIX candles"
        elif out["downs"] >= need:
            out.update(regime="M2", reason=f"VIX {chg:+.2f}% <= {r['fall_pct']}% and {out['downs']}/{n} candles down")
        else:
            out["reason"] = f"VIX {chg:+.2f}% but only {out['downs']}/{n} candles down"
        return out
    low = now < r["low_abs"] or (out["p25"] is not None and now <= out["p25"])
    if low:
        out.update(regime="M3", reason=f"VIX {now:.2f} low (<{r['low_abs']} or <=p25 {out['p25']}) and change {chg:+.2f}% inside +/-3%")
    else:
        out["reason"] = f"VIX {now:.2f} not low and change {chg:+.2f}% inside the band"
    return out


# ----------------------------------------------------------- price levels ----
def _contiguous(idx):
    return all((idx[i + 1] - idx[i]) == CANDLE for i in range(len(idx) - 1))


def swing_levels(day, k, cfg):
    """Item 1. Returns (high, low) of the 'prior 15-minute swing' for the trigger candle k, or None.
    prior_3x5 (default, A-1): high = max(high[k-3..k-1]), low = min(low[k-3..k-1]); needs 3 contiguous completed candles.
    prev_aligned_15m (alternative): the last COMPLETED clock-aligned 15-min bar (09:15-09:30, 09:30-09:45 ...) ending <= start of k."""
    s = cfg["setup"]
    if s["swing_mode"] == "prior_3x5":
        n = s["swing_lookback_candles"]
        if k < n:
            return None
        w = day.iloc[k - n:k]
        if not _contiguous(list(w.index) + [day.index[k]]):
            return None
        return float(w["high"].max()), float(w["low"].min())
    t0 = at(day.index[0], cfg["session"]["open"])
    start_k = day.index[k]
    # last bar whose end <= start_k
    last_end_bar = int(math.floor((start_k - t0) / (3 * CANDLE))) - 1
    if last_end_bar < 0:
        return None
    b0 = t0 + last_end_bar * 3 * CANDLE
    w = day[(day.index >= b0) & (day.index < b0 + 3 * CANDLE)]
    if len(w) != 3:
        return None
    return float(w["high"].max()), float(w["low"].min())


def opening_range(day, cfg):
    """Model 3 level: high/low of the candles starting in [or_start, or_end). Needs every candle of the range."""
    s = cfg["setup"]
    a, b = at(day.index[0], s["or_start"]), at(day.index[0], s["or_end"])
    w = day[(day.index >= a) & (day.index < b)]
    if len(w) != int((b - a) / CANDLE):
        return None
    return float(w["high"].max()), float(w["low"].min())


def detect_trigger(day, k, model, cfg):
    """A completed candle closes beyond the level. fresh_break (A-2): the previous candle's close was NOT already beyond it.
    Returns dict(side, level, other, kind) or None."""
    s = cfg["setup"]
    if model == "M3":
        if day.index[k] < at(day.index[0], s["or_end"]):
            return None
        lv, kind = opening_range(day, cfg), "opening_range"
    else:
        lv, kind = swing_levels(day, k, cfg), "swing"
    if lv is None:
        return None
    hi, lo = lv
    c, prev = day.iloc[k], day.iloc[k - 1] if k > 0 else None
    side = None
    if c["close"] > hi and (not s["fresh_break"] or prev is None or prev["close"] <= hi):
        side, level = "CE", hi
    elif c["close"] < lo and (not s["fresh_break"] or prev is None or prev["close"] >= lo):
        side, level = "PE", lo
    if side is None:
        return None
    if s["direction_filter"].get(model, "both") not in ("both", side):
        return None
    return dict(side=side, level=float(level), kind=kind, rng=float(hi - lo))


def confirmed(conf, side, level, rule):
    """Next completed candle must HOLD beyond the level. close_beyond (A-3, default) / low_beyond (stricter)."""
    if rule == "low_beyond":
        return conf["low"] > level if side == "CE" else conf["high"] < level
    return conf["close"] > level if side == "CE" else conf["close"] < level


# ------------------------------------------------------- quality & sizing ----
def quality_score(model, side, reg, trig, conf, level, rng, spread_pct, cfg):
    """Item (spec 8). Weights from the PDF; every component formula is ASSUMPTION A-17. Components are 0..1."""
    q = cfg["quality"]
    w = q["weights"]
    if model in ("M1", "M2"):
        reg_s = clamp(abs(reg["chg_pct"]) / q["regime_full_pct"])
        cnt = reg["ups"] if model == "M1" else reg["downs"]
        dirn = (cnt or 0) / cfg["regime"]["direction_candles"]
    else:
        ceil = max(cfg["regime"]["low_abs"], reg["p25"] or 0.0)
        reg_s = 0.5 + 0.5 * clamp((ceil - reg["vix_now"]) / (0.10 * ceil))
        dirn = clamp(1 - abs(reg["chg_pct"]) / cfg["regime"]["rise_pct"])
    rng = max(rng, 1e-9)
    beyond = (trig["close"] - level) if side == "CE" else (level - trig["close"])
    span = trig["high"] - trig["low"]
    body = abs(trig["close"] - trig["open"]) / span if span > 0 else 0.0
    pos = ((trig["close"] - trig["low"]) if side == "CE" else (trig["high"] - trig["close"])) / span if span > 0 else 0.0
    brk = 0.5 * clamp(beyond / (0.5 * rng)) + 0.3 * body + 0.2 * pos
    held = (conf["low"] > level) if side == "CE" else (conf["high"] < level)
    cf = 0.6 + (0.4 if held else 0.0)
    ex = clamp((q["spread_worst_pct"] - spread_pct) / (q["spread_worst_pct"] - q["spread_best_pct"]))
    parts = dict(regime_strength=reg_s, vix_direction=dirn, breakout=brk, confirmation=cf, execution=ex)
    score = sum(w[k] * parts[k] for k in parts)
    return round(score, 2), {k: round(v, 3) for k, v in parts.items()}


def size_position(entry_fill, sl_price, lot, cfg, slip_pct):
    """Risk per trade = capital x 0.25%. Estimated loss at stop INCLUDING slippage and full round-trip costs (spec 7)."""
    r = cfg["risk"]
    risk_amt = r["paper_capital"] * r["risk_per_trade_pct"] / 100
    sl_fill = sl_price * (1 - slip_pct / 100)
    per_lot = (entry_fill - sl_fill) * lot + round_trip_costs(entry_fill * lot, sl_fill * lot, cfg)
    lots = int(risk_amt // per_lot) if per_lot > 0 else 0
    return dict(lots=lots, risk_amt=risk_amt, per_lot_loss=per_lot,
                capital_needed=per_lot / (r["risk_per_trade_pct"] / 100))


# --------------------------------------------------------- trade manager ----
class TradeManager:
    """Item 3. Long option (CE or PE bought). States: ACTIVE_LOCKED -> TRAILING_ACTIVE -> (EXIT_PENDING -> closed in the same step).
    Stop in force at the START of a candle is tested first; peak/trail updates from that candle's high apply from the NEXT candle
    (we cannot know whether the low or the high came first inside a 5-minute bar, so the conservative order is used)."""

    def __init__(self, side, entry_fill, idx_invalid, cfg):
        t = cfg["trade"]
        self.cfg, self.side, self.e = cfg, side, float(entry_fill)
        self.sl = self.e * (1 - t["premium_sl_pct"] / 100)
        self.activation = self.e * (1 + t["activation_pct"] / 100)
        self.trail = self.e * t["trail_value"] / 100 if t["trail_mode"] == "pct_of_entry" else float(t["trail_value"])
        self.peak, self.state, self.idx_invalid = self.e, "ACTIVE_LOCKED", float(idx_invalid)
        self.activated_ts, self.next_milestone, self.missing, self.last_close = None, None, 0, self.e
        self.history = []                                    # (ts, peak, stop) after every candle - used by tests/audit

    def _exit(self, ref, reason, t_end):
        self.state = "EXIT_PENDING"
        slip = self.cfg["trade"]["slippage_pct"]
        return dict(exit_ref=float(ref), exit_fill=float(ref) * (1 - slip / 100), reason=reason, exit_ts=t_end,
                    peak=self.peak, final_stop=self.sl, trailing_was_active=self.activated_ts is not None)

    def step(self, ob, spot, t_start, t_end, flat_by):
        """ob: option bar (open/high/low/close) or None if missing. spot: NIFTY bar of the same candle."""
        t = self.cfg["trade"]
        if ob is not None:
            required = ("open", "high", "low", "close")
            try:
                vals = np.asarray([ob[k] for k in required], dtype=float)
                valid = np.isfinite(vals).all() and (vals > 0).all() and vals[1] >= max(vals[0], vals[2], vals[3]) and vals[2] <= min(vals[0], vals[1], vals[3])
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                ob = None
        if ob is None:
            self.missing += 1
            if self.missing > t["max_missing_option_bars"]:
                return self._exit(self.last_close, "DATA_ERROR_EXIT", t_end)
            return self._exit(self.last_close, "SESSION_END", t_end) if t_end >= flat_by else None
        self.missing, self.last_close = 0, float(ob["close"])
        prev_sl = self.sl
        # 1. stop in force at candle start (gap rule: if it opens through the stop the fill is the open, not the stop)
        if ob["open"] <= self.sl:
            return self._exit(ob["open"], "TRAILING_SL" if self.activated_ts else "INITIAL_SL", t_end)
        if ob["low"] <= self.sl:
            return self._exit(self.sl, "TRAILING_SL" if self.activated_ts else "INITIAL_SL", t_end)
        # 2. peak, activation, ratchet (effective from next candle)
        self.peak = max(self.peak, float(ob["high"]))
        if self.activated_ts is None and self.peak >= self.activation:
            self.activated_ts, self.state = t_start, "TRAILING_ACTIVE"
        if self.activated_ts is not None:
            self.sl = max(self.sl, self.peak - self.trail)       # never loosened
            self.next_milestone = self.peak + self.trail
        assert self.sl >= prev_sl - 1e-12, "stop must never move down"
        self.history.append((t_start, self.peak, self.sl))
        # 3. index invalidation (A-9 / A-10)
        iv = self.idx_invalid
        if t["index_invalidation_mode"] == "touch":
            hit = spot["low"] <= iv if self.side == "CE" else spot["high"] >= iv
        else:
            hit = spot["close"] < iv if self.side == "CE" else spot["close"] > iv
        if hit:
            return self._exit(ob["close"], "INDEX_INVALIDATION", t_end)
        # 4. session end
        if t_end >= flat_by:
            return self._exit(ob["close"], "SESSION_END", t_end)
        return None


# ------------------------------------------------------ option providers ----
class CsvOptionProvider:
    """REAL option premiums from a vendor CSV: ts,expiry,strike,type,open,high,low,close[,volume,bid,ask]  (ts = candle START, IST)."""
    source = "REAL"

    def __init__(self, path_or_df):
        df = pd.read_csv(path_or_df, parse_dates=["ts", "expiry"]) if isinstance(path_or_df, (str, os.PathLike)) else path_or_df.copy()
        required = {"ts", "expiry", "strike", "type", "open", "high", "low", "close"}
        missing = sorted(required - set(df.columns))
        if missing:
            raise ValueError(f"options data missing columns: {', '.join(missing)}")
        df["ts"] = pd.to_datetime(df["ts"], errors="raise")
        df["expiry"] = pd.to_datetime(df["expiry"], errors="raise")
        if getattr(df["ts"].dt, "tz", None) is not None or getattr(df["expiry"].dt, "tz", None) is not None:
            raise ValueError("option timestamps and expiries must be naive IST/date values")
        df["type"] = df["type"].astype(str).str.upper()
        if not df["type"].isin(["CE", "PE"]).all():
            raise ValueError("options type must contain only CE or PE")
        if df.duplicated(["ts", "expiry", "strike", "type"]).any():
            raise ValueError("duplicate option quote key (ts, expiry, strike, type)")
        df["d"] = df["ts"].dt.date
        self.g = {k: v.set_index("ts").sort_index() for k, v in df.groupby(["d", "expiry", "strike", "type"])}
        self.exp = {d: sorted(x["expiry"].dt.date.unique()) for d, x in df.groupby("d")}

    def expiries(self, date):
        return self.exp.get(pd.Timestamp(date).date(), [])

    def bars(self, date, expiry, strike, cp):
        return self.g.get((pd.Timestamp(date).date(), pd.Timestamp(expiry), float(strike), cp))


class BsProxyProvider:
    """PROXY premiums: Black-Scholes, India VIX close of the candle used as the ATM implied vol. Ignores skew, term structure and
    real spreads. It exists so the MECHANICS can be tested; its P&L is NOT evidence about real option trading."""
    source = "PROXY"

    def __init__(self, nifty, vix, cfg):
        self.cfg, self.nifty, self.vix, self.cache = cfg, nifty, vix["close"], {}

    def expiries(self, date):
        d = pd.Timestamp(date).date()
        wd = by_date(self.cfg["contract"]["expiry_weekday_by_date"], d)
        out, x = [], d
        for _ in range(21):
            if x.weekday() == wd:
                out.append(x)
            x += dt.timedelta(days=1)
        return out[:3]

    def bars(self, date, expiry, strike, cp):
        key = (pd.Timestamp(date).date(), pd.Timestamp(expiry).date(), float(strike), cp)
        if key in self.cache:
            return self.cache[key]
        d = key[0]
        day = self.nifty[self.nifty.index.date == d]
        r = self.cfg["proxy"]["risk_free_pct"] / 100
        exp_end = pd.Timestamp.combine(key[1], dt.time(15, 30))
        rows = {}
        for ts, c in day.iterrows():
            iv = self.vix.get(ts)
            if iv is None or not np.isfinite(iv):
                continue
            sig = iv / 100 * self.cfg["proxy"]["iv_scale"]
            T = max((exp_end - (ts + CANDLE)).total_seconds(), 60) / (365 * 86400)
            p = lambda S: max(0.05, bs_price(float(S), float(strike), T, sig, r, cp))
            o, h, l, cl = p(c["open"]), p(c["high"]), p(c["low"]), p(c["close"])
            hi, lo = (h, l) if cp == "CE" else (l, h)
            rows[ts] = dict(open=o, high=max(hi, o, cl), low=min(lo, o, cl), close=cl)
        df = pd.DataFrame.from_dict(rows, orient="index") if rows else None
        self.cache[key] = df
        return df


# ------------------------------------------------------------- day runner ----
class DayRunner:
    """Replays ONE session candle by candle. The same code serves the backtest and the live agent (the agent simply replays the
    session so far; replay is deterministic, so a Streamlit rerun cannot lose state)."""

    def __init__(self, cfg, db, provider, hub_gate=None):
        self.cfg, self.db, self.prov, self.hub_gate = cfg, db, provider, hub_gate

    def _pick_expiry(self, date):
        pol = self.cfg["contract"]["expiry_day_policy"]
        d = pd.Timestamp(date).date()
        for e in self.prov.expiries(d):
            if e > d or (e == d and pol == "trade"):
                return e
        return None

    def _contract(self, date, side, spot, expiry, ts):
        step = self.cfg["contract"]["strike_step"]
        atm = math.floor(spot / step + 0.5) * step
        itm = atm - step if side == "CE" else atm + step
        mode = self.cfg["trade"]["contract"]
        cands = [atm] if mode == "ATM" else [itm] if mode == "ITM1" else [atm, itm]
        best = None
        for K in cands:
            bars = self.prov.bars(date, expiry, K, side)
            if bars is None or ts not in bars.index:
                continue
            b = bars.loc[ts]
            try:
                q = np.asarray([b[x] for x in ("open", "high", "low", "close")], dtype=float)
                valid_bar = np.isfinite(q).all() and (q > 0).all() and q[1] >= max(q[0], q[2], q[3]) and q[2] <= min(q[0], q[1], q[3])
            except (KeyError, TypeError, ValueError):
                valid_bar = False
            if not valid_bar:
                continue
            sp = None
            if "bid" in bars.columns and "ask" in bars.columns and pd.notna(b.get("ask")) and pd.notna(b.get("bid")) and b["ask"] > 0 and b["bid"] > 0 and b["ask"] >= b["bid"]:
                sp = (b["ask"] - b["bid"]) / ((b["ask"] + b["bid"]) / 2) * 100
            # Real option data must prove executable liquidity. Never replace
            # missing/crossed bid-ask or absent volume with an assumed spread.
            if self.prov.source == "REAL":
                vol_ok = "volume" in bars.columns and pd.notna(b.get("volume")) and float(b.get("volume")) > 0
                if sp is None or not vol_ok:
                    continue
            spread = sp if sp is not None else self.cfg["quality"]["assumed_spread_pct"]
            if best is None or spread < best[2] - 1e-9:
                best = (K, b, spread, bars)
        return best

    def run_day(self, nifty, vix, prev_close, hist_vix, finalize=False):
        cfg, db = self.cfg, self.db
        required = {"open", "high", "low", "close"}
        if nifty is None or not required.issubset(set(nifty.columns)):
            return dict(state="DATA_ERROR", events=[], note="NIFTY input missing required OHLC columns")
        if getattr(nifty.index, "tz", None) is not None:
            return dict(state="DATA_ERROR", events=[], note="NIFTY timestamps must be naive IST")
        if vix is not None and len(vix) and ("close" not in vix.columns or vix.index.has_duplicates or getattr(vix.index, "tz", None) is not None):
            return dict(state="DATA_ERROR", events=[], note="VIX feed has missing close, duplicate timestamps, or timezone-aware index")
        day = nifty[["open", "high", "low", "close"]].sort_index()
        if day.empty:
            return dict(state="DATA_ERROR", events=[], note="no candles")
        if day.index.has_duplicates:
            return dict(state="DATA_ERROR", events=[], note="duplicate NIFTY candle timestamps")
        vals = day.to_numpy(dtype=float)
        if not np.isfinite(vals).all():
            return dict(state="DATA_ERROR", events=[], note="NIFTY OHLC contains missing or non-finite values")
        if ((day["high"] < day[["open", "close", "low"]].max(axis=1)) |
                (day["low"] > day[["open", "close", "high"]].min(axis=1))).any():
            return dict(state="DATA_ERROR", events=[], note="invalid NIFTY OHLC candle geometry")
        date = day.index[0].date()
        src = self.prov.source
        db.purge_day(date, src)
        vclose = vix["close"].reindex(day.index) if vix is not None and len(vix) else pd.Series(np.nan, index=day.index)
        flat_by = at(date, cfg["session"]["flat_by"])
        last_entry = at(date, cfg["session"]["last_entry"]) if cfg["session"]["last_entry"] else None
        L, R = cfg["risk"], cfg["trade"]
        pending, mgr, pos_id, last_exit, events, state = None, None, None, None, [], "FLAT"
        reg = None
        for k in range(len(day)):
            ts = day.index[k]
            t_end = ts + CANDLE
            c = day.iloc[k]
            contiguous = k == 0 or (ts - day.index[k - 1]) == CANDLE
            win = vclose.iloc[max(0, k - cfg["regime"]["direction_candles"]):k + 1]
            data_ok = contiguous and bool(win.notna().all())
            # ---- 1. manage the open position with this completed candle
            if mgr is not None:
                bars = self.prov.bars(date, mgr.expiry, mgr.strike, mgr.side)
                ob = bars.loc[ts] if bars is not None and ts in bars.index else None
                res = mgr.step(ob, c, ts, t_end, flat_by)
                if res:
                    self._close(pos_id, mgr, res, src)
                    events.append(("EXIT", str(t_end), res["reason"]))
                    last_exit, mgr, pos_id, state = t_end, None, None, "CLOSED"
                else:
                    db.update_position(pos_id, mgr.state, mgr.sl, mgr.peak)
                    state = mgr.state
            # ---- 2. VIX regime at this candle
            if data_ok:
                reg = vix_regime(list(vclose.iloc[max(0, k - 3):k + 1]) if k >= 3 else list(vclose.iloc[:k + 1]), prev_close, hist_vix, cfg)
            else:
                reg = dict(regime="DATA_ERROR", reason="missing/non-contiguous candle or VIX", vix_now=None, prev_close=prev_close,
                           chg_pct=None, ups=None, downs=None, p25=None)
            db.save_regime(ts, date, reg)
            if reg["regime"] == "DATA_ERROR" and mgr is None:
                state = "DATA_ERROR"
            # ---- 3. confirmation of the pending setup (trigger was candle k-1)
            if pending is not None:
                sig, pending = pending, None
                self._confirm(sig, k, day, ts, t_end, c, reg, data_ok, last_entry, last_exit, date, src, events)
                if db.active_position() is not None and mgr is None:   # position opened inside _confirm
                    mgr, pos_id = self._new_mgr, self._new_pid
                    state = "ACTIVE_LOCKED"
            # ---- 4. new trigger (needs data_ok and a regime)
            if data_ok and reg["regime"] in ("M1", "M2", "M3") and pending is None:
                tr = detect_trigger(day, k, reg["regime"], cfg)
                if tr:
                    key = f"{date}|{reg['regime']}|{tr['side']}|{ts}"
                    sid = db.insert_signal(key, date, reg["regime"], tr["side"], tr["level"], tr["kind"], ts)
                    if sid is None:
                        events.append(("DUPLICATE_SIGNAL", str(ts), key))
                    else:
                        pending = dict(id=sid, k=k, model=reg["regime"], **tr)
        # pending setup at the last candle stays PENDING (waiting for the next candle) - not an error
        if finalize and mgr is not None:
            last = day.iloc[-1]
            bars = self.prov.bars(date, mgr.expiry, mgr.strike, mgr.side)
            ref = float(bars.loc[day.index[-1]]["close"]) if bars is not None and day.index[-1] in bars.index else mgr.last_close
            res = mgr._exit(ref, "DATA_END", day.index[-1] + CANDLE)
            self._close(pos_id, mgr, res, src)
            events.append(("EXIT", str(res["exit_ts"]), "DATA_END"))
            mgr, state = None, "CLOSED"
        db.commit()
        return dict(state=state, events=events, regime=reg, pending=pending, position=None if mgr is None else mgr,
                    counters=db.day_counters(date, src))

    # ------------------------------------------------------------ internals --
    def _close(self, pid, mgr, res, src):
        qty = mgr.lots * mgr.lot_size
        gross = (res["exit_fill"] - mgr.entry_fill) * qty
        charges = round_trip_costs(mgr.entry_fill * qty, res["exit_fill"] * qty, self.cfg)
        slip = ((mgr.entry_fill - mgr.entry_ref) + (res["exit_ref"] - res["exit_fill"])) * qty
        self.db.close_position(pid, dict(
            trade_date=str(mgr.date), model=mgr.model, side=mgr.side, entry_ts=str(mgr.entry_ts), exit_ts=str(res["exit_ts"]),
            entry_fill=mgr.entry_fill, exit_fill=res["exit_fill"], peak=res["peak"], final_stop=res["final_stop"],
            exit_reason=res["reason"], lots=mgr.lots, lot_size=mgr.lot_size, gross=gross, charges=charges,
            slippage_cost=slip, net=gross - charges, trailing_was_active=int(res["trailing_was_active"]), source=src))
        self.db.audit(res["exit_ts"], "EXIT", f"{mgr.model} {mgr.side} {res['reason']} net={gross - charges:.0f}")

    def _confirm(self, sig, k, day, ts, t_end, c, reg, data_ok, last_entry, last_exit, date, src, events):
        cfg, db = self.cfg, self.db
        sid, side, level = sig["id"], sig["side"], sig["level"]
        trig = day.iloc[sig["k"]]
        trig_ts = day.index[sig["k"]]
        blk = lambda status, why: (db.update_signal(sid, status, confirm_ts=t_end, detail=why), events.append((status, str(t_end), why)))
        if not data_ok:
            return blk("BLOCKED_DATA", "data missing/stale/non-contiguous at confirmation")
        if not confirmed(c, side, level, cfg["setup"]["confirm_rule"]):
            return blk("CANCELLED", "confirmation candle failed to hold beyond the level")
        if cfg["setup"]["regime_must_hold_at_confirm"] and reg["regime"] != sig["model"]:
            return blk("CANCELLED", f"regime changed to {reg['regime']}")
        # ---- gates, in the order of the spec: lock first
        if db.active_position() is not None:
            return blk("BLOCKED_LOCK", "active trade lock is on; condition logged for research only")
        if last_exit is not None and trig_ts < last_exit:
            return blk("BLOCKED_REENTRY", "trigger formed before the previous trade closed (a fresh signal is required)")
        if last_entry is not None and t_end > last_entry:
            return blk("BLOCKED_TIME", "after the last-entry time")
        cnt = db.day_counters(date, src)
        R = cfg["risk"]
        if cnt["trades"] >= R["max_trades_day"]:
            return blk("BLOCKED_LIMIT", f"max {R['max_trades_day']} trades per day reached")
        if cnt["consec_losses"] >= R["max_consecutive_losses"]:
            return blk("BLOCKED_LIMIT", f"{cnt['consec_losses']} consecutive losses: stopped for the day")
        if cnt["realized"] <= -R["paper_capital"] * R["daily_loss_pct"] / 100:
            return blk("BLOCKED_LIMIT", f"daily loss limit reached ({cnt['realized']:.0f})")
        if cfg["setup"]["block_same_level_reuse"] and any(abs(x - level) < 1e-9 for x in db.used_levels(date, side)):
            return blk("BLOCKED_LEVEL_USED", "this breakout level already produced a trade today")
        if not cfg["contract"].get("metadata_verified", False):
            return blk("BLOCKED_DATA", "contract lot-size/expiry metadata is unverified; paper entry interlock is active")
        expiry = self._pick_expiry(date)
        pick = None if expiry is None else self._contract(date, side, float(c["close"]), expiry, ts)
        if pick is None:
            return blk("BLOCKED_NO_QUOTE", "no option quote for the chosen contract/candle")
        K, ob, spread, _ = pick
        slip = cfg["trade"]["slippage_pct"]
        entry_ref = float(ob["ask"]) if "ask" in ob.index and ob["ask"] == ob["ask"] and ob["ask"] > 0 else float(ob["close"])
        entry_fill = entry_ref * (1 + slip / 100)
        reg_for_q = dict(reg)
        rng = sig["rng"]
        score, parts = quality_score(sig["model"], side, reg_for_q, trig, c, level, rng, spread, cfg)
        if score < cfg["quality"]["min_score"]:
            return blk("NO_TRADE_QUALITY", f"quality {score} < {cfg['quality']['min_score']} {parts}")
        db.update_signal(sid, "PENDING", confirm_ts=t_end, quality=score)
        if cfg["hub_gates"]["enabled"]:
            if self.hub_gate is None:
                return blk("BLOCKED_LIMIT", "central risk gate is enabled but no gate callback is connected")
            info = dict(date=date, ts=t_end, side=side, entry=entry_fill, model=sig["model"], spread_pct=spread,
                        signal_key=f"{date}|{sig['model']}|{side}|{trig_ts}", vix=reg.get("vix_now"), vix_chg=reg.get("chg_pct"))
            try:                                              # fail closed: anything except an explicit (True, reason) is a rejection
                res = self.hub_gate(info)
                ok, why = res
                ok = ok is True
            except Exception as e:
                ok, why = False, f"central risk gate error {type(e).__name__}"
            if not ok:
                return blk("BLOCKED_LIMIT", f"central risk gate: {why}")
        sl0 = entry_fill * (1 - cfg["trade"]["premium_sl_pct"] / 100)
        lot = by_date(cfg["contract"]["lot_size_by_date"], date)
        sz = size_position(entry_fill, sl0, lot, cfg, slip)
        if sz["lots"] < 1:
            return blk("BLOCKED_SIZE", f"1 lot risks {sz['per_lot_loss']:.0f} > allowed {sz['risk_amt']:.0f}; capital needed ~{sz['capital_needed']:.0f}")
        inv = min(float(trig["low"]), float(c["low"])) if side == "CE" else max(float(trig["high"]), float(c["high"]))
        mgr = TradeManager(side, entry_fill, inv, cfg)
        mgr.expiry, mgr.strike, mgr.lots, mgr.lot_size = expiry, K, sz["lots"], lot
        mgr.model, mgr.date, mgr.entry_ts, mgr.entry_ref, mgr.entry_fill = sig["model"], date, t_end, entry_ref, entry_fill
        try:
            pid = db.open_position(dict(signal_id=sid, trade_date=str(date), model=sig["model"], side=side, expiry=str(expiry), strike=K,
                                        lot_size=lot, lots=sz["lots"], entry_ts=str(t_end), entry_ref=entry_ref, entry_fill=entry_fill,
                                        sl=mgr.sl, activation=mgr.activation, trail_dist=mgr.trail, peak=mgr.peak, idx_invalid=inv, source=src))
        except LockError:
            return blk("BLOCKED_LOCK", "database lock refused a second position")
        db.update_signal(sid, "ACCEPTED", confirm_ts=t_end, quality=score, detail=json.dumps(parts))
        db.audit(t_end, "ENTRY", f"{sig['model']} {side} {K} {expiry} lots={sz['lots']} fill={entry_fill:.2f} q={score}")
        events.append(("ENTRY", str(t_end), f"{sig['model']} {side} {K}"))
        self._new_mgr, self._new_pid = mgr, pid
