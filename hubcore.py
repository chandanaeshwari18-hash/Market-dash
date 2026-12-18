"""Central Data Hub (in-memory version for the Streamlit app). Paper trading only; no order code anywhere.

Report-card format (blueprint section 8): agent, subject, status, summary, findings, score, data_asof, quality.
  status:  OK | WARN | NA (does not apply) | UNAVAILABLE (data missing: never invented) | ERROR
  quality: OK | STALE | INCOMPLETE | INVALID
Agents never talk to each other: they only write cards here, the Judge reads them."""
import datetime as _dt

STATUSES = ("OK", "WARN", "NA", "UNAVAILABLE", "ERROR")
QUALITIES = ("OK", "STALE", "INCOMPLETE", "INVALID")


def card(agent, subject, status, summary, findings=None, score=None, data_asof=None, quality="OK"):
    assert status in STATUSES and quality in QUALITIES, (status, quality)
    return dict(agent=agent, subject=subject, status=status, summary=summary, findings=findings or [],
                score=score, data_asof=data_asof, quality=quality)


def age_seconds(asof, now):
    """Seconds between a data timestamp and now (both naive or both aware). None when unknown."""
    if asof is None:
        return None
    try:
        a, n = asof, now
        if getattr(a, "tzinfo", None) is not None and getattr(n, "tzinfo", None) is None:
            a = a.replace(tzinfo=None)
        if getattr(n, "tzinfo", None) is not None and getattr(a, "tzinfo", None) is None:
            n = n.replace(tzinfo=None)
        return (n - a).total_seconds()
    except Exception:
        return None


def mark_stale(c, now, max_age_s):
    """Return the card with quality STALE when its data is older than max_age_s (cards without a timestamp stay as they are)."""
    ag = age_seconds(c.get("data_asof"), now)
    if ag is not None and ag > max_age_s and c["quality"] == "OK":
        c = dict(c, quality="STALE", summary=c["summary"] + f" (data is {ag / 60:.0f} min old)")
    return c


class Hub:
    """Shared store. reports[(agent, subject)] = card; signals[(strategy, subject)] = signal; health = list of events."""

    def __init__(self):
        self.reports, self.signals, self.finals, self.health = {}, {}, {}, []

    def write_report(self, c):
        self.reports[(c["agent"], c["subject"])] = c

    def reports_for(self, subject):
        return [c for (a, s), c in sorted(self.reports.items()) if s in (subject, "MARKET")]

    def write_signal(self, sig):
        self.signals[(sig["strategy"], sig["subject"])] = sig

    def signals_for(self, subject):
        return [s for (st, sub), s in sorted(self.signals.items()) if sub == subject]

    def log_health(self, now, text):
        self.health.append((now, text))
        del self.health[:-200]


def signal(strategy, subject, side, score, reasons, timeframe, data_asof, extra=None):
    """Strategy output (blueprint 7): LONG / SHORT / WAIT + score, reasons, timeframe, data_asof."""
    assert side in ("LONG", "SHORT", "WAIT")
    return dict(strategy=strategy, subject=subject, signal=side, score=score, reasons=list(reasons),
                timeframe=timeframe, data_asof=data_asof, extra=extra or {})
