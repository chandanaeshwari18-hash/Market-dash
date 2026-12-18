"""Free Pre-Signal Scanner (blueprint section 3): finds CANDIDATES only. It is not a trade-signal engine.
Works on 5-minute futures candles (with volume, optional oi). Completed candles only. Never invents missing fields."""
import datetime as _dt
import numpy as np
import pandas as pd

LOOKBACK = 20        # completed 5-min candles for the range break / volume baseline (blueprint: 20)
VOL_X = 1.5          # candle volume vs baseline average: starting assumption, to be validated
MAX_CANDLE_AGE_MIN = 10


def completed(df, now):
    """Drop the candle that is still forming (candle start + 5 min must be <= now). now: naive or aware datetime."""
    if df is None or len(df) == 0:
        return df
    n = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
    return df[df.index + _dt.timedelta(minutes=5) <= n]


def vwap_series(df):
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    day = pd.Series(df.index.date, index=df.index)
    pv = (tp * df["volume"]).groupby(day).cumsum()
    v = df["volume"].groupby(day).cumsum()
    return pv / v.replace(0, np.nan)


def features(df, now):
    """Common numbers for the scanner and agents from completed 5-min candles. Returns dict or None when data is too thin."""
    c = completed(df, now)
    if c is None or len(c) < LOOKBACK + 2 or "volume" not in c.columns:
        return None
    last, prior = c.iloc[-1], c.iloc[-1 - LOOKBACK:-1]
    d = c["close"]
    e20, e50 = d.ewm(span=20, adjust=False).mean(), d.ewm(span=50, adjust=False).mean()
    vw = vwap_series(c)
    base_v = float(prior["volume"].mean())
    today = c[c.index.date == c.index[-1].date()]
    f = dict(asof=c.index[-1] + _dt.timedelta(minutes=5), close=float(last["close"]), open=float(last["open"]),
             hi20=float(prior["high"].max()), lo20=float(prior["low"].min()),
             vol_x=float(last["volume"] / base_v) if base_v > 0 else float("nan"),
             vwap=float(vw.iloc[-1]) if vw.iloc[-1] == vw.iloc[-1] else float("nan"),
             ema20=float(e20.iloc[-1]), ema50=float(e50.iloc[-1]), ema20_prev=float(e20.iloc[-6]),
             n=len(c), n_today=len(today), day_open=float(today["open"].iloc[0]) if len(today) else float("nan"),
             day_high=float(today["high"].max()) if len(today) else float("nan"),
             day_low=float(today["low"].min()) if len(today) else float("nan"),
             oi_chg_pct=float("nan"))
    f["breakout"] = f["close"] > f["hi20"]
    f["breakdown"] = f["close"] < f["lo20"]
    if "oi" in c.columns and len(today) >= 2 and float(today["oi"].iloc[0]) > 0 and float(today["oi"].iloc[-1]) > 0:
        f["oi_chg_pct"] = float((today["oi"].iloc[-1] / today["oi"].iloc[0] - 1) * 100)
    # candle-derived delta proxy: volume signed by where the candle closed inside its range (NOT real order flow)
    t6 = c.tail(6)
    rng = (t6["high"] - t6["low"]).replace(0, np.nan)
    f["delta_proxy"] = float((((t6["close"] - t6["open"]) / rng).fillna(0) * t6["volume"]).sum() / max(t6["volume"].sum(), 1))
    return f


