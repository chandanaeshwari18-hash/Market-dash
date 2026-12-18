"""AI Trading Intelligence Hub v1 (intraday, rule-based, paper only). Pure functions, no Streamlit / network code.

Flow: regime -> direction -> strike ranking -> levels -> Time Machine (3 scenarios) -> Risk Engine veto -> CONFIRM / WAIT / NO TRADE.
Nothing here places or changes an order. The confidence number is a RULE SCORE, not a win probability."""
import math
import datetime as _dt
import pandas as pd
import engine as E
import risk as RK

SL_ATR, T1_ATR, T2_ATR = 1.5, 2.25, 3.75       # index move (in 5-min ATRs) used for the stop and the two targets
WIDTH = 3                                       # strikes each side of ATM that are considered for the main contract


def _num(x, d=float("nan")):
    try:
        v = float(x)
        return v if v == v else d
    except Exception:
        return d


def _model(F, K, T, iv, cp):
    return E.bs_price(F, K, max(T, 1e-6), iv, cp)


def rank_strikes(chain, side, F, T, atm, step, width=WIDTH, max_spread=RK.DEFAULTS["max_spread_pct"], min_delta=0.30):
    """Score the option contracts near ATM on the given side (CE / PE). Returns a list of dicts, best first.
    Needs ltp, bid, ask, oi, vol, iv(%), delta, theta. Contracts without a two-sided quote are dropped."""
    p = "ce_" if side == "CE" else "pe_"
    out = []
    for k in chain.index:
        if abs(k - atm) > width * step + 1e-9:
            continue
        r = chain.loc[k]
        bid, ask, ltp = _num(r.get(p + "bid"), 0.0), _num(r.get(p + "ask"), 0.0), _num(r.get(p + "ltp"), 0.0)
        iv, dl, th = _num(r.get(p + "iv")), _num(r.get(p + "delta")), _num(r.get(p + "theta"))
        if not (ask > 0 and bid > 0 and ltp > 0 and iv == iv and dl == dl):
            continue
        mid = (ask + bid) / 2.0
        spread = (ask - bid) / mid * 100.0
        oi, vol = _num(r.get(p + "oi"), 0.0), _num(r.get(p + "vol"), 0.0)
        adl = abs(dl)
        if adl < min_delta:                                   # too far out of the money: lottery ticket, not a trade
            continue
        s = 100.0 - abs(adl - 0.50) * 180.0                 # delta near 0.5 (responds to the index, not too expensive)
        s -= spread * 8.0                                   # tight spread
        s -= (abs(th) / ask * 100.0) * 1.5 if th == th else 0.0   # time decay as % of premium per day
        s += min(math.log10(oi + 1.0), 7.0) * 2.0 + min(math.log10(vol + 1.0), 7.0) * 2.0
        out.append(dict(strike=float(k), side=side, ltp=ltp, bid=bid, ask=ask, entry=ask, spread_pct=spread, oi=oi, vol=vol,
                        iv=iv, delta=dl, theta=th, score=s, sym=r.get(p + "sym"),
                        ok_quote=spread <= max_spread))
    out.sort(key=lambda d: d["score"], reverse=True)
    return out


def levels(cand, F, T, atr):
    """Index stop / targets from the 5-min ATR, repriced on the option with Black-Scholes and anchored to the real ask.
    Returns dict(sl, t1, t2, idx_sl, idx_t1, idx_t2) or None."""
    if not (atr and atr == atr and atr > 0):
        return None
    side, K, iv = cand["side"], cand["strike"], cand["iv"] / 100.0
    sgn = 1.0 if side == "CE" else -1.0
    base = _model(F, K, T, iv, side)

    def opt_at(mult):
        return cand["entry"] + (_model(F + sgn * mult * atr, K, T, iv, side) - base)

    sl, t1, t2 = max(opt_at(-SL_ATR), 0.05), opt_at(T1_ATR), opt_at(T2_ATR)
    return dict(sl=round(float(sl), 2), t1=round(float(t1), 2), t2=round(float(t2), 2),
                idx_sl=round(F - sgn * SL_ATR * atr, 1), idx_t1=round(F + sgn * T1_ATR * atr, 1), idx_t2=round(F + sgn * T2_ATR * atr, 1))


