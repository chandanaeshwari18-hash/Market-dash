"""Three independent strategy engines (blueprint section 5). Each publishes LONG / SHORT / WAIT + score + reasons + timeframe + data_asof.
Rule-based. Paper only. A strategy never checks risk itself: the Risk Engine and the Judge come after.
  A: High-delivery F&O stocks (delivery is context, never a signal on its own)
  B: Nifty / BankNifty long-premium options
  C: Adaptive: detects the regime, recommends a strategy family from a library with validation STATUS. It never activates an
     unvalidated strategy; with no approved strategy it answers WAIT / NO VALID STRATEGY."""
import hubcore as H
import hub as HB

HIGH_DELIV_RATIO, HIGH_DELIV_QTY = 1.2, 1.0         # starting assumptions to be validated


def _scores(cards):
    by = {c["agent"]: c for c in cards}
    g = lambda a: by[a]["score"] if a in by and by[a]["score"] is not None and by[a]["status"] in ("OK", "WARN") else None
    return by, g("Technical"), g("Futures"), g("Spot")


# ---------------------------------------------------------------- A
def strategy_a(subject, cards, snap, candidate=None):
    by, tech, fut, spot = _scores(cards)
    why = []
    asof = by["Technical"]["data_asof"] if "Technical" in by else None
    d = snap.get("delivery")
    if snap["kind"] != "STOCK":
        return H.signal("A: High-Delivery F&O Stocks", subject, "WAIT", 0, ["Strategy A applies to individual stocks only"], "5m", asof)
    if not d:
        return H.signal("A: High-Delivery F&O Stocks", subject, "WAIT", 0,
                        [snap.get("delivery_err") or "Delivery data not available: Strategy A cannot run without it"], "5m", asof)
    high = d["ratio"] >= HIGH_DELIV_RATIO and d["qty_ratio"] >= HIGH_DELIV_QTY
    if not high:
        return H.signal("A: High-Delivery F&O Stocks", subject, "WAIT", 10,
                        [f"Delivery {d['deliv_per']:.0f}% is not high vs its average {d['base_per']:.0f}% (ratio {d['ratio']:.2f})"], "5m", asof)
    why.append(f"High delivery: {d['deliv_per']:.0f}% vs average {d['base_per']:.0f}% (ratio {d['ratio']:.2f}, quantity {d['qty_ratio']:.2f}x)")
    if None in (tech, fut, spot):
        miss = [n for n, v in (("Technical", tech), ("Futures", fut), ("Spot", spot)) if v is None]
        return H.signal("A: High-Delivery F&O Stocks", subject, "WAIT", 20, why + [f"{', '.join(miss)} agent data missing"], "5m", asof)
    side = "LONG" if tech > 0 else "SHORT"
    sg = 1 if side == "LONG" else -1
    ok_t, ok_f, ok_s = sg * tech >= 40, sg * fut >= 25, sg * spot >= 0
    why.append(f"Technical {tech:+d} " + ("confirms" if ok_t else "does NOT confirm") + f" {side}")
    why.append(f"Futures price/OI/volume {fut:+d} " + ("confirms" if ok_f else "does NOT confirm"))
    why.append(f"Spot {spot:+d} " + ("agrees" if ok_s else "disagrees"))
    if candidate and candidate.get("direction_hint") != side:
        ok_t = False
        why.append("Scanner hint points the other way")
    if ok_t and ok_f and ok_s:
        return H.signal("A: High-Delivery F&O Stocks", subject, side, int(min(100, (abs(tech) + abs(fut) + abs(spot)) / 3)), why, "5m", asof)
    return H.signal("A: High-Delivery F&O Stocks", subject, "WAIT", 30, why + ["Delivery alone never gives a signal: price, volume and futures must confirm"], "5m", asof)


