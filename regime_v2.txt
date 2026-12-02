"""Market regime scorecard (stage 1). Pure functions: no Streamlit, no network, so they can be tested alone.

Two questions are answered from data the dashboard already has:
  1. Is the market TRENDING or SIDEWAYS?   (efficiency of TODAY's candles, EMA trend, price vs VWAP)
  2. Which way is the pressure?            (a direction score from trend, VWAP, today's move, global cues, heavyweights, breadth)
Overlays (volatile / expiry / event) change HOW to trade, not WHICH way.
This is display and logging only. It never blocks or changes an alert. It is a reading of today, not a prediction.
"""
import math

MIN_TODAY_BARS = 18          # five-minute candles of TODAY needed before the regime is judged (about 10:45 IST)
STRETCH_ATR = 3.0            # price this many ATR away from VWAP = stretched


def _ok(x):
    return x is not None and x == x and not (isinstance(x, float) and math.isinf(x))


def score(inp):
    """inp keys (all optional except where noted; missing = not scored):
         trend ("UP"/"DOWN"/"SIDEWAYS"/"NA"), er (signed efficiency of today's last bars), spot, vwap, atr,
         global_score (-1..1), gift_pct, heavy_pct (weighted % of heavyweights), heavy_up, heavy_down,
         breadth_pct (% of F&O stocks up), vix, vix_chg, pcr, expiry_day (bool), event_soon (bool), today_bars, gap_pct
       Returns a dict: regime, regime_text, direction, direction_text, adx_text, vix_text, overlays, rows, early."""
    rows = []                                                    # (factor, reading, points, why)
    d = 0.0
    maxd = 0.0

    def add(factor, reading, pts, why, weight):
        nonlocal d, maxd
        d += pts
        maxd += weight
        rows.append(dict(Factor=factor, Reading=reading, Points=pts, Why=why))

    def info(factor, reading, why):
        rows.append(dict(Factor=factor, Reading=reading, Points=None, Why=why))

    tr = inp.get("trend") or "NA"
    if tr in ("UP", "DOWN", "SIDEWAYS"):
        add("5-min trend (EMA 9 / 21)", tr, {"UP": 2.0, "DOWN": -2.0, "SIDEWAYS": 0.0}[tr],
            "Price above both EMAs and EMAs rising = up. Mirror for down. Anything else = no clean trend.", 2.0)
    else:
        info("5-min trend (EMA 9 / 21)", "not enough candles", "Needs about 60 five-minute candles.")

    sp, vw, at = inp.get("spot"), inp.get("vwap"), inp.get("atr")
    dist = None
    if _ok(sp) and _ok(vw) and _ok(at) and at > 0:
        dist = (sp - vw) / at
        pts = 1.5 if dist > 0.5 else 0.5 if dist > 0 else -1.5 if dist < -0.5 else -0.5
        add("Price vs VWAP", f"{dist:+.2f} ATR", pts,
            "VWAP is the day's average price paid. Far above it = buyers in control, far below = sellers.", 1.5)
    else:
        info("Price vs VWAP", "n/a", "VWAP not ready yet.")

    er = inp.get("er")
    if _ok(er):
        add("Today's net move (efficiency)", f"{er:+.2f}", 1.0 if er >= 0.30 else -1.0 if er <= -0.30 else 0.0,
            "Net move of the last 2 hours divided by the total distance travelled. +1 = straight up, near 0 = going nowhere, -1 = straight down.", 1.0)

    g = inp.get("global_score")
    if _ok(g):
        gp = inp.get("gift_pct")
        add("Global cues", f"{g:+.2f}" + (f" (Gift {gp:+.2f}%)" if _ok(gp) and gp else ""),
            1.0 if g >= 0.3 else -1.0 if g <= -0.3 else 0.0,
            "US / Asia / Europe, crude, dollar, US yield and Gift Nifty combined. Above +0.3 helps, below -0.3 hurts.", 1.0)

    hp = inp.get("heavy_pct")
    if _ok(hp):
        add("Heavyweights", f"{hp:+.2f}% ({inp.get('heavy_up', 0)} up / {inp.get('heavy_down', 0)} down)",
            1.0 if hp >= 0.15 else -1.0 if hp <= -0.15 else 0.0,
            "The biggest stocks decide the index. If they disagree with the index, the move is weak.", 1.0)

    bp = inp.get("breadth_pct")
    if _ok(bp):
        add("Breadth (F&O stocks up)", f"{bp:.0f}%", 1.0 if bp >= 60 else -1.0 if bp <= 40 else 0.0,
            "Above 60% rising = broad strength. Below 40% = broad weakness. Needs the market to be open.", 1.0)

    gp0 = inp.get("gap_pct")
    if _ok(gp0):
        info("Opening gap", f"{gp0:+.2f}% vs yesterday's close",
             "A big gap can run or fade. The first hour decides which, so wait for the regime before trusting early signals.")
    pcr = inp.get("pcr")
    if _ok(pcr):
        info("PCR (put / call OI)", f"{pcr:.2f}", "Shown, not scored: traders disagree on how to read it.")
    info("FII / DII", "see Market view", "Published after the close, so it is yesterday's picture. Not scored.")

    # ---- strength: efficiency ratio of today's candles (ADX is NOT used: it mixes in yesterday's candles and reads high on plain noise) ----
    if not _ok(er):
        adx_text, strength = "n/a", None
    elif abs(er) >= 0.45:
        adx_text, strength = f"efficiency {abs(er):.2f}: strong trend", 3
    elif abs(er) >= 0.30:
        adx_text, strength = f"efficiency {abs(er):.2f}: trend building", 2
    elif abs(er) >= 0.20:
        adx_text, strength = f"efficiency {abs(er):.2f}: weak", 1
    else:
        adx_text, strength = f"efficiency {abs(er):.2f}: no trend", 0
    rows.insert(0, dict(Factor="Trend strength (today's efficiency)", Reading=adx_text, Points=None,
                        Why="How straight today's move is. Over 0.45 = trending, under 0.20 = going nowhere. Built from TODAY's candles only."))

    # ---- volatility ----
    vix, vc = inp.get("vix"), inp.get("vix_chg")
    if _ok(vix):
        vix_text = (f"{vix:.1f} " + ("high, premiums expensive" if vix >= 20 else "elevated" if vix >= 17 else "normal" if vix >= 12 else "low, premiums cheap")
                    + (f", up {vc:.1f}% today" if _ok(vc) and vc >= 5 else ""))
    else:
        vix_text = "n/a"
    rows.append(dict(Factor="India VIX", Reading=vix_text, Points=None,
                     Why="VIX is the market's fear / expected swing. High VIX = options cost more, so buyers need a bigger move."))

    overlays = []
    if (_ok(vix) and vix >= 20) or (_ok(vc) and vc >= 8):
        overlays.append("VOLATILE")
    if inp.get("expiry_day"):
        overlays.append("EXPIRY DAY")
    if inp.get("event_soon"):
        overlays.append("EVENT SOON")

    stretch_side = None
    if dist is not None and abs(dist) >= STRETCH_ATR:
        overlays.append("STRETCHED")
        stretch_side = "CE" if dist > 0 else "PE"
    hp_ = inp.get("heavy_pct")
    hv_disagree = False
    tb = inp.get("today_bars")
    early = (not _ok(er)) or (tb is not None and tb < MIN_TODAY_BARS)
    norm = d / maxd * 10 if maxd else 0.0                         # -10 .. +10
    if norm >= 4:
        dtext = "UP pressure"
    elif norm <= -4:
        dtext = "DOWN pressure"
    elif norm >= 2:
        dtext = "mild up"
    elif norm <= -2:
        dtext = "mild down"
    else:
        dtext = "no clear direction"

    if _ok(hp_) and not (hp_ == 0 and not (inp.get("heavy_up") or 0) and not (inp.get("heavy_down") or 0)) and (
            (norm >= 2 and hp_ <= -0.15) or (norm <= -2 and hp_ >= 0.15)):
        overlays.append("HEAVYWEIGHTS DISAGREE")
        hv_disagree = True

    if early:
        regime = "TOO EARLY"
    elif strength is not None and strength >= 2 and abs(norm) >= 3 and (
            (norm > 0 and (tr == "UP" or (strength >= 3 and tr != "DOWN"))) or (norm < 0 and (tr == "DOWN" or (strength >= 3 and tr != "UP")))):
        regime = "TREND UP" if norm > 0 else "TREND DOWN"
    elif strength is not None and strength <= 1 and tr in ("SIDEWAYS", "NA"):
        regime = "SIDEWAYS"
    elif strength is not None and strength <= 1:
        regime = "SIDEWAYS"                                       # weak ADX beats a one-off EMA read
    else:
        regime = "UNCLEAR"                                        # ADX building or factors disagree: wait for confirmation

    return dict(regime=regime, regime_text=REGIME_TEXT[regime], direction=round(norm, 1), direction_text=dtext,
                adx_text=adx_text, vix_text=vix_text, overlays=overlays, rows=rows, early=early,
                playbook=PLAYBOOK.get(regime), overlay_notes=[OVERLAY_NOTE[o] for o in overlays],
                stretch_side=stretch_side, hv_disagree=hv_disagree, today_bars=tb)