def time_machine(cand, F, T, atr, lots, lot_size, slip_pct=1.0):
    """Three what-if rows before the trade: index goes against us to the stop, stays flat for an hour, goes to target 1.
    Probability and expected value are NOT given: no honest data for them yet."""
    side, K, iv = cand["side"], cand["strike"], cand["iv"] / 100.0
    sgn = 1.0 if side == "CE" else -1.0
    qty = max(int(lots), 1) * int(lot_size)
    base = _model(F, K, T, iv, side)
    hour = 1.0 / (365.0 * 24.0)
    sc = [("Against us (to stop)", -SL_ATR * atr, 0.0), ("Sideways 1 hour", 0.0, hour), ("With us (to target 1)", T1_ATR * atr, 0.0)]
    rows, adverse_net = [], None
    for lab, mv, dtm in sc:
        px = cand["entry"] + (_model(F + sgn * mv, K, max(T - dtm, 1e-6), iv, side) - base)
        px = max(px, 0.05)
        pct = (px / cand["entry"] - 1.0) * 100.0
        cost = cand["entry"] * qty
        net = E.trade_costs(cost, pct, 2, slip_pct)["net_amt"]
        if adverse_net is None:
            adverse_net = net
        rows.append(dict(Scenario=lab, Index_move=round(sgn * mv, 1), Index_end=round(F + sgn * mv, 1),
                         Option_price=round(px, 1), Net_PnL=net,
                         R=round(net / abs(adverse_net), 2) if adverse_net else None))
    return dict(rows=rows, probability="Insufficient Data", expected_value="Insufficient Data")


def entry_confirm(fut5, side, vwap_fut, now):
    """Last COMPLETED 5-min candle must close in the trade direction, beyond VWAP and beyond the previous candle's close.
    Returns (ok, text)."""
    if fut5 is None or len(fut5) < 3:
        return False, "Not enough 5-min candles"
    nn = now.replace(tzinfo=None)
    df = fut5[fut5.index.date == nn.date()]
    df = df[df.index + _dt.timedelta(minutes=5) <= nn]          # completed candles only
    if len(df) < 2:
        return False, "Waiting for two completed candles today"
    last, prev = df.iloc[-1], df.iloc[-2]
    c, o, pc = float(last["close"]), float(last["open"]), float(prev["close"])
    up = side == "CE"
    dir_ok = (c > o) if up else (c < o)
    beat = (c > pc) if up else (c < pc)
    vw_ok = True if vwap_fut != vwap_fut or vwap_fut is None else ((c > vwap_fut) if up else (c < vwap_fut))
    if dir_ok and beat and vw_ok:
        return True, f"Last 5-min candle closed {'up' if up else 'down'}, {'above' if up else 'below'} VWAP and the previous close"
    miss = []
    if not dir_ok:
        miss.append("candle is not " + ("green" if up else "red"))
    if not beat:
        miss.append("no close beyond the previous close")
    if not vw_ok:
        miss.append("close on the wrong side of VWAP")
    return False, "Waiting: " + ", ".join(miss)


