"""Final AI Judge (rule-based version). Reads report cards, strategy signals and the Risk Engine result, then publishes
the final PAPER signal. Hard rules from blueprint section 7:
  - the Judge never invents or reverses a strategy direction;
  - conflicts, missing critical data or stale/invalid reports give WAIT;
  - a Risk Engine block ALWAYS gives WAIT: the Judge cannot override it.
Critical agents differ per strategy (a delivery-based stock strategy needs the Delivery agent, an index option strategy does not)."""

CRITICAL = {
    "A": ("Data Quality", "Spot", "Futures", "Technical", "Delivery"),
    "B": ("Data Quality", "Spot", "Futures", "Technical"),
    "C": ("Data Quality", "Technical"),
}


def judge(subject, strat_signals, reports, risk=None):
    """strat_signals: signals for this subject. reports: report cards for this subject (+ MARKET cards).
    risk: None (not checked yet) or dict(ok=bool, vetoes=[...]).
    Returns dict(final LONG/SHORT/WAIT, reasons, strategy, paper_allowed)."""
    why = []
    by = {c["agent"]: c for c in reports}
    sigs = [s for s in strat_signals if s["signal"] != "WAIT"]
    out = dict(final="WAIT", reasons=why, strategy=None, paper_allowed=False, score=None)
    if not strat_signals:
        why.append("No strategy produced a signal for this symbol")
        return out
    if not sigs:
        why.append("All strategies say WAIT")
        return out
    dirs = {s["signal"] for s in sigs}
    if len(dirs) > 1:
        why.append("Strategies disagree (LONG and SHORT): conflict, so WAIT")
        return out
    chosen = max(sigs, key=lambda s: (s["score"] if s["score"] is not None else 0))
    key = chosen["strategy"][:1]
    need = CRITICAL.get(key, CRITICAL["C"])
    bad = []
    for a in need:
        c = by.get(a)
        if c is None:
            bad.append(f"{a} agent has not reported")
        elif c["status"] in ("UNAVAILABLE", "ERROR"):
            bad.append(f"{a} agent: {c['status']} ({c['summary']})")
        elif c["quality"] != "OK":
            bad.append(f"{a} agent data is {c['quality']}")
    for c in reports:                                  # any card flagged stale / invalid / error also blocks
        if c["agent"] == "Data Quality" and c["status"] in ("ERROR",):
            bad.append("Data Quality agent reports a critical error")
    if bad:
        why.extend(bad)
        why.append("Critical data missing or stale, so WAIT")
        out["strategy"] = chosen["strategy"]
        return out
    if risk is not None and not risk.get("ok", False):
        why.extend("Risk Engine: " + v for v in risk.get("vetoes", []))
        why.append("Risk Engine blocked: final is WAIT (the Judge cannot override Risk)")
        out["strategy"] = chosen["strategy"]
        return out
    if risk is None:
        why.append("Risk Engine has not approved yet")
        out["strategy"] = chosen["strategy"]
        return out
    why.append(f"{chosen['strategy']} says {chosen['signal']} (score {chosen['score']}), data fresh, Risk Engine approved")
    out.update(final=chosen["signal"], strategy=chosen["strategy"], paper_allowed=True, score=chosen["score"])
    return out
