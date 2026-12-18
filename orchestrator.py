"""Glue: snapshot -> 10 agents -> strategies -> Risk Engine -> Final Judge. Pure (no Streamlit, no network). Paper only."""
import hubcore as H
import agents as AG
import strategies as ST
import finaljudge as JD
import risk as RK
import hub as HB


def _risk_ctx(c):
    return dict(now=c["now"], market_open=bool(c.get("market_open")) and bool(c.get("feed_live", True)),
                holiday_or_feed_down=not c.get("feed_live", True), chain_ok=c.get("chain_n", 99) >= 5,
                is_expiry_day=bool(c.get("is_expiry_day")), vix=c.get("vix"), vix_chg=c.get("vix_chg"),
                event_soon=bool(c.get("event_soon")), today_net=c["state"]["today_net"], consec_losses=c["state"]["consec_losses"],
                open_position=c["subject"] in c["state"]["open_idx"], open_total=len(c["state"]["open_idx"]))


def _snap(c):
    keys = ("now", "subject", "kind", "market_open", "feed_live", "spot", "prev_close", "spot5", "fut5", "fut_ltp", "chain_n", "vix", "vix_chg",
            "global_score", "gift_pct", "heavy_pct", "events", "delivery", "delivery_err", "news", "idx_fut5", "journal")
    return {k: c.get(k) for k in keys}


def _explain(fin, sigs):
    """When every strategy says WAIT, show WHY (the last reason of the A and B signals) instead of a bare 'all WAIT'."""
    if fin["final"] == "WAIT" and fin["reasons"] == ["All strategies say WAIT"]:
        fin["reasons"] = [f"{s['strategy'][:1]}: {s['reasons'][-1]}" for s in sigs if s["strategy"][:1] in ("A", "B") and s["reasons"]
                          and not s["reasons"][-1].startswith("Strategy A applies")] or fin["reasons"]
    return fin


def evaluate_index(c, hub=None):
    """c keys: subject, now, state(day_state), cfg(risk cfg), reg, chain, F, T, atm, step, atr, lot_size, vwap_fut + snapshot keys."""
    c = dict(c, kind="INDEX")
    sub = c["subject"]
    snap = _snap(c)
    cards = AG.run_all(snap)
    if hub is not None:
        for k in cards:
            hub.write_report(k)
    rctx = _risk_ctx(c)
    gv = RK.check_global(rctx, c.get("cfg"))
    ctx = dict(chain=c["chain"], F=c["F"], T=c["T"], atm=c["atm"], step=c["step"], atr=c.get("atr"), lot_size=c["lot_size"],
               risk_ctx=rctx, fut5=c["fut5"], vwap_fut=c.get("vwap_fut"), now=c["now"])
    sig_b, opt = ST.strategy_b(sub, cards, c.get("reg"), snap, ctx, c.get("cfg"))
    sig_a = ST.strategy_a(sub, cards, snap)
    m = HB.metrics(c.get("journal") or [])
    sig_c, plan = ST.strategy_c(sub, c.get("reg"), m, (c.get("cfg") or {}).get("capital", RK.DEFAULTS["capital"]), sig_b["data_asof"])
    sigs = [sig_a, sig_b, sig_c]
    if hub is not None:
        for s in sigs:
            hub.write_signal(s)
    rk = None
    if sig_b["signal"] != "WAIT" and opt and opt["cand"] and not opt["reason"]:
        rk = dict(ok=not gv and not opt["rk"]["vetoes"], vetoes=list(gv) + list(opt["rk"]["vetoes"]), lots=opt["rk"]["lots"],
                  planned_loss=opt["rk"]["planned_loss"], limit=opt["rk"]["limit"])
    elif sig_b["signal"] != "WAIT":
        rk = dict(ok=False, vetoes=list(gv) + ([opt["reason"]] if opt else []), lots=0, planned_loss=0, limit=0)
    fin = JD.judge(sub, sigs, [x for x in cards if x["subject"] in (sub, "MARKET")], rk if rk is not None else dict(ok=bool(not gv), vetoes=list(gv)))
    fin = _explain(fin, sigs)
    out = dict(subject=sub, cards=cards, signals=sigs, plan=plan, option=opt, risk=rk, global_vetoes=gv, final=fin, grade=(opt or {}).get("grade"))
    if hub is not None:
        hub.finals[sub] = out
    return out


def evaluate_stock(c, hub=None):
    """Stock: Strategy A only. c['chain_fn']() -> dict(chain, F, T, atm, step, lot_size, atr) is called only when A says LONG/SHORT."""
    c = dict(c, kind="STOCK")
    sub = c["subject"]
    snap = _snap(c)
    cards = AG.run_all(snap)
    if hub is not None:
        for k in cards:
            hub.write_report(k)
    rctx = _risk_ctx(c)
    gv = RK.check_global(rctx, c.get("cfg"))
    sig_a = ST.strategy_a(sub, cards, snap, c.get("candidate"))
    if hub is not None:
        hub.write_signal(sig_a)
    opt, rk = None, None
    if sig_a["signal"] != "WAIT" and c.get("chain_fn"):
        d = c["chain_fn"]()
        cp = "CE" if sig_a["signal"] == "LONG" else "PE"
        opt = HB.pick_contract(d["chain"], cp, d["F"], d["T"], d["atm"], d["step"], d.get("atr"), d["lot_size"], rctx, c.get("cfg"), "CONFIRMED")
        opt["grade"] = "CONFIRMED"
        opt["meta"] = dict(expiry=d.get("expiry"), lot_size=d["lot_size"])
        if opt["cand"] is None or opt["reason"]:
            sig_a = dict(sig_a, signal="WAIT", reasons=sig_a["reasons"] + [opt["reason"] or "NO QUALIFIED OPTION"])
        else:
            rk = dict(ok=not gv and not opt["rk"]["vetoes"], vetoes=list(gv) + list(opt["rk"]["vetoes"]), lots=opt["rk"]["lots"],
                      planned_loss=opt["rk"]["planned_loss"], limit=opt["rk"]["limit"])
    fin = JD.judge(sub, [sig_a], [x for x in cards if x["subject"] in (sub, "MARKET")], rk if rk is not None else dict(ok=bool(not gv), vetoes=list(gv)))
    fin = _explain(fin, [sig_a])
    out = dict(subject=sub, cards=cards, signals=[sig_a], plan=None, option=opt, risk=rk, global_vetoes=gv, final=fin, grade="CONFIRMED")
    if hub is not None:
        hub.finals[sub] = out
    return out