def decide(ctx, cfg=None):
    """ctx keys: name, reg, chain, F, T, spot, atm, step, atr, fut5, vwap_fut, now, lot_size, risk (dict for risk.check_global).
    Returns dict(action, side, confidence, reasons(list of (level, text)), cand, alt, lv, tm, risk, blockers)."""
    reasons, reg = [], ctx.get("reg")
    out = dict(action="NO TRADE", side=None, confidence=0, reasons=reasons, cand=None, alt=None, lv=None, tm=None, risk=None, blockers=[])

    gv = RK.check_global(ctx["risk"], cfg)
    side = None
    if reg and not reg.get("early"):
        side = {"TREND UP": "CE", "TREND DOWN": "PE"}.get(reg["regime"])
    if reg is None or reg.get("early"):
        reasons.append(("bad", "Regime not ready yet (needs about 10:45 IST)"))
    elif side is None:
        reasons.append(("bad", f"Regime is {reg['regime']}: no clear trend, option buying is not favoured"))
    else:
        reasons.append(("ok", f"Regime {reg['regime']} -> looking at {side}"))
    for v in gv:
        reasons.append(("bad", "Risk Engine: " + v))
    if side is None or gv:
        out["blockers"] = gv
        out["side"] = side
        return out
    out["side"] = side

    cands = rank_strikes(ctx["chain"], side, ctx["F"], ctx["T"], ctx["atm"], ctx["step"],
                         max_spread=(cfg or {}).get("max_spread_pct", RK.DEFAULTS["max_spread_pct"]))
    if not cands:
        reasons.append(("bad", "No contract with a live bid and ask near ATM"))
        return out
    cand = cands[0]
    lv = levels(cand, ctx["F"], ctx["T"], ctx["atr"])
    if lv is None:
        reasons.append(("bad", "ATR not available: cannot set a stop"))
        return out
    cand = dict(cand, sl=lv["sl"], lot_size=ctx["lot_size"])
    rk = RK.check_trade(cand, ctx["risk"], cfg)
    # if the best-ranked contract is vetoed (e.g. 1 lot too risky), try the next ones: a cheaper strike may fit
    if rk["vetoes"]:
        for alt in cands[1:]:
            lv2 = levels(alt, ctx["F"], ctx["T"], ctx["atr"])
            if lv2 is None:
                continue
            a2 = dict(alt, sl=lv2["sl"], lot_size=ctx["lot_size"])
            r2 = RK.check_trade(a2, ctx["risk"], cfg)
            if not r2["vetoes"]:
                cand, lv, rk = a2, lv2, r2
                break
    out.update(cand=cand, lv=lv, risk=rk)
    alt = next((c for c in cands if c["strike"] != cand["strike"]), None)
    out["alt"] = alt
    out["tm"] = time_machine(cand, ctx["F"], ctx["T"], ctx["atr"], max(rk["lots"], 1), ctx["lot_size"])
    reasons.append(("ok", f"Contract {int(cand['strike'])} {side}: delta {abs(cand['delta']):.2f}, spread {cand['spread_pct']:.1f}%"))
    for w in rk["warnings"]:
        reasons.append(("warn", w))
    if rk["vetoes"]:
        for v in rk["vetoes"]:
            reasons.append(("bad", "Risk Engine: " + v))
        out["blockers"] = rk["vetoes"]
        return out

    conf = 30 + min(abs(reg["direction"]), 10) * 3
    fit_lab, fit_lvl = None, None
    if reg.get("hv_disagree"):
        conf -= 10
        reasons.append(("warn", "Heavyweights disagree with the index"))
    stretched = reg.get("stretch_side") == side
    if stretched:
        conf -= 15
        reasons.append(("warn", "Price is stretched far from VWAP: chasing here risks a pullback"))
    if cand["spread_pct"] <= 1.5:
        conf += 10
    if 0.40 <= abs(cand["delta"]) <= 0.60:
        conf += 10
    conf -= 10 * len(rk["warnings"])

    ok, txt = entry_confirm(ctx["fut5"], side, ctx.get("vwap_fut"), ctx["now"])
    reasons.append(("ok" if ok else "warn", txt))
    if ok:
        conf += 20
    out["confidence"] = int(max(0, min(100, conf)))
    if ok and not stretched:
        out["action"] = "CONFIRM"
    else:
        out["action"] = "WAIT"
    return out


