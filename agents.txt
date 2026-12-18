"""The ten specialist agents (blueprint section 4). Each one is a pure function: snapshot in, report card out.
Agents never call each other and never touch the broker feed: the app builds the snapshot from the Hub's data.
Missing data gives status UNAVAILABLE (never an invented value). Scores run from -100 (bearish) to +100 (bullish) where a direction applies.

snapshot keys (all optional unless said): now*, subject*, kind* ('INDEX'/'STOCK'), market_open, feed_live, spot, prev_close, spot5, fut5, fut_ltp,
chain_n, vix, vix_chg, global_score, gift_pct, heavy_pct, events[list of dict(title, impact, country, when)], delivery (dict) / delivery_err,
idx_fut5 (for correlation), journal (list of Hub_journal rows)."""
import numpy as np
import pandas as pd
import hubcore as H
import scanner as SC


def _clip(x, lim=100.0):
    return float(max(-lim, min(lim, x)))


def _sgn_txt(x):
    return "bullish" if x > 15 else "bearish" if x < -15 else "neutral"


def delivery_agent(s):
    sub = s["subject"]
    if s["kind"] != "STOCK":
        return H.card("Delivery", sub, "NA", "Delivery data applies only to cash-equity shares, not to indices or options")
    d = s.get("delivery")
    if not d:
        return H.card("Delivery", sub, "UNAVAILABLE", s.get("delivery_err") or "Delivery feed not connected or no history for this stock",
                      quality="INCOMPLETE")
    f = [f"Previous session ({d['last_date']}) delivery {d['deliv_per']:.1f}% vs {d['n_base']}-session average {d['base_per']:.1f}% (ratio {d['ratio']:.2f})",
         f"Delivery quantity {d['qty_ratio']:.2f}x its average"]
    high = d["ratio"] >= 1.2 and d["qty_ratio"] >= 1.0
    f.append("HIGH delivery (starting assumption: ratio >= 1.2 and quantity >= 1.0x)" if high else "Delivery not unusually high")
    f.append("Delivery alone never gives a LONG/SHORT: it is context only")
    return H.card("Delivery", sub, "OK", f"Delivery {d['deliv_per']:.0f}% ({d['ratio']:.2f}x average): {'high' if high else 'normal'}", f,
                  score=None, data_asof=None)


def spot_agent(s):
    sub, now = s["subject"], s["now"]
    sp, pc = s.get("spot"), s.get("prev_close")
    if not sp:
        return H.card("Spot", sub, "UNAVAILABLE", "No spot price", quality="INCOMPLETE")
    f, sc = [], 0.0
    if pc:
        pct = (sp / pc - 1) * 100
        sc += _clip(pct * 40, 40)
        f.append(f"Spot {sp:,.1f}, {pct:+.2f}% vs previous close")
    else:
        f.append(f"Spot {sp:,.1f} (previous close missing)")
    asof = None
    d = SC.completed(s.get("spot5"), now) if s.get("spot5") is not None else None
    if d is not None and len(d) >= 12:
        hi, lo = d["high"].tail(6).max(), d["low"].tail(6).min()
        phi, plo = d["high"].iloc[-12:-6].max(), d["low"].iloc[-12:-6].min()
        st = 30 if (hi > phi and lo > plo) else -30 if (hi < phi and lo < plo) else 0
        sc += st
        f.append("Structure: higher highs and higher lows" if st > 0 else "Structure: lower highs and lower lows" if st < 0 else "Structure: mixed")
        asof = d.index[-1] + pd.Timedelta(minutes=5)
    ft = SC.features(s.get("fut5"), now) if s.get("fut5") is not None else None
    if ft:
        sc += _clip(ft["delta_proxy"] * 30, 30)
        f.append(f"Delta proxy (candle-based, NOT real order flow): {ft['delta_proxy']:+.2f}")
    sc = _clip(sc)
    return H.card("Spot", sub, "OK", f"Spot is {_sgn_txt(sc)} ({sc:+.0f})", f, score=round(sc), data_asof=asof,
                  quality="OK" if asof is not None or ft else "INCOMPLETE")