# ---------------------------------------------------------------- B
def strategy_b(subject, cards, reg, snap, ctx, cfg=None):
    """ctx: chain, F, T, atm, step, atr, lot_size, risk_ctx (for risk.check_trade), fut5, vwap_fut, now.
    Returns (signal, option_info). option_info = dict from hub.pick_contract plus 'grade'."""
    by, tech, fut, spot = _scores(cards)
    asof = by["Technical"]["data_asof"] if "Technical" in by else None
    nm = "B: Nifty & Bank Nifty Options"
    W = lambda sc, why, extra=None: (H.signal(nm, subject, "WAIT", sc, why, "5m", asof, extra), None)
    if None in (tech, fut, spot):
        miss = [n for n, v in (("Technical", tech), ("Futures", fut), ("Spot", spot)) if v is None]
        return W(0, [f"{', '.join(miss)} agent data missing"])
    total = 0.4 * tech + 0.3 * fut + 0.3 * spot
    why = [f"Technical {tech:+d}, Futures {fut:+d}, Spot {spot:+d} -> combined {total:+.0f}"]
    if reg is None or reg.get("early"):
        return W(int(abs(total)), why + ["Regime not ready yet (about 10:45 IST)"])
    if reg["regime"] not in ("TREND UP", "TREND DOWN"):
        return W(int(abs(total)), why + [f"Regime is {reg['regime']}: no clear trend, option buying is not favoured"])
    want = "LONG" if reg["regime"] == "TREND UP" else "SHORT"
    sg = 1 if want == "LONG" else -1
    if sg * total < 35 or sg * tech < 30:
        return W(int(abs(total)), why + [f"Regime {reg['regime']} but the agents do not confirm {want} strongly enough (need combined 35+ and Technical 30+)"])
    why.append(f"Regime {reg['regime']} and agents agree on {want}")
    cp = "CE" if want == "LONG" else "PE"
    ok_c, txt = HB.entry_confirm(ctx["fut5"], cp, ctx.get("vwap_fut"), ctx["now"])
    stretched = reg.get("stretch_side") == cp
    grade = "CONFIRMED" if (ok_c and not stretched) else "EARLY"
    why.append(txt)
    if stretched:
        why.append("Price is stretched far from VWAP: treated as EARLY (half risk)")
    if reg.get("hv_disagree"):
        why.append("Heavyweights disagree with the index (caution)")
    opt = HB.pick_contract(ctx["chain"], cp, ctx["F"], ctx["T"], ctx["atm"], ctx["step"], ctx["atr"], ctx["lot_size"], ctx["risk_ctx"], cfg, grade)
    opt["grade"] = grade
    if opt["cand"] is None or opt["reason"]:
        return (H.signal(nm, subject, "WAIT", int(abs(total)), why + [opt["reason"] or "NO QUALIFIED OPTION"], "5m", asof, dict(grade=grade, side=want)), opt)
    why.append(f"Contract {int(opt['cand']['strike'])} {cp}: delta {abs(opt['cand']['delta']):.2f}, spread {opt['cand']['spread_pct']:.1f}%")
    return H.signal(nm, subject, want, int(min(100, abs(total))), why, "5m", asof, dict(grade=grade, side=want)), opt


# ---------------------------------------------------------------- C
LIBRARY = [
    dict(name="Trend-following breakout + retest (A and B)", family="trend-following", regimes=("Uptrend", "Downtrend")),
    dict(name="Mean-reversion range fade", family="mean-reversion", regimes=("Sideways",)),
    dict(name="Opening-range breakout", family="breakout", regimes=("Uptrend", "Downtrend")),
    dict(name="Volatility-aware: smaller size or wait", family="volatility-aware", regimes=("High Volatility", "Event-driven")),
]


def regime_label(reg):
    """Blueprint labels: Uptrend, Downtrend, Sideways, High Volatility, Event-driven, Unclear."""
    if reg is None or reg.get("early"):
        return "Unclear"
    ov = reg.get("overlays", [])
    if "EVENT SOON" in ov:
        return "Event-driven"
    if "VOLATILE" in ov:
        return "High Volatility"
    return {"TREND UP": "Uptrend", "TREND DOWN": "Downtrend", "SIDEWAYS": "Sideways"}.get(reg["regime"], "Unclear")