def metrics(rows):
    """Journal numbers from finished Hub trades (rows with outcome resolved and net_amt). Small samples are flagged."""
    done = []
    for r in rows:
        oc = str(r.get("outcome") or "")
        if oc in ("", "OPEN", "WAITING", "NO DATA", "T1 hit, runner open") or oc.startswith("NO DATA"):
            continue
        n = _num(r.get("net_amt"))
        if n == n:
            done.append((str(r.get("date")), str(r.get("time")), n))
    done.sort()
    nets = [x[2] for x in done]
    if not nets:
        return dict(n=0, wins=0, win_rate=0.0, avg_win=0.0, avg_loss=0.0, expectancy=0.0, profit_factor=None, max_dd=0.0,
                    total_net=0.0, small_sample=True)
    wins = [x for x in nets if x > 0]
    loss = [x for x in nets if x <= 0]
    gp, gl = sum(wins), -sum(loss)
    eq, peak, dd = 0.0, 0.0, 0.0
    for x in nets:
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return dict(n=len(nets), wins=len(wins), win_rate=100.0 * len(wins) / len(nets),
                avg_win=gp / len(wins) if wins else 0.0, avg_loss=-gl / len(loss) if loss else 0.0,
                expectancy=sum(nets) / len(nets), profit_factor=(gp / gl) if gl > 0 else None, max_dd=dd,
                total_net=sum(nets), small_sample=len(nets) < 30)


def day_state(rows, today):
    """Today's net result, consecutive losses at the end, and whether a trade on each index is still open (from Hub rows)."""
    net, seq, open_idx = 0.0, [], set()
    for r in sorted((r for r in rows if str(r.get("date")) == today), key=lambda r: str(r.get("time"))):
        oc = str(r.get("outcome") or "")
        if oc in ("", "OPEN", "WAITING", "T1 hit, runner open"):
            open_idx.add(str(r.get("index")))
            continue
        n = _num(r.get("net_amt"))
        if n == n:
            net += n
            seq.append(n)
    cl = 0
    for x in reversed(seq):
        if x <= 0:
            cl += 1
        else:
            break
    return dict(today_net=net, consec_losses=cl, open_idx=open_idx)


def pick_contract(chain, cp, F, T, atm, step, atr, lot_size, risk_ctx, cfg=None, grade="CONFIRMED"):
    """Best qualified option on one side (cp = 'CE' / 'PE'): rank near ATM, set levels, run the trade-level Risk checks, and fall
    back to the next-ranked strike when the best one is vetoed (e.g. 1 lot too risky). Never forces a strike.
    Returns dict(cand, lv, rk, alt, tm, reason). cand is None with reason 'NO QUALIFIED OPTION: ...' when nothing qualifies."""
    cands = rank_strikes(chain, cp, F, T, atm, step, max_spread=(cfg or {}).get("max_spread_pct", RK.DEFAULTS["max_spread_pct"]))
    if not cands:
        return dict(cand=None, lv=None, rk=None, alt=None, tm=None, reason="NO QUALIFIED OPTION: no contract with a live bid and ask near ATM")
    last_rk, last_c, last_lv = None, None, None
    for i, c in enumerate(cands):
        lv = levels(c, F, T, atr)
        if lv is None:
            return dict(cand=None, lv=None, rk=None, alt=None, tm=None, reason="NO QUALIFIED OPTION: ATR not available, cannot set a stop")
        cc = dict(c, sl=lv["sl"], t1=lv["t1"], t2=lv["t2"], lot_size=lot_size, grade=grade)
        rk = RK.check_trade(cc, risk_ctx, cfg)
        if not rk["vetoes"]:
            alt = next((x for x in cands if x["strike"] != c["strike"]), None)
            tm = time_machine(cc, F, T, atr, max(rk["lots"], 1), lot_size)
            return dict(cand=cc, lv=lv, rk=rk, alt=alt, tm=tm, reason="")
        if last_rk is None:
            last_rk, last_c, last_lv = rk, cc, lv
    return dict(cand=last_c, lv=last_lv, rk=last_rk, alt=None, tm=time_machine(last_c, F, T, atr, 1, lot_size), reason="NO QUALIFIED OPTION: " + "; ".join(last_rk["vetoes"]))