def futures_agent(s):
    sub, now = s["subject"], s["now"]
    ft = SC.features(s.get("fut5"), now) if s.get("fut5") is not None else None
    if not ft:
        return H.card("Futures", sub, "UNAVAILABLE", "Not enough completed futures candles", quality="INCOMPLETE")
    f, sc = [], 0.0
    if ft["vwap"] == ft["vwap"]:
        up = ft["close"] > ft["vwap"]
        sc += 25 if up else -25
        f.append(f"Futures close {ft['close']:,.1f} is {'above' if up else 'below'} VWAP {ft['vwap']:,.1f}")
    if s.get("fut_ltp") and s.get("spot"):
        f.append(f"Basis (futures minus spot): {s['fut_ltp'] - s['spot']:+.1f}")
    oc = ft["oi_chg_pct"]
    status = "OK"
    if oc == oc:
        pup = ft["close"] >= ft["day_open"]
        if pup and oc > 1:
            sc += 40; f.append(f"Long build-up: price up, OI {oc:+.1f}% today")
        elif (not pup) and oc > 1:
            sc -= 40; f.append(f"Short build-up: price down, OI {oc:+.1f}% today")
        elif pup and oc < -1:
            sc += 15; f.append(f"Short covering: price up, OI {oc:+.1f}% today (weaker)")
        elif (not pup) and oc < -1:
            sc -= 15; f.append(f"Long unwinding: price down, OI {oc:+.1f}% today (weaker)")
        else:
            f.append(f"OI change small ({oc:+.1f}% today)")
    else:
        status = "WARN"
        f.append("Futures OI not available in these candles")
    if ft["vol_x"] == ft["vol_x"]:
        f.append(f"Last candle volume {ft['vol_x']:.1f}x the 20-candle average")
        if ft["vol_x"] >= SC.VOL_X:
            sc += 15 if sc > 0 else -15 if sc < 0 else 0
    sc = _clip(sc)
    return H.card("Futures", sub, status, f"Futures are {_sgn_txt(sc)} ({sc:+.0f})", f, score=round(sc), data_asof=ft["asof"])


def technical_agent(s):
    sub, now = s["subject"], s["now"]
    ft = SC.features(s.get("fut5"), now) if s.get("fut5") is not None else None
    if not ft:
        return H.card("Technical", sub, "UNAVAILABLE", "Not enough completed candles for EMA20/EMA50 and the 20-candle range", quality="INCOMPLETE")
    f, sc = [], 0.0
    up = ft["ema20"] > ft["ema50"]
    rising = ft["ema20"] > ft["ema20_prev"]
    if up and rising:
        sc += 30; f.append("EMA20 above EMA50 and rising")
    elif (not up) and (not rising):
        sc -= 30; f.append("EMA20 below EMA50 and falling")
    else:
        f.append("EMA20/EMA50 not aligned")
    if ft["breakout"]:
        sc += 40; f.append(f"Closed above the 20-candle high {ft['hi20']:,.1f} (breakout)")
    elif ft["breakdown"]:
        sc -= 40; f.append(f"Closed below the 20-candle low {ft['lo20']:,.1f} (breakdown)")
    else:
        f.append(f"Inside the 20-candle range {ft['lo20']:,.1f} to {ft['hi20']:,.1f}")
    if ft["vwap"] == ft["vwap"]:
        a = ft["close"] > ft["vwap"]
        sc += 20 if a else -20
        f.append(f"Price {'above' if a else 'below'} VWAP")
    sc = _clip(sc)
    return H.card("Technical", sub, "OK", f"Technicals are {_sgn_txt(sc)} ({sc:+.0f})", f, score=round(sc), data_asof=ft["asof"])