def scan_symbol(symbol, fut5, now, prev_close=None, spot_last=None):
    """One candidate row or None. Fields: symbol, direction_hint, reason, timeframe, asof, quality, score, vol_x, day_pct."""
    f = features(fut5, now)
    if f is None:
        return None
    ag = (now.replace(tzinfo=None) - f["asof"]).total_seconds() / 60.0 if getattr(now, "tzinfo", None) else (now - f["asof"]).total_seconds() / 60.0
    quality = "OK" if ag <= MAX_CANDLE_AGE_MIN else "STALE"
    px = float(spot_last) if spot_last else f["close"]
    day_pct = (px / float(prev_close) - 1) * 100 if prev_close else float("nan")
    out = []
    for side in ("LONG", "SHORT"):
        up = side == "LONG"
        pts, why = 0, []
        if (f["breakout"] if up else f["breakdown"]):
            pts += 2
            why.append(f"{'broke above' if up else 'broke below'} the 20-candle {'high' if up else 'low'}")
        if f["vol_x"] == f["vol_x"] and f["vol_x"] >= VOL_X:
            pts += 1
            why.append(f"volume {f['vol_x']:.1f}x the 20-candle average")
        if f["vwap"] == f["vwap"] and ((f["close"] > f["vwap"]) if up else (f["close"] < f["vwap"])):
            pts += 1
            why.append("price on the right side of VWAP")
        if (f["ema20"] > f["ema50"] and f["ema20"] > f["ema20_prev"]) if up else (f["ema20"] < f["ema50"] and f["ema20"] < f["ema20_prev"]):
            pts += 1
            why.append("EMA20/EMA50 aligned")
        if day_pct == day_pct and ((day_pct >= 0.5) if up else (day_pct <= -0.5)):
            pts += 1
            why.append(f"day change {day_pct:+.1f}%")
        oc = f["oi_chg_pct"]
        if oc == oc and oc > 1.0 and ((f["close"] >= f["open"]) if up else (f["close"] <= f["open"])):
            pts += 1
            why.append(f"futures OI up {oc:.1f}% today")
        out.append((pts, side, why))
    pts, side, why = max(out, key=lambda x: x[0])
    if pts < 3:
        return None
    return dict(symbol=symbol, direction_hint=side, reason="; ".join(why), timeframe="5m", asof=f["asof"], quality=quality,
                score=pts, vol_x=round(f["vol_x"], 2) if f["vol_x"] == f["vol_x"] else None,
                day_pct=round(day_pct, 2) if day_pct == day_pct else None)


def scan_all(data, now, top=15):
    """data: {symbol: dict(fut5=DataFrame, prev_close=, spot_last=)}. Returns the best candidates, best first. Stale rows are kept
    but flagged (quality) so the Data Quality agent and the Judge can see them."""
    rows = []
    for sym, d in data.items():
        try:
            r = scan_symbol(sym, d.get("fut5"), now, d.get("prev_close"), d.get("spot_last"))
        except Exception:
            r = None
        if r:
            rows.append(r)
    rows.sort(key=lambda r: (r["quality"] != "OK", -r["score"], -(r["vol_x"] or 0)))
    return rows[:top]


def parse_delivery_csv(text, symbols=None):
    """NSE sec_bhavdata_full csv text -> {SYMBOL: dict(deliv_per, deliv_qty, traded_qty)} for EQ series. Pure function."""
    import io
    df = pd.read_csv(io.StringIO(text), skipinitialspace=True)
    df.columns = [str(c).strip().upper() for c in df.columns]
    need = {"SYMBOL", "SERIES", "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER"}
    if not need.issubset(df.columns):
        raise ValueError("unexpected delivery file columns: " + ",".join(df.columns[:12]))
    df["SERIES"] = df["SERIES"].astype(str).str.strip()
    df = df[df["SERIES"] == "EQ"]
    for c in ("TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    out = {}
    for r in df.itertuples():
        s = str(r.SYMBOL).strip()
        if symbols is not None and s not in symbols:
            continue
        if r.DELIV_PER == r.DELIV_PER:
            out[s] = dict(deliv_per=float(r.DELIV_PER), deliv_qty=float(r.DELIV_QTY), traded_qty=float(r.TTL_TRD_QNTY))
    return out


def delivery_context(days, symbol):
    """days: list of (date_str, {SYMBOL: dict}) oldest to newest. Previous-session delivery % vs the average of the sessions before it.
    Returns dict(last_date, deliv_per, base_per, ratio, qty_ratio, n_base) or None when there is not enough history."""
    ser = [(d, m[symbol]) for d, m in days if symbol in m]
    if len(ser) < 6:
        return None
    last_d, last = ser[-1]
    base = ser[-21:-1]
    bp = float(np.mean([x[1]["deliv_per"] for x in base]))
    bq = float(np.mean([x[1]["deliv_qty"] for x in base]))
    return dict(last_date=last_d, deliv_per=last["deliv_per"], base_per=bp, ratio=last["deliv_per"] / bp if bp > 0 else float("nan"),
                qty_ratio=last["deliv_qty"] / bq if bq > 0 else float("nan"), n_base=len(base))