def fit(side, reg):
    """How does a CE / PE alert sit with the regime? Display and log only. Returns (label, level) with level ok / warn / bad."""
    if not reg or reg.get("early"):
        return "regime not ready", "warn"
    r = reg["regime"]
    if reg.get("hv_disagree") and r in ("TREND UP", "TREND DOWN") and ((r == "TREND UP") == (side == "CE")):
        return (f"WITH the regime, but the heavyweights DISAGREE with the index: a {side} here is a weaker move", "warn")
    if reg.get("stretch_side") == side and r in ("TREND UP", "TREND DOWN"):
        return (f"WITH the regime, but price is STRETCHED far from VWAP: chasing a {side} here risks a pullback", "warn")
    if r == "TREND UP":
        return ("WITH the regime (CE in an up-trend)", "ok") if side == "CE" else ("AGAINST the regime (PE in an up-trend)", "bad")
    if r == "TREND DOWN":
        return ("WITH the regime (PE in a down-trend)", "ok") if side == "PE" else ("AGAINST the regime (CE in a down-trend)", "bad")
    if r == "SIDEWAYS":
        return "SIDEWAYS day: option buyers usually fight time decay", "bad"
    return "UNCLEAR regime: wait for confirmation, keep size small", "warn"


def log_text(reg, side=None):
    """Short text for the Sheet note, e.g. 'REGIME SIDEWAYS (dir +1.0, ADX 16 weak) | SIDEWAYS day ...'."""
    if not reg:
        return ""
    s = f"REGIME {reg['regime']} (dir {reg['direction']:+.1f}, {reg['adx_text']})"
    if reg["overlays"]:
        s += " + " + "/".join(reg["overlays"])
    if side:
        s += " | " + fit(side, reg)[0]
    return s