def library_status(metrics, capital):
    """Validation status per strategy (blueprint 6). Only the trend-following family is being forward-tested (it IS Strategies A and B);
    the others stay RESEARCH until someone builds and backtests them. Status rules are fixed here, the AI cannot change them."""
    st = {}
    n = metrics["n"]
    if n >= 30 and metrics["total_net"] > 0 and metrics["expectancy"] > 0 and (metrics["profit_factor"] or 0) >= 1.3 and metrics["max_dd"] <= 0.03 * capital:
        s = "PAPER APPROVED"
    elif n >= 5 and metrics["max_dd"] > 0.05 * capital:
        s = "SUSPENDED"
    else:
        s = "PAPER VALIDATION"
    st["trend-following"] = s
    for fam in ("mean-reversion", "breakout", "volatility-aware"):
        st[fam] = "RESEARCH"
    return st


def strategy_c(subject, reg, metrics, capital, asof=None):
    """Returns (signal, plan). plan = dict(regime, strategy, status, headline, wait_for[list], avoid[list])."""
    label = regime_label(reg)
    stat = library_status(metrics, capital)
    cand = next((x for x in LIBRARY if label in x["regimes"]), None)
    status = stat.get(cand["family"]) if cand else None
    plan = dict(regime=label, strategy=cand["name"] if cand else None, status=status, library=[dict(name=x["name"], status=stat[x["family"]]) for x in LIBRARY])
    nm = "C: AI Adaptive Strategy"
    if label == "Uptrend" or label == "Downtrend":
        d = "LONG (CE)" if label == "Uptrend" else "SHORT (PE)"
        plan["headline"] = f"{label}: trade only WITH the trend using {cand['name']} ({status})"
        plan["wait_for"] = ["A 5-min candle closing in the trend direction beyond VWAP", "Risk Engine permission"]
        plan["avoid"] = ["Counter-trend trades", "Chasing price far from VWAP"]
        if status == "PAPER APPROVED":
            return H.signal(nm, subject, "LONG" if label == "Uptrend" else "SHORT", 60, [plan["headline"]], "5m", asof, dict(plan=plan)), plan
        return H.signal(nm, subject, "WAIT", 0, [plan["headline"], f"No PAPER APPROVED strategy yet ({status}): C does not trade, it only advises"], "5m", asof, dict(plan=plan)), plan
    if label == "Sideways":
        plan["headline"] = "Sideways: option buyers fight time decay. NO VALID STRATEGY for buying options today"
        plan["wait_for"] = ["A clear break of the day's range with a closing candle and volume", "Regime turning to a trend"]
        plan["avoid"] = ["Breakout entries inside the range (fake breakouts)", "Buying options near expiry"]
        plan["status"] = "NO VALID STRATEGY"
    elif label == "High Volatility":
        plan["headline"] = "High volatility: premiums are expensive and moves are violent. Wait, or use half size only on very clean setups"
        plan["wait_for"] = ["VIX to settle", "Price to come back toward VWAP"]
        plan["avoid"] = ["Chasing breakouts", "Full-size trades"]
    elif label == "Event-driven":
        plan["headline"] = "A high-impact event is near. Wait until it has passed and the first reaction candles have closed"
        plan["wait_for"] = ["The event to pass", "30 minutes of calmer price action afterwards"]
        plan["avoid"] = ["New entries just before the event"]
    else:
        plan["headline"] = "Regime unclear (usually before about 10:45 IST). Observe the opening range, do not trade yet"
        plan["wait_for"] = ["At least 18 five-minute candles for a regime reading"]
        plan["avoid"] = ["Early-morning entries"]
    return H.signal(nm, subject, "WAIT", 0, [plan["headline"]], "5m", asof, dict(plan=plan)), plan