def macro_agent(s):
    vix, vc, gs, gift = s.get("vix"), s.get("vix_chg"), s.get("global_score"), s.get("gift_pct")
    ok = lambda x: x is not None and x == x
    if not any(ok(x) for x in (vix, gs, gift)):
        return H.card("Macro", "MARKET", "UNAVAILABLE", "No macro data", quality="INCOMPLETE")
    f, sc, st = [], 0.0, "OK"
    if ok(gs):
        sc += _clip(gs * 60, 60); f.append(f"Global cues score {gs:+.2f} (-1 to +1)")
    if ok(gift):
        sc += _clip(gift * 40, 40); f.append(f"Gift Nifty {gift:+.2f}%")
    if ok(vix):
        t = f"India VIX {vix:.1f}" + (f" ({vc:+.1f}% today)" if ok(vc) else "")
        if vix >= 22 or (ok(vc) and vc >= 8):
            st = "WARN"; t += ": elevated, option premiums are expensive and moves can be sharp"
        f.append(t)
    f.append("Crude, USD/INR and bond yields are only counted inside the global score when the feed supplies them")
    sc = _clip(sc)
    return H.card("Macro", "MARKET", st, f"Macro backdrop {_sgn_txt(sc)} ({sc:+.0f})", f, score=round(sc))


def events_agent(s):
    now = s["now"]
    ev = s.get("events")
    if ev is None:
        return H.card("RBI/Fed Events", "MARKET", "UNAVAILABLE", "Event calendar not available", quality="INCOMPLETE")
    n = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
    soon, today = [], []
    for e in ev:
        try:
            w = e["when"].replace(tzinfo=None) if getattr(e["when"], "tzinfo", None) else e["when"]
            hrs = (w - n).total_seconds() / 3600.0
        except Exception:
            continue
        if e.get("impact") == "High" and e.get("country") in ("USD", "INR") and -0.25 <= hrs <= 24:
            today.append((hrs, e))
            if hrs <= 4:
                soon.append((hrs, e))
    f = [f"{e['title']} ({e['country']}) in {h:.1f} h" for h, e in sorted(today, key=lambda x: x[0])[:6]]
    key = [e for _, e in today if any(k in str(e["title"]).upper() for k in ("RBI", "MPC", "FOMC", "FED", "REPO"))]
    if key:
        f.append("RBI/Fed related event inside 24 h")
    if soon:
        return H.card("RBI/Fed Events", "MARKET", "WARN", f"{len(soon)} high-impact event(s) within 4 hours: event risk", f)
    return H.card("RBI/Fed Events", "MARKET", "OK", "No high-impact event within 4 hours" if not today else f"{len(today)} high-impact event(s) later within 24 h", f)


def news_agent(s):
    if s["kind"] != "STOCK":
        return H.card("Stock News", s["subject"], "NA", "Stock news agent applies to individual stocks")
    n = s.get("news")
    if not n:
        return H.card("Stock News", s["subject"], "UNAVAILABLE", "News feed not connected yet (next stage). Check company announcements yourself before trusting a stock signal",
                      quality="INCOMPLETE")
    return H.card("Stock News", s["subject"], "OK", str(n.get("summary", "")), n.get("findings", []), data_asof=n.get("asof"))


def correlation_agent(s):
    sub = s["subject"]
    if s["kind"] != "STOCK":
        return H.card("Stock-Macro Correlation", sub, "NA", "Applies to individual stocks")
    a, b = s.get("fut5"), s.get("idx_fut5")
    if a is None or b is None:
        return H.card("Stock-Macro Correlation", sub, "UNAVAILABLE", "Index candles missing", quality="INCOMPLETE")
    ra, rb = a["close"].pct_change(), b["close"].pct_change()
    j = pd.concat([ra, rb], axis=1, join="inner").dropna()
    if len(j) < 100:
        return H.card("Stock-Macro Correlation", sub, "UNAVAILABLE", f"Only {len(j)} common candles: too few for a correlation", quality="INCOMPLETE")
    c = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
    return H.card("Stock-Macro Correlation", sub, "OK", f"5-min return correlation with the index {c:+.2f} (n={len(j)})",
                  [f"Correlation {c:+.2f} over {len(j)} five-minute returns (about {len(j) // 75} sessions)", "Correlation is not causation and changes over time"])


