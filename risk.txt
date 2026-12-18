"""Independent Risk Engine for the AI Trading Intelligence Hub (blueprint section 9).

It is plain rules. No AI can change these limits and no AI output is read here. If it vetoes, the Hub can never say CONFIRM.
Paper trading only: this module never places or changes an order.
"""
import datetime as _dt

DEFAULTS = dict(
    capital=500000.0,          # paper capital (Rs). 0.5% risk needs about Rs 5 lakh for a 1-lot Nifty option trade
    risk_pct=0.5,              # CONFIRMED signal: max loss per trade at the stop, % of capital (blueprint 7)
    risk_pct_early=0.25,       # EARLY signal risk % (blueprint 7)
    daily_loss_pct=1.0,        # stop taking new trades for the day after this loss, % of capital
    min_rr=2.0,                # minimum reward/risk from entry to target 2 (blueprint 7)
    max_open_total=2,          # open paper positions across the whole portfolio
    max_consec_losses=3,       # this many losses in a row today = no more trades today
    no_trade_before="09:30",   # opening minutes: no new entries
    max_spread_pct=3.0,        # bid-ask spread above this = contract rejected
    stop_max_pct=40.0,         # option stop wider than this (% of premium) = too risky for the strike
    last_entry="14:30",        # no new intraday entry after this time
    vix_max=25.0,              # India VIX at or above this = abnormal volatility
    vix_jump_pct=10.0,         # VIX up this much today = abnormal volatility
    cost_buffer=1.20,          # extra 20% on the stop loss for charges and slippage
)


def _t(s):
    h, m = str(s).split(":")
    return _dt.time(int(h), int(m))


def check_global(ctx, cfg=None):
    """Gates that do not depend on a contract. Returns a list of veto texts (empty = clear)."""
    c = dict(DEFAULTS, **(cfg or {}))
    v = []
    now = ctx.get("now")
    if not ctx.get("market_open"):
        v.append("Market is closed")
    if ctx.get("holiday_or_feed_down"):
        v.append("Data feed is not live today (holiday or Kite feed down)")
    if not ctx.get("chain_ok", True):
        v.append("Option chain is incomplete or stale")
    if ctx.get("is_expiry_day"):
        v.append("Expiry day: no new trades (time decay and gamma are extreme)")
    vix, vc = ctx.get("vix"), ctx.get("vix_chg")
    if vix is not None and vix == vix and vix >= c["vix_max"]:
        v.append(f"India VIX {vix:.1f} is at or above {c['vix_max']:.0f}: abnormal volatility")
    if vc is not None and vc == vc and vc >= c["vix_jump_pct"]:
        v.append(f"India VIX is up {vc:.1f}% today: abnormal volatility")
    if ctx.get("event_soon"):
        v.append("High-impact event within 4 hours")
    limit_day = c["capital"] * c["daily_loss_pct"] / 100.0
    net = ctx.get("today_net") or 0.0
    if net <= -limit_day:
        v.append(f"Daily loss limit reached (today Rs {net:,.0f}, limit -Rs {limit_day:,.0f})")
    if (ctx.get("consec_losses") or 0) >= c["max_consec_losses"]:
        v.append(f"{ctx['consec_losses']} losses in a row today: no more trades today")
    if now is not None and now.time() < _t(c["no_trade_before"]):
        v.append(f"Before {c['no_trade_before']}: opening minutes, no new entries")
    if (ctx.get("open_total") or 0) >= c["max_open_total"]:
        v.append(f"{ctx['open_total']} paper positions already open (portfolio limit {c['max_open_total']})")
    if now is not None and now.time() > _t(c["last_entry"]):
        v.append(f"After {c['last_entry']}: no new intraday entries")
    return v


def check_trade(cand, ctx, cfg=None):
    """Gates for one contract. cand: entry, sl (option premium), lot_size, spread_pct, side.
    Returns dict(vetoes, warnings, lots, planned_loss, limit, per_lot_loss, per_lot_cost)."""
    c = dict(DEFAULTS, **(cfg or {}))
    v, w = [], []
    out = dict(vetoes=v, warnings=w, lots=0, planned_loss=0.0, limit=0.0, per_lot_loss=0.0, per_lot_cost=0.0)
    try:
        entry, sl, lot = float(cand["entry"]), float(cand["sl"]), int(cand["lot_size"])
    except Exception:
        v.append("Contract details missing")
        return out
    if entry <= 0 or lot <= 0:
        v.append("Contract details missing")
        return out
    sp = cand.get("spread_pct")
    if sp is None or sp != sp:
        v.append("No bid / ask quote: cannot judge the spread")
    elif sp > c["max_spread_pct"]:
        v.append(f"Spread {sp:.1f}% is above {c['max_spread_pct']:.1f}%")
    elif sp > 1.5:
        w.append(f"Spread {sp:.1f}% is wide-ish (slippage risk)")
    stop_pct = (entry - sl) / entry * 100.0
    if stop_pct > c["stop_max_pct"]:
        v.append(f"Option stop is {stop_pct:.0f}% of premium (above {c['stop_max_pct']:.0f}%)")
    per_lot_loss = max(entry - sl, 0.0) * lot * c["cost_buffer"]
    per_lot_cost = entry * lot
    early = str(cand.get("grade", "")).upper() == "EARLY"
    limit_trade = c["capital"] * (c["risk_pct_early"] if early else c["risk_pct"]) / 100.0
    limit_day = c["capital"] * c["daily_loss_pct"] / 100.0
    room_day = max(limit_day + (ctx.get("today_net") or 0.0), 0.0)
    limit = min(limit_trade, room_day)
    lots = int(limit // per_lot_loss) if per_lot_loss > 0 else 0
    lots = min(lots, int(c["capital"] // per_lot_cost)) if per_lot_cost > 0 else 0
    if lots < 1:
        v.append(f"1 lot risks Rs {per_lot_loss:,.0f} at the stop, above the allowed Rs {limit:,.0f} "
                 f"({'EARLY' if early else 'per trade'} {c['risk_pct_early'] if early else c['risk_pct']:g}% of Rs {c['capital']:,.0f})")
    try:
        t2 = float(cand["t2"])
        rr = (t2 - entry) / (entry - sl) if entry > sl else 0.0
        if rr < c["min_rr"]:
            v.append(f"Reward/risk to target 2 is 1:{rr:.1f}, below the minimum 1:{c['min_rr']:g}")
    except Exception:
        pass
    if per_lot_cost > c["capital"]:
        v.append(f"1 lot costs Rs {per_lot_cost:,.0f}, above the capital")
    if ctx.get("open_position"):
        v.append("A paper position on this index is still open: no second entry")
    out.update(lots=lots, planned_loss=round(lots * per_lot_loss), limit=round(limit), per_lot_loss=round(per_lot_loss),
               per_lot_cost=round(per_lot_cost))
    return out