REGIME_TEXT = {
    "TREND UP": "Buyers are in control and the trend is strong enough to follow.",
    "TREND DOWN": "Sellers are in control and the trend is strong enough to follow.",
    "SIDEWAYS": "No real trend. Price is moving in a range, so time decay hurts option buyers.",
    "UNCLEAR": "Trend is building or the factors disagree. Wait for confirmation.",
    "TOO EARLY": "Fewer than 18 five-minute candles of TODAY (judged from about 10:45). Before that, indicators still carry "
                 "yesterday's move, which can look like a trend on a gap day. Do not judge the day yet.",
}

PLAYBOOK = {
    "TREND UP": dict(
        fits="Directional buying: CE (ATM or 1 strike ITM) on small pullbacks to VWAP / EMA, or a bull call spread (cheaper, capped profit).",
        how="Stay in the trade and trail the stop (Plan B idea). Do not add on every repeat signal.",
        big="Big institutions ride the trend with futures longs and bull call spreads, and write puts below support.",
        avoid="Buying PE against the trend, and chasing a candle that is already far above VWAP."),
    "TREND DOWN": dict(
        fits="Directional buying: PE (ATM or 1 strike ITM) on small bounces to VWAP / EMA, or a bear put spread.",
        how="Stay in the trade and trail the stop. Do not add on every repeat signal.",
        big="Big institutions ride the trend with futures shorts and bear put spreads, and write calls above resistance.",
        avoid="Buying CE against the trend, and chasing a candle that is already far below VWAP."),
    "SIDEWAYS": dict(
        fits="For a buyer: usually nothing. If you trade, only at the edge of the range, with half size and a tight stop.",
        how="Expect fake breakouts. Most buy alerts fail on such days (our own paper log shows the same, but the sample is small).",
        big="Big institutions SELL premium on such days: short strangles or iron condors with a hedge, so time decay pays them. "
            "Selling has unlimited-risk sides, so it is for learning on paper only, not for you now.",
        avoid="Buying options all day on every signal. This is where paper losses pile up."),
    "UNCLEAR": dict(
        fits="Wait. Let the trend or the range show itself (a break and hold above / below the morning range).",
        how="If you must trade, half size and take the first target quickly.",
        big="Institutions also wait here, or hold small hedged positions until direction is clear.",
        avoid="Full-size entries before the regime is clear."),
    "TOO EARLY": dict(
        fits="Watch only. Note the opening range and the global mood.",
        how="Indicators need candles; the first 30 to 45 minutes are the noisiest.",
        big="Many institutions avoid the first 15 to 30 minutes.",
        avoid="Judging the whole day from the first few candles."),
}

OVERLAY_NOTE = {
    "VOLATILE": "VIX is high or jumping: options are expensive and swings are big. Prefer spreads, wider stop, smaller size.",
    "EXPIRY DAY": "Expiry day: time decay and gamma are extreme near the close. Moves are fast both ways. Keep size small.",
    "STRETCHED": "Price is far above / below its VWAP (3 ATR or more). The move has already run, so a fresh entry in the same direction "
                 "is a chase and a pullback is more likely. Wait for a pullback to VWAP / EMA, or use a smaller size.",
    "HEAVYWEIGHTS DISAGREE": "The biggest stocks are moving AGAINST the index direction. An index move without them is often weak and can reverse.",
    "EVENT SOON": "A high-impact event is due within 4 hours: the index can jump either way. Be flat or very small before it.",
}