def data_quality_agent(s):
    sub, now = s["subject"], s["now"]
    n = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
    f, issues, q, st = [], [], "OK", "OK"
    if not s.get("feed_live", True):
        return H.card("Data Quality", sub, "ERROR", "Feed is not live today (holiday or Kite feed down)", ["Everything shown is from the last trading day"], quality="STALE")
    if not s.get("market_open", True):
        return H.card("Data Quality", sub, "WARN", "Market is closed: data is from the last session", quality="STALE")
    d = s.get("fut5")
    if d is None or len(d) == 0:
        return H.card("Data Quality", sub, "ERROR", "No futures candles", quality="INCOMPLETE")
    c = SC.completed(d, now)
    if len(c) == 0:
        return H.card("Data Quality", sub, "ERROR", "No completed candle yet", quality="INCOMPLETE")
    last_end = c.index[-1] + pd.Timedelta(minutes=5)
    age = (n - last_end).total_seconds() / 60.0
    f.append(f"Last completed 5-min candle ended {last_end:%H:%M} ({age:.0f} min ago)")
    if age > 15:
        st, q = "ERROR", "STALE"; issues.append(f"candle data is {age:.0f} min old")
    elif age > 8:
        st, q = "WARN", "STALE"; issues.append(f"last candle is {age:.0f} min old")
    today = c[c.index.date == n.date()]
    if len(today):
        exp = int(((last_end - pd.Timestamp(n.date()).replace(hour=9, minute=15)).total_seconds() / 60) // 5)
        miss = exp - len(today)
        f.append(f"Today's candles: {len(today)} of {exp} expected")
        if miss >= 3:
            st = "WARN" if st == "OK" else st
            q = "INCOMPLETE" if q == "OK" else q
            issues.append(f"{miss} candles missing today")
    if d.index.duplicated().any():
        st = "WARN" if st == "OK" else st
        issues.append("duplicate candle timestamps")
    if c[["open", "high", "low", "close"]].iloc[-1].isna().any():
        st, q = "ERROR", "INVALID"; issues.append("last candle has missing prices")
    if s["kind"] == "INDEX" and s.get("chain_n") is not None:
        f.append(f"Option strikes with quotes: {s['chain_n']}")
        if s["chain_n"] < 8:
            st = "WARN" if st == "OK" else st
            q = "INCOMPLETE" if q == "OK" else q
            issues.append("option chain is thin")
    return H.card("Data Quality", sub, st, "Data is fresh and complete" if not issues else "Issues: " + "; ".join(issues), f, quality=q,
                  data_asof=last_end)


def performance_agent(s, hub_mod=None):
    import hub as HB
    rows = s.get("journal") or []
    m = HB.metrics(rows)
    if m["n"] == 0:
        return H.card("Performance Review", "MARKET", "NA", "No finished paper trades yet")
    pf = "n/a" if m["profit_factor"] is None else f"{m['profit_factor']:.2f}"
    f = [f"{m['n']} finished trades, win rate {m['win_rate']:.0f}%", f"Expectancy Rs {m['expectancy']:,.0f} per trade, profit factor {pf}",
         f"Average win Rs {m['avg_win']:,.0f}, average loss Rs {m['avg_loss']:,.0f}, max drawdown Rs {m['max_dd']:,.0f}",
         f"Total net Rs {m['total_net']:,.0f} after charges and slippage"]
    sl_n = sum(1 for r in rows if str(r.get("outcome")) == "SL")
    f.append(f"Stopped out: {sl_n} of {m['n']} (false-signal proxy)")
    if m["small_sample"]:
        f.append(f"Sample is small ({m['n']} trades): not enough to judge")
    return H.card("Performance Review", "MARKET", "WARN" if m["small_sample"] else "OK",
                  f"{m['n']} trades, expectancy Rs {m['expectancy']:,.0f}" + (" (small sample)" if m["small_sample"] else ""), f)


def run_all(s):
    """All ten report cards for one subject (MARKET-wide cards carry subject MARKET)."""
    return [delivery_agent(s), spot_agent(s), futures_agent(s), technical_agent(s), macro_agent(s), events_agent(s),
            news_agent(s), correlation_agent(s), data_quality_agent(s), performance_agent(s)]
