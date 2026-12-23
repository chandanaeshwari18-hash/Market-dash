"""Read-only market dashboard (Zerodha Kite Connect + global cues). NO order placement code."""
import hmac
import time as _time
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
import yfinance as yf
from kiteconnect import KiteConnect

import importlib
import engine as E
import stocks as K
import sheets_log as SL
import market_view as MV
import trackers as TR
import regime as RG
import hub as HB
import risk as RK
import hubcore as HC
import orchestrator as OR
import scanner as SC
import agents as _AG
import strategies as _ST0
import finaljudge as _FJ
try:                                                         # IVNI (Agent 11): optional and isolated - if these files are missing the rest of the app is unaffected
    import ivni_core as _IC, ivni_db as _ID, ivni_agent as _IA, ivni_hub as _IH
    IVNI_OK, IVNI_IMPORT_ERR = True, ""
except Exception as _ie:
    IVNI_OK, IVNI_IMPORT_ERR = False, f"{type(_ie).__name__}: {str(_ie)[:150]}"
for _m in (E, K, SL, MV, RG, HC, RK, HB, SC, _AG, _ST0, _FJ, OR) + ((_IC, _ID, _IA, _IH) if IVNI_OK else ()):          # pick up freshly uploaded files without a manual reboot
    importlib.reload(_m)

IST = ZoneInfo("Asia/Kolkata")
st.set_page_config(page_title="Market Dashboard", layout="wide", initial_sidebar_state="collapsed")

# ---------- colourful look (CSS only; works on both the light and the dark theme) ----------
try:                                           # Streamlit 1.46+ tells us which theme the viewer is using
    _THEME = str(st.context.theme.type)
except Exception:
    _THEME = ""
_DARK = _THEME == "dark"
_BG = {"dark": ("#0a0f1f", "#101a33", "#0c1c2e", "#14122e", "#0f2038"),
       "light": ("#f4f7ff", "#eef6ff", "#f1fbf6", "#ece9ff", "#e3f2ff")}.get(_THEME)
_BG_CSS = ("" if not _BG else
           f".stApp {{ background: linear-gradient(160deg, {_BG[0]} 0%, {_BG[1]} 50%, {_BG[2]} 100%); }}"
           f"[data-testid=\"stSidebar\"] {{ background: linear-gradient(180deg, {_BG[3]} 0%, {_BG[4]} 100%); }}")
st.markdown("""
<style>
""" + _BG_CSS + """
[data-testid="stSidebar"] { border-right: 2px solid #8b5cf655; }
h1, h2, h3 { background: linear-gradient(90deg, #0ea5e9, #8b5cf6 55%, #ec4899); -webkit-background-clip: text;
             -webkit-text-fill-color: transparent; font-weight: 800; }
[data-testid="stMetric"] { background: rgba(127,127,127,0.12); border: 1px solid rgba(127,127,127,0.25);
             border-left: 5px solid #0ea5e9; border-radius: 14px; padding: 10px 14px; }
[data-testid="column"]:nth-child(4n+2) [data-testid="stMetric"], [data-testid="stColumn"]:nth-child(4n+2) [data-testid="stMetric"] { border-left-color: #8b5cf6; }
[data-testid="column"]:nth-child(4n+3) [data-testid="stMetric"], [data-testid="stColumn"]:nth-child(4n+3) [data-testid="stMetric"] { border-left-color: #f59e0b; }
[data-testid="column"]:nth-child(4n+4) [data-testid="stMetric"], [data-testid="stColumn"]:nth-child(4n+4) [data-testid="stMetric"] { border-left-color: #ec4899; }
[data-baseweb="tab-list"] { gap: 6px; }
[data-baseweb="tab"] { background: rgba(127,127,127,0.14); border-radius: 10px 10px 0 0; padding: 6px 14px; }
[data-baseweb="tab"][aria-selected="true"] { background: linear-gradient(90deg, #6d5dfc, #0ea5e9); color: #ffffff; font-weight: 700; }
[data-baseweb="tab-highlight"] { background: #ec4899 !important; }
[data-testid="stRadio"] [role="radiogroup"] { gap: 8px; }
[data-testid="stRadio"] [role="radiogroup"] > label { background: rgba(127,127,127,0.15); border: 1px solid rgba(127,127,127,0.30);
             border-radius: 999px; padding: 6px 16px; }
[data-testid="stRadio"] [role="radiogroup"] > label:has(input:checked) { background: linear-gradient(90deg, #6d5dfc, #0ea5e9);
             color: #ffffff; font-weight: 700; border-color: transparent; }
[data-testid="stRadio"] [role="radiogroup"] > label:has(input:checked) * { color: #ffffff; }
[data-testid="stAlert"] { border-radius: 14px; border-left: 6px solid #f59e0b; }
[data-testid="stExpander"] { border: 1px solid #8b5cf666; border-radius: 12px; background: rgba(139,92,246,0.08); }
[data-testid="stDataFrame"] { border: 1px solid #0ea5e966; border-radius: 12px; overflow: hidden; }
.stButton > button { background: linear-gradient(90deg, #6d5dfc, #0ea5e9); color: white; border: 0; border-radius: 10px; font-weight: 700; }
.mdchip { display: inline-block; padding: 4px 12px; border-radius: 999px; margin: 2px 6px 2px 0; font-weight: 700; color: #fff; font-size: 0.9rem; }
.mdg { background: #16a34a; } .mdr { background: #dc2626; } .mda { background: #d97706; } .mdn { background: #64748b; }
.mdmood { padding: 14px 18px; border-radius: 16px; color: #fff; font-weight: 800; font-size: 1.15rem; margin: 6px 0 10px 0; }
.mdbar { display: flex; height: 22px; border-radius: 11px; overflow: hidden; margin: 6px 0; }
.mdbanner { padding: 10px 16px; border-radius: 14px; margin: 4px 0 10px 0; font-weight: 800; font-size: 1.15rem; color: #fff;
            background: linear-gradient(90deg, #6d5dfc 0%, #0ea5e9 45%, #10b981 75%, #f59e0b 100%); }
</style>
""", unsafe_allow_html=True)

# table colours: translucent fills keep the normal text colour, so they read well on a light AND a dark background
_GREEN = "background-color:rgba(34,197,94,0.30);font-weight:700"
_RED = "background-color:rgba(244,63,94,0.30);font-weight:700"
_AMBER = "background-color:rgba(245,158,11,0.32);font-weight:600"
_BLUE = "background-color:rgba(14,165,233,0.25)"
_POS, _NEG = "#16a34a" if not _DARK else "#4ade80", "#e11d48" if not _DARK else "#fb7185"


def _cell(v):
    s_ = str(v)
    if s_ in ("ALERT", "Bullish", "BUY CE", "T2", "Positive", "Broad strength") or s_.startswith("T1"):
        return _GREEN
    if s_ in ("SL", "Bearish", "BUY PE", "Negative", "Broad weakness") or s_.startswith("Conflict"):
        return _RED
    if s_ in ("YES", "illiquid", "Mixed", "OPEN", "WAITING"):
        return _AMBER
    if s_.startswith("Day end") or s_ == "Neutral":
        return _BLUE
    return ""


def _num(v):
    try:
        x_ = float(v)
    except Exception:
        return ""
    return f"color:{_POS};font-weight:600" if x_ > 0 else f"color:{_NEG};font-weight:600" if x_ < 0 else ""


def _num_inv(v):
    try:
        x_ = float(v)
    except Exception:
        return ""
    return f"color:{_NEG};font-weight:600" if x_ > 0 else f"color:{_POS};font-weight:600" if x_ < 0 else ""


def paint(df, num_cols=(), yes_no=False, inv_cols=(), int_cols=()):
    """Colour a table: green = bullish / profit, red = bearish / loss, amber = wait. Falls back to the plain table."""
    try:
        sty = df.style
        mp = getattr(sty, "map", None) or sty.applymap
        sty = mp(_cell) if not yes_no else mp(lambda v: _GREEN if str(v) == "YES" else _RED if str(v) == "NO" else "")
        nc = [c_ for c_ in num_cols if c_ in df.columns]
        if nc:
            sty = (getattr(sty, "map", None) or sty.applymap)(_num, subset=nc)
        ic = [c_ for c_ in inv_cols if c_ in df.columns]
        if ic:
            sty = (getattr(sty, "map", None) or sty.applymap)(_num_inv, subset=ic)
        sty = sty.format(precision=2, na_rep="-")
        ints = [c_ for c_ in int_cols if c_ in df.columns]
        if ints:
            sty = sty.format("{:,.0f}", subset=ints, na_rep="-")
        return sty
    except Exception:
        return df

UND = {
    "BANKNIFTY": dict(spot="NSE:NIFTY BANK", yf="^NSEBANK", step=100),
    "NIFTY": dict(spot="NSE:NIFTY 50", yf="^NSEI", step=50),
    "FINNIFTY": dict(spot="NSE:NIFTY FIN SERVICE", yf="NIFTY_FIN_SERVICE.NS", step=50),
    "MIDCPNIFTY": dict(spot="NSE:NIFTY MID SELECT", yf="^NSEMDCP50", step=25),
    "SENSEX": dict(spot="BSE:SENSEX", yf="^BSESN", step=100),
}
GLOBAL = {
    "S&P 500": "^GSPC", "Nasdaq": "^IXIC", "Nikkei": "^N225", "Hang Seng": "^HSI",
    "DAX": "^GDAXI", "FTSE": "^FTSE", "Crude (WTI)": "CL=F", "Brent": "BZ=F",
    "USD/INR": "INR=X", "US 10Y": "^TNX", "India VIX": "^INDIAVIX",
}


@st.cache_resource
def store():
    """Server-side memory shared by this single-user app: daily token + OI baseline."""
    return {}


S = store()


def now():
    return dt.datetime.now(IST)


# ---------------- access control ----------------
def gate():
    pw = st.secrets.get("APP_PASSWORD", "")
    if not pw:
        st.error("Set APP_PASSWORD in the app secrets.")
        st.stop()
    if st.session_state.get("ok"):
        return
    # "Remember me": a token in the page address lets a reopened tab skip the password. Bookmark the address after login.
    token = hmac.new(pw.encode(), b"market-dash-remember", "sha256").hexdigest()[:32]
    if hmac.compare_digest(str(st.query_params.get("t", "")), token):
        st.session_state.ok = True
        return
    x = st.text_input("Password", type="password")
    if x and hmac.compare_digest(x, pw):
        st.session_state.ok = True
        st.query_params["t"] = token
        st.rerun()
    st.stop()


def get_kite():
    kite = KiteConnect(api_key=st.secrets["KITE_API_KEY"])
    today = now().strftime("%Y-%m-%d")
    tok = S.get("token")
    if not (tok and tok[0] == today) and not st.query_params.get("request_token"):
        tok = SL.load_token(today)                      # the app restarted and lost its memory: reuse today's login saved in the Sheet
        if tok:
            S["token"] = tok
    if tok and tok[0] == today:
        kite.set_access_token(tok[1])
        if _time.time() - S.get("tok_checked", 0) > 600:   # every 10 min: is the token still valid? If not, ask for login (once)
            try:
                kite.profile()
                S["tok_checked"] = _time.time()
            except Exception as e_:
                if type(e_).__name__ in ("TokenException", "PermissionException"):
                    S.pop("token", None)
                    SL.clear_token()
                    tok = None
        if tok:
            return kite
    rt = st.query_params.get("request_token")
    if rt:
        try:
            data = kite.generate_session(rt, api_secret=st.secrets["KITE_API_SECRET"])
            S["token"] = (today, data["access_token"])
            S["tok_checked"] = _time.time()
            SL.save_token(today, data["access_token"])
            for _k in ('request_token', 'action', 'status', 'type'):
                st.query_params.pop(_k, None)
            st.rerun()
        except Exception as e:
            st.error(f"Kite login failed: {e}")
    st.info("Kite login is needed once per day.")
    st.link_button("Login to Kite", kite.login_url())
    st.stop()


# ---------------- data ----------------
@st.cache_data(ttl=6 * 3600)
def load_instruments(_kite, day):
    df = pd.DataFrame(_kite.instruments("NFO"))
    try:                                               # SENSEX options/futures trade on BSE (BFO)
        b = pd.DataFrame(_kite.instruments("BFO"))
        df = pd.concat([df, b[b.name.isin(["SENSEX"])]], ignore_index=True)
    except Exception:
        pass
    if "exchange" not in df.columns:
        df["exchange"] = "NFO"
    return df


@st.cache_data(ttl=120)
def global_data():
    px = yf.download(list(GLOBAL.values()), period="7d", interval="1d", progress=False, auto_adjust=True)["Close"]
    rows, ch = [], {}
    for name, sym in GLOBAL.items():
        try:
            s = px[sym].dropna()
            last, prev = float(s.iloc[-1]), float(s.iloc[-2])
            if name == "US 10Y":
                chg = (last - prev) * 100  # basis points
                unit = "bp"
            else:
                chg = (last / prev - 1) * 100
                unit = "%"
            ch[name] = chg
            rows.append(dict(Market=name, Last=round(last, 2), Change=f"{chg:+.2f}{unit}"))
        except Exception:
            rows.append(dict(Market=name, Last=np.nan, Change="n/a"))
    return pd.DataFrame(rows), ch


def get_hist(kite, token, yf_sym):
    try:
        to = now().replace(tzinfo=None)
        d = kite.historical_data(token, to - dt.timedelta(days=7), to, "5minute")
        df = pd.DataFrame(d)
        idx = pd.to_datetime(df["date"])
        if idx.dt.tz is not None:
            idx = idx.dt.tz_convert(IST).dt.tz_localize(None)
        df.index = idx
        return df[["open", "high", "low", "close"]], "Kite"
    except Exception:
        try:
            df = yf.download(yf_sym, period="5d", interval="5m", progress=False, auto_adjust=True)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df.columns = [c.lower() for c in df.columns]
            df.index = df.index.tz_convert(IST).tz_localize(None) if df.index.tz is not None else df.index
            return df[["open", "high", "low", "close"]].dropna(), "Yahoo (may be delayed)"
        except Exception:
            return None, "none"


@st.cache_data(ttl=5)
def kite_candles(_kite, token):
    """5-minute candles with volume (use the futures token: indices have no volume)."""
    to = now().replace(tzinfo=None)
    try:
        df = pd.DataFrame(_kite.historical_data(token, to - dt.timedelta(days=7), to, "5minute", oi=True))
    except Exception:
        df = pd.DataFrame(_kite.historical_data(token, to - dt.timedelta(days=7), to, "5minute"))
    idx = pd.to_datetime(df["date"])
    if idx.dt.tz is not None:
        idx = idx.dt.tz_convert(IST).dt.tz_localize(None)
    df.index = idx
    return df[[c_ for c_ in ("open", "high", "low", "close", "volume", "oi") if c_ in df.columns]]


@st.cache_data(ttl=20)
def opt_candles(_kite, token, interval):
    """Today's candles (5minute or minute) with volume for one option."""
    to = now().replace(tzinfo=None)
    frm = to.replace(hour=9, minute=0, second=0, microsecond=0)
    d = _kite.historical_data(int(token), frm, to, interval)
    if not d:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = pd.DataFrame(d)
    idx = pd.to_datetime(df["date"])
    if idx.dt.tz is not None:
        idx = idx.dt.tz_convert(IST).dt.tz_localize(None)
    df.index = idx
    return df[["open", "high", "low", "close", "volume"]]


def _r1(x):
    try:
        return round(float(x), 1) if x == x else ""
    except Exception:
        return ""


@st.cache_data(ttl=120)
def stock_candles(_kite, token):
    """5-minute futures candles with volume and open interest, last few sessions."""
    to = now().replace(tzinfo=None)
    df = pd.DataFrame(_kite.historical_data(token, to - dt.timedelta(days=5), to, "5minute", oi=True))
    ix = pd.to_datetime(df["date"])
    if ix.dt.tz is not None:
        ix = ix.dt.tz_convert(IST).dt.tz_localize(None)
    df.index = ix
    return df[[c for c in ("open", "high", "low", "close", "volume", "oi") if c in df.columns]]


@st.cache_data(ttl=300)
def mood_data():
    """Last price and daily change for global indices, commodities, currencies, bond yields and VIX (Yahoo Finance)."""
    px = yf.download([m_[2] for m_ in MV.MOOD], period="10d", interval="1d", progress=False, auto_adjust=True)["Close"]
    out = {}
    for _g, nm, sym, _w, _th, unit in MV.MOOD:
        try:
            s_ = px[sym].dropna()
            last, prev = float(s_.iloc[-1]), float(s_.iloc[-2])
            out[nm] = (last, (last - prev) * 100 if unit == "bp" else (last / prev - 1) * 100)
        except Exception:
            out[nm] = (np.nan, np.nan)
    return out


@st.cache_data(ttl=60)
def fo_breadth(_kite, syms):
    """Advance / decline across all F&O stocks (one or two Kite quote calls)."""
    q = {}
    for i_ in range(0, len(syms), 400):
        q.update(_kite.quote(list(syms[i_:i_ + 400])))
    return MV.breadth(q)


_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
       "Accept": "text/csv,application/json,*/*", "Referer": "https://www.nseindia.com/"}


@st.cache_data(ttl=1800)
def fetch_participant_oi():
    """Latest two trading days of NSE participant-wise open interest (FII / DII / Client / Pro). Returns (list, error)."""
    import requests
    got, tries, err, exc = [], 0, "", 0
    for i_ in range(0, 12):
        d_ = now().date() - dt.timedelta(days=i_)
        if d_.weekday() >= 5:
            continue
        for host in ("nsearchives.nseindia.com", "archives.nseindia.com"):
            tries += 1
            try:
                r = requests.get(f"https://{host}/content/nsccl/fao_participant_oi_{d_:%d%m%Y}.csv", headers=_UA, timeout=6)
                if r.status_code == 200:
                    pr = MV.parse_participant_oi(r.text)
                    if pr:
                        got.append((d_.strftime("%d %b %Y"), pr))
                        break
                else:
                    err = f"HTTP {r.status_code}"
            except Exception as e_:
                err = type(e_).__name__
                exc += 1
        if len(got) >= 2 or (not got and (tries >= 6 or exc >= 2)):      # stop early when NSE is not reachable
            break
    return got, ("" if got else (err or "no file found"))


@st.cache_data(ttl=900)
def fetch_cash_flows():
    import requests
    try:
        ss = requests.Session()
        ss.get("https://www.nseindia.com/", headers=_UA, timeout=8)
        r = ss.get("https://www.nseindia.com/api/fiidiiTradeReact", headers=_UA, timeout=8)
        if r.status_code == 200:
            cf = MV.cash_flows(r.json())
            return cf, ("" if cf else "empty reply")
        return {}, f"HTTP {r.status_code}"
    except Exception as e_:
        return {}, type(e_).__name__


@st.cache_data(ttl=120)
def fetch_gift():
    """GIFT Nifty from NSE's marketStatus feed (same NSE session approach as FII/DII). Returns (dict or None, error text)."""
    import requests
    try:
        ss = requests.Session()
        ss.get("https://www.nseindia.com/", headers=_UA, timeout=8)
        r = ss.get("https://www.nseindia.com/api/marketStatus", headers=_UA, timeout=8)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"
        g = MV.parse_gift(r.json())
        return g, ("" if g else "no GIFT Nifty block in reply")
    except Exception as e_:
        return None, type(e_).__name__


@st.cache_data(ttl=15)
def fetch_nse_preopen(key):
    """NSE pre-open market for one index's stocks (indicative equilibrium price, matched quantity). Returns
    dict(rows=[(symbol, % change vs prev close, matched qty)], adv, dec) or None. Fields are read defensively."""
    import requests
    try:
        ss = requests.Session()
        ss.get("https://www.nseindia.com/", headers=_UA, timeout=8)
        r = ss.get(f"https://www.nseindia.com/api/market-data-pre-open?key={key}", headers=_UA, timeout=8)
        if r.status_code != 200:
            S["nse_pre_err"] = f"HTTP {r.status_code}"
            return None
        j = r.json()
        rows, stocks = [], {}
        for it in j.get("data", []):
            m = it.get("metadata", {})
            pm = (it.get("detail") or {}).get("preOpenMarket") or {}
            sym = m.get("symbol")
            last, prev = m.get("lastPrice"), m.get("previousClose")
            pc = m.get("pChange")
            if pc is None and last and prev:
                pc = (float(last) / float(prev) - 1) * 100
            if sym and pc is not None:
                qty = float(m.get("finalQuantity") or pm.get("finalQuantity") or 0)
                rows.append((sym, float(pc), qty))
                stocks[sym] = dict(price=float(last) if last is not None else float("nan"),
                                   prev=float(prev) if prev is not None else float("nan"), pct=float(pc), qty=qty,
                                   buy=float(pm.get("totalBuyQuantity") or 0), sell=float(pm.get("totalSellQuantity") or 0))
        if not rows:
            S["nse_pre_err"] = f"no rows (keys: {list(j.keys())[:6]}, items: {len(j.get('data', []))})"
            return None
        S["nse_pre_err"] = ""
        return dict(rows=rows, stocks=stocks, adv=j.get("advances"), dec=j.get("declines"))
    except Exception as e_:
        S["nse_pre_err"] = f"{type(e_).__name__}: {str(e_)[:60]}"
        return None


BANKNIFTY_ALL = ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK", "INDUSINDBK", "BANKBARODA", "PNB", "FEDERALBNK",
                 "IDFCFIRSTB", "AUBANK", "CANBK"]
NIFTY_ALL = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "ITC", "LT", "BHARTIARTL", "SBIN", "KOTAKBANK", "AXISBANK",
             "HINDUNILVR", "BAJFINANCE", "MARUTI", "M&M", "SUNPHARMA", "TATASTEEL", "WIPRO", "HCLTECH", "NTPC", "POWERGRID", "ONGC",
             "COALINDIA", "JSWSTEEL", "HINDALCO", "TITAN", "ASIANPAINT", "BAJAJFINSV", "ULTRACEMCO", "NESTLEIND", "DRREDDY", "CIPLA",
             "BAJAJ-AUTO", "EICHERMOT", "TECHM", "INDUSINDBK", "TRENT", "ADANIENT", "ADANIPORTS", "SBILIFE", "HDFCLIFE", "GRASIM",
             "BEL", "JIOFIN", "SHRIRAMFIN", "ETERNAL", "APOLLOHOSP", "TATACONSUM"]
@st.cache_data(ttl=86400)
def index_members(kind):
    """Current constituents from NSE's index CSV (kind 'nifty50' or 'banknifty'); falls back to the built-in lists."""
    import requests
    url = {"nifty50": "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
           "banknifty": "https://archives.nseindia.com/content/indices/ind_niftybanklist.csv"}[kind]
    try:
        r = requests.get(url, headers=_UA, timeout=10)
        got = TR.parse_index_csv(r.text) if r.status_code == 200 else []
        if len(got) >= 10:
            return got, "NSE index list"
    except Exception:
        pass
    return list(NIFTY_ALL if kind == "nifty50" else BANKNIFTY_ALL), "built-in list (NSE list not reachable)"


def run_trackers():
    """Refresh both tracker Sheets. Returns a one-line status. Never raises."""
    msgs = []
    for kind, secret, title, prefix in (("nifty50", "NIFTY_SHEET_ID", "NIFTY 50 stock tracker", "Nifty50 "),
                                        ("banknifty", "BANK_SHEET_ID", "BANK NIFTY stock tracker", "BankNifty ")):
        try:
            syms, src = index_members(kind)
            hist = TR.fetch_history(syms)
            rows, missing = TR.build_rows(syms, hist)
            if not rows:
                msgs.append(f"{title}: no price data")
                continue
            book, own = SL.tracker_book(secret)
            summ, stv = TR.to_values(rows, title, now().strftime("%d %b %Y %H:%M IST"),
                                     f"daily data from Yahoo Finance (can be ~15 min delayed); members: {src}")
            TR.write_book(book, "" if own else prefix, summ, stv)
            msgs.append(f"{title}: {len(rows)} stocks written" + (f", no data for {', '.join(missing)}" if missing else "")
                        + ("" if own else " (tabs in the main Sheet)"))
        except Exception as e_:
            msgs.append(f"{title}: failed ({type(e_).__name__}: {str(e_)[:80]})")
    return " | ".join(msgs)


RBI_MPC = [(dt.date(2026, 12, 4), "RBI MPC policy decision (meeting 2-4 Dec; decision usually about 10:00 IST on the last day)"),
           (dt.date(2027, 2, 5), "RBI MPC policy decision (meeting 3-5 Feb; decision usually about 10:00 IST on the last day)")]
HEAVY = {
    "BANKNIFTY": ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK"],
    "NIFTY": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "ITC", "LT", "BHARTIARTL"],
    "FINNIFTY": ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK", "BAJFINANCE"],
    "SENSEX": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "ITC", "LT", "BHARTIARTL"],
}


@st.cache_data(ttl=30)
def heavy_confirm(_kite, idx_name):
    """Day change of the index heavyweights: (up, down, flat, [(name, %)]) - do the big stocks agree with the index?"""
    syms = HEAVY.get(idx_name)
    if not syms:
        return None
    try:
        q = _kite.quote([f"NSE:{s_}" for s_ in syms])
        rows = []
        for s_ in syms:
            d_ = q.get(f"NSE:{s_}")
            if d_ and d_.get("ohlc", {}).get("close"):
                rows.append((s_, (d_["last_price"] / d_["ohlc"]["close"] - 1) * 100))
        if not rows:
            return None
        return (sum(1 for _, p_ in rows if p_ > 0.05), sum(1 for _, p_ in rows if p_ < -0.05),
                sum(1 for _, p_ in rows if abs(p_) <= 0.05), rows)
    except Exception:
        return None


@st.cache_data(ttl=1800)
def fetch_global_calendar():
    """Worldwide economic calendar (this week + next week: US CPI, Fed, jobs data, ECB, GDP ...).
    Returns (rows, notes) - notes says how many events each feed gave and any feed that failed."""
    import requests
    rows, notes = [], []
    for label, u in (("this week", "https://nfs.faireconomy.media/ff_calendar_thisweek.json"),
                     ("next week", "https://nfs.faireconomy.media/ff_calendar_nextweek.json")):
        try:
            r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
            if r.status_code == 200:
                got = MV.parse_global_calendar(r.json(), IST)
                rows += got
                notes.append(f"{label}: {len(got)} events")
            else:
                notes.append(f"{label}: HTTP {r.status_code}")
        except Exception as e_:
            notes.append(f"{label}: {type(e_).__name__}")
    rows.sort(key=lambda x: x["when"])
    return rows, "; ".join(notes)


@st.cache_data(ttl=3600)
def fetch_events(watch=()):
    """Upcoming results / board meetings from NSE (same NSE session approach). Returns (rows, error text)."""
    import requests
    errs = []
    for url in ("https://www.nseindia.com/api/event-calendar",
                "https://www.nseindia.com/api/corporate-board-meetings?index=equities"):
        try:
            ss = requests.Session()
            ss.get("https://www.nseindia.com/", headers=_UA, timeout=8)
            r = ss.get(url, headers=_UA, timeout=10)
            if r.status_code != 200:
                errs.append(f"HTTP {r.status_code}")
                continue
            rows = MV.parse_events(r.json(), now().date(), 10, set(watch) | set(K.STOCKS.values()))   # every event type; filtered in the tab
            if rows:
                return rows, ""
            errs.append("no results events in reply")
        except Exception as e_:
            errs.append(type(e_).__name__)
    return [], "; ".join(errs)


def get_fut_hist(kite, token):
    try:
        return kite_candles(kite, token)
    except Exception:
        return None


def build_chain(kite, inst, name, expiry, spot, step, width):
    df = inst[(inst.name == name) & (inst.expiry == expiry) & (inst.instrument_type.isin(["CE", "PE"]))]
    atm = round(spot / step) * step
    df = df[(df.strike >= atm - width * step) & (df.strike <= atm + width * step)]
    q = kite.quote([f"{r.exchange}:{r.tradingsymbol}" for r in df.itertuples()])
    rows = []
    for _, r in df.iterrows():
        d = q.get(f"{r.exchange}:{r.tradingsymbol}")
        if d:
            rows.append(dict(strike=float(r.strike), type=r.instrument_type, ltp=d["last_price"],
                             oi=d.get("oi", 0), vol=d.get("volume", 0), sym=r.tradingsymbol,
                             bid=((d.get("depth") or {}).get("buy") or [{}])[0].get("price", 0),
                             ask=((d.get("depth") or {}).get("sell") or [{}])[0].get("price", 0)))
    c = pd.DataFrame(rows)
    ce = c[c.type == "CE"].set_index("strike").drop(columns="type").add_prefix("ce_")
    pe = c[c.type == "PE"].set_index("strike").drop(columns="type").add_prefix("pe_")
    return ce.join(pe, how="outer").sort_index(), atm


LEGACY_ALERTS = False   # old strategies (Greeks / ORB / Build-up / Stock alerts and the Plan A/B tracker) are switched OFF: the AI Hub replaces them
ONLY_GREEKS = True      # one strategy only: the 10-point Greeks scanner (Build-up, ORB, VEC, FIB, Stock alerts and the main signal card are switched off)


def SCORE_NEED(mode):
    return E.SCORE_MODES[mode]["aplus"]


# ---------------- app ----------------
gate()
kite = get_kite()

with st.sidebar:
    strike_pref = st.radio("Option to suggest", ["ATM", "1 strike OTM"])
    width = st.slider("Strikes each side of ATM", 6, 20, 12)
    gift_auto = st.checkbox("Gift Nifty: fetch automatically", value=True)
    gift_manual = st.number_input("Gift Nifty change % (manual, used if auto is off or fails; 0 = ignore)", value=0.0, step=0.1)
    gift, gift_info = gift_manual, "manual entry"
    if gift_auto:
        _gd, _ge = fetch_gift()
        if _gd:
            gift = round(_gd["pct"], 2)
            gift_info = f"auto {gift:+.2f}%" + (f" at {_gd['last']:,.0f}" if _gd["last"] == _gd["last"] else "") + (f" ({_gd['time']})" if _gd["time"] else "")
        else:
            gift_info = f"auto failed ({_ge}), using manual"
    st.caption(f"Gift Nifty: {gift_info}")
    refresh = st.selectbox("Auto refresh (sec)", [5, 10, 15, 30, 60, 120, 0], index=4)
    block_expiry = st.checkbox("No signals on expiry day", value=False)
    rule = st.radio("Build-up rule", ["My rule", "Standard"],
                    help="My rule: CE long buildup + PE short covering = BUY CE; PE short buildup + CE long unwinding = BUY PE. "
                         "Standard: bullish = CE (long buildup/short covering) with PE (short buildup/long unwinding); bearish is the mirror.")
    lookback = st.selectbox("Build-up lookback (min)", [5, 15, 30, 60], index=1)
    confirm_n = st.number_input("Confirm after N refreshes", 1, 5, 2)
    stock_scan = st.checkbox("Stock scanner (alerts only on clear momentum + direction)", value=True)
    keep_awake = st.checkbox("Keep screen on (while this page is open)", value=True)
    sound_on = st.checkbox("Sound + vibration when an alert fires", value=True,
                           help="Needs this page open and you must have tapped something on it once (phone browser rule). Turn the phone volume up.")
    if sound_on and st.button("Test alert sound"):
        S["test_sound"] = True
    g_mode = "10-point (final scanner)"            # only mode in use: alerts at 10/10, 9/10, 8/10
    st.caption("Greeks scoring: 10-point. Entry only at 10/10, 9/10 or 8/10 (7 and below = no alert).")
    g_strike = st.radio("Greeks scanner strike", ["ATM", "1 strike ITM (safer)"])
    st.markdown("**Paper trade size**")
    cap_amt = st.number_input("Paper capital (Rs)", min_value=10000, value=500000, step=50000,
                              help="With 0.5% risk per trade, a 1-lot Nifty option needs roughly Rs 5 lakh of paper capital, otherwise the Risk Engine says no.")
    risk_pct = st.number_input("Risk per CONFIRMED trade (% of capital)", min_value=0.1, max_value=5.0, value=0.5, step=0.05)
    daily_loss_pct = st.number_input("Daily loss limit (% of capital)", min_value=0.25, max_value=5.0, value=1.0, step=0.25)
    allow_early = st.checkbox("Also paper-trade EARLY signals (half risk)", value=False,
                              help="Off: an EARLY signal (candle not confirmed yet) is only shown, never traded.")
    hub_stock_scan = st.checkbox("AI Hub: scan F&O stocks (Strategy A)", value=False,
                                 help="Slow: about 1 minute per scan, every 10 minutes. Needs the NSE delivery files to load.")
    fixed_lots = st.number_input("Lots (0 = auto from risk)", min_value=0, max_value=100, value=0, step=1)
    slip_pct = st.number_input("Slippage per side (% of premium)", min_value=0.0, max_value=5.0, value=1.0, step=0.25,
                               help="Real fills are usually a little worse than the signal price. 1% is a fair guess for liquid index options.")

st.markdown('<div class="mdbanner">Market Dashboard &nbsp;|&nbsp; read-only signals, paper-trade tracker</div>', unsafe_allow_html=True)

# ---------- page switch: the other pages run INSTEAD of the Greeks page (so they are light and cannot break it) ----------
_VIEWS = ["Signals (Greeks)", "Heatmap", "Futures", "Scanners", "Rotation", "Watchlist"]
_view = st.radio("Page", _VIEWS, horizontal=True, key="view_pick", label_visibility="collapsed")
if _view != _VIEWS[0]:
    st.caption("Greeks alerts and Sheet logging are paused while another page is open. Come back to 'Signals (Greeks)' during market hours.")
    try:
        import newpages
        newpages.render(_view, kite, dict(members=index_members, SL=SL))
    except Exception as _ne:
        st.error(f"This page could not start: {type(_ne).__name__}: {str(_ne)[:300]}")
    st.stop()
name = st.radio("Index", list(UND), horizontal=True, key="idx", label_visibility="collapsed")

cfg = UND[name]
t = now()
market_open = t.weekday() < 5 and dt.time(9, 15) <= t.time() <= dt.time(15, 30)
in_window = t.weekday() < 5 and dt.time(9, 20) <= t.time() <= dt.time(15, 15)
if refresh and market_open:
    pass                                         # refresh now happens at the end of the script (no extra component)

inst = load_instruments(kite, t.strftime("%Y-%m-%d"))


FNO_NAMES = tuple(sorted(set(inst[(inst.instrument_type == "FUT") & (inst.exchange == "NFO")].name)))


def size_cols(sym, expiry_, entry_, sl_):
    """Lots / quantity / amounts for one alert, as Sheet columns (lot size comes from the Kite instrument list)."""
    try:
        ls = inst[(inst.name == sym) & (inst.expiry.astype(str) == str(expiry_)) & inst.instrument_type.isin(["CE", "PE"])]
        lot = int(ls.iloc[0].lot_size) if not ls.empty else 0
    except Exception:
        lot = 0
    return E.position_size(entry_, sl_, lot, cap_amt, risk_pct, fixed_lots)
expiries = sorted(e for e in inst[inst.name == name].expiry.unique() if e >= t.date())
with st.sidebar:
    expiry = st.selectbox("Expiry", expiries[:6], index=0)

try:
    ltp = kite.ltp([cfg["spot"]])[cfg["spot"]]
    spot, token = float(ltp["last_price"]), ltp["instrument_token"]
    fut_row = inst[(inst.name == name) & (inst.instrument_type == "FUT") & (inst.expiry >= t.date())].sort_values("expiry").iloc[0]
    _fk = f"{fut_row.exchange}:{fut_row.tradingsymbol}"
    fq = kite.quote([_fk])[_fk]
    try:                                               # strike gap straight from the instrument list
        _ks = inst[(inst.name == name) & (inst.expiry == expiry) & (inst.instrument_type == "CE")].strike
        _st = K.pick_step(_ks, spot)
        if _st:
            cfg = dict(cfg, step=float(_st))
    except Exception:
        pass
    F = float(fq["last_price"])
    chain, atm = build_chain(kite, inst, name, expiry, spot, cfg["step"], width)
except Exception as e:
    st.error(f"Kite data error: {e}")
    st.stop()

exp_dt = dt.datetime.combine(expiry, dt.time(15, 30), tzinfo=IST)
T = max((exp_dt - t).total_seconds() / (365 * 86400), 1e-6)
chain = E.add_greeks(chain, F, T)

# OI baseline = first snapshot of the day (OI change is measured from here)
bkey = (name, expiry, t.strftime("%Y-%m-%d"))
base = S.setdefault("base", {})
if bkey not in base:
    base[bkey] = dict(chain=chain[["ce_oi", "pe_oi"]].copy(), fut_px=F, fut_oi=fq.get("oi", 0), at=t.strftime("%H:%M"))
b = base[bkey]
chain["ce_chg"] = chain["ce_oi"] - b["chain"]["ce_oi"].reindex(chain.index).fillna(chain["ce_oi"])
chain["pe_chg"] = chain["pe_oi"] - b["chain"]["pe_oi"].reindex(chain.index).fillna(chain["pe_oi"])

summ = E.oi_summary(chain, spot)
hist, hsrc = get_hist(kite, token, cfg["yf"])
tr = E.trend_state(hist)

# ---------- volume, VWAP, buyer / seller zones (futures data, shifted to index scale) ----------
fut_hist = get_fut_hist(kite, int(fut_row.instrument_token))
# Exchange holiday / no live feed: after 9:25 on a weekday the latest futures candle must be from TODAY. If it is older, Kite is
# handing back the last trading day, so pause signals, alerts and logging instead of treating old data as live.
holiday_stop = False
if t.weekday() < 5 and t.time() >= dt.time(9, 25) and fut_hist is not None and len(fut_hist) and fut_hist.index[-1].date() < t.date():
    holiday_stop = True
    market_open = False
    in_window = False
    S["holiday_day"] = t.strftime("%Y-%m-%d")

# ---------- pre-open tracker (9:00-9:15): minute by minute futures volume / order imbalance + heavyweights, Nifty and Bank Nifty ----------
preopen_now = t.weekday() < 5 and dt.time(9, 0) <= t.time() < dt.time(9, 15)
_po = S.setdefault("preopen", {})
_pday = t.strftime("%Y-%m-%d")
if _po.get("day") != _pday:
    _po.clear(); _po.update(day=_pday, rows={"NIFTY": [], "BANKNIFTY": []}, seen=set(), err="")
if preopen_now:
    try:
        _fk2 = {}
        for _nm in ("NIFTY", "BANKNIFTY"):
            _fr = inst[(inst.name == _nm) & (inst.instrument_type == "FUT") & (inst.expiry >= t.date())].sort_values("expiry").iloc[0]
            _fk2[_nm] = f"{_fr.exchange}:{_fr.tradingsymbol}"
        _syms = sorted({s_ for _nm in _fk2 for s_ in HEAVY[_nm]})
        _q = kite.quote(list(_fk2.values()) + [f"NSE:{s_}" for s_ in _syms])
        _ns = {_nm: fetch_nse_preopen(_nm) for _nm in _fk2}
        _new_rows = []
        for _nm, _k in _fk2.items():
            _mk = (_nm, t.strftime("%H:%M"))
            if _mk in _po["seen"] or _k not in _q:
                continue
            _hr = []
            for s_ in HEAVY[_nm]:
                d_ = _q.get(f"NSE:{s_}")
                if d_ and (d_.get("ohlc") or {}).get("close"):
                    _hr.append((s_, (d_["last_price"] / d_["ohlc"]["close"] - 1) * 100))
            _prev_vol = _po["rows"][_nm][-1]["volume"] if _po["rows"][_nm] else None
            _r = E.preopen_row(_q[_k], _hr, E.HEAVY_W.get(_nm), _prev_vol)
            _r.update(time=t.strftime("%H:%M:%S"), index=_nm, iep_pct=float("nan"), iep_label="", st_vol=float("nan"), adv="", dec="")
            _nr = _ns.get(_nm)
            if _nr:                                              # NSE pre-open feed: indicative price of each stock, changes minute by minute
                _hrn = [(s_, p_) for s_, p_, q_ in _nr["rows"] if s_ in HEAVY[_nm]]
                _hb = E.heavy_bias(_hrn, E.HEAVY_W.get(_nm)) if _hrn else None
                if _hb:
                    _r.update(iep_pct=_hb["w_pct"], iep_label=_hb["label"])
                _r.update(st_vol=sum(q_ for _, _, q_ in _nr["rows"]), adv=_nr.get("adv") or "", dec=_nr.get("dec") or "")
            _po["rows"][_nm].append(_r)
            _po["seen"].add(_mk)
            _new_rows.append(dict(date=_pday, time=_r["time"], index=_nm, fut_price=_r["last"], prev_close=_r["prev_close"],
                                  gap_pct=_r["gap_pct"], volume=_r["volume"], vol_added=_r["added"], buy_qty=_r["buy_qty"],
                                  sell_qty=_r["sell_qty"], imbalance_pct=_r["imbalance_pct"], oi=_r["oi"],
                                  heavy_wtd_pct=_r["heavy_pct"], heavy_view=_r["heavy_label"],
                                  nse_est_pct=_r["iep_pct"], nse_est_view=_r["iep_label"], stocks_pre_vol=_r["st_vol"],
                                  advances=_r["adv"], declines=_r["dec"]))
        # heavyweight stocks of both indices, one row per stock per minute: indicative price, change, matched qty, pending buy / sell
        _smk = ("STOCKS", t.strftime("%H:%M"))
        _stk_rows = []
        if _smk not in _po["seen"]:
            _grp = {}
            for _nm in ("NIFTY", "BANKNIFTY"):
                for s_ in HEAVY[_nm]:
                    _grp.setdefault(s_, []).append("Nifty" if _nm == "NIFTY" else "BankNifty")
            _nse_all = {}
            for _nm in ("NIFTY", "BANKNIFTY"):
                if _ns.get(_nm):
                    _nse_all.update(_ns[_nm].get("stocks", {}))
            for s_, g_ in _grp.items():
                d_ = _q.get(f"NSE:{s_}") or {}
                n_ = _nse_all.get(s_)
                prev_ = (n_["prev"] if n_ else None) or (d_.get("ohlc") or {}).get("close") or float("nan")
                price_ = n_["price"] if n_ else d_.get("last_price", float("nan"))
                buy_ = (n_["buy"] if n_ and n_["buy"] else d_.get("buy_quantity", float("nan")))
                sell_ = (n_["sell"] if n_ and n_["sell"] else d_.get("sell_quantity", float("nan")))
                tot_ = (buy_ + sell_) if buy_ == buy_ and sell_ == sell_ else 0
                _stk_rows.append(dict(date=_pday, time=t.strftime("%H:%M:%S"), group="+".join(g_), symbol=s_, price=price_, prev_close=prev_,
                                      change_pct=(n_["pct"] if n_ else ((price_ / prev_ - 1) * 100 if prev_ == prev_ and prev_ else float("nan"))),
                                      matched_qty=(n_["qty"] if n_ else d_.get("volume", float("nan"))), buy_qty=buy_, sell_qty=sell_,
                                      imbalance_pct=((buy_ - sell_) / tot_ * 100) if tot_ else float("nan"),
                                      kite_volume=d_.get("volume", float("nan")), source="NSE" if n_ else "Kite"))
            _po.setdefault("stocks", []).extend(_stk_rows)
            _po["seen"].add(_smk)
        if SL.enabled() and _stk_rows:
            SL.log_preopen_stocks([{k_: ("" if isinstance(v_, float) and v_ != v_ else (round(v_, 2) if isinstance(v_, float) else v_))
                                    for k_, v_ in r_.items()} for r_ in _stk_rows])
        if _new_rows and SL.enabled():
            SL.log_preopen([{k_: ("" if isinstance(v_, float) and v_ != v_ else (round(v_, 2) if isinstance(v_, float) else v_))
                             for k_, v_ in r_.items()} for r_ in _new_rows])
    except Exception as e_:
        _po["err"] = f"{type(e_).__name__}: {str(e_)[:80]}"
basis = F - spot
zones, vp = [], None
if fut_hist is not None and len(fut_hist) > 30:
    recent = fut_hist.iloc[-300:]
    vp = E.volume_profile(recent)
    for z in E.volume_spike_zones(recent):
        z["low"] -= basis
        z["high"] -= basis
        zones.append(z)
zones += E.oi_wall_zones(chain, spot, cfg["step"])
gdf, gch = global_data()
gscore = E.global_score(gch, gift)
gdir = E.sign_dir(gscore, 0.3)
fut_px_chg = F - b["fut_px"]
fut_oi_chg = fq.get("oi", 0) - b["fut_oi"]
odir, oscore, onotes = E.oi_direction(summ["pcr"], fut_px_chg, fut_oi_chg, spot, summ["support"], summ["resistance"])

is_expiry_day = expiry == t.date()
sig = E.make_signal(spot, tr, odir, gdir, summ["support"], summ["resistance"],
                    in_window and not (block_expiry and is_expiry_day), market_open)

# ---------- per-strike build-up signal ----------
snaps = S.setdefault("snaps", {}).setdefault(bkey, [])
if not snaps or (t - snaps[-1]["t"]).total_seconds() >= 20:
    snaps.append(dict(t=t, chain=chain[["ce_ltp", "pe_ltp", "ce_oi", "pe_oi"]].copy()))
    del snaps[:-500]
ref, ref_full = E.pick_reference(snaps, t, lookback)
bu_df = E.buildup_analysis(chain, ref, atm, cfg["step"], 3)
bu_sides = E.side_states(bu_df)
bsig = E.buildup_signal(bu_sides, rule, spot, atm, cfg["step"], tr, summ,
                        in_window and not (block_expiry and is_expiry_day), chain)
c_side, c_n = S.get("bu_conf", (None, 0))
if bsig["side"]:
    c_n = c_n + 1 if c_side == bsig["side"] else 1
    c_side = bsig["side"]
else:
    c_side, c_n = None, 0
S["bu_conf"] = (c_side, c_n)
bu_confirmed = bool(bsig["side"]) and c_n >= confirm_n
fired = S.setdefault("fired", [])
new_alert = False
_n_fired0 = None            # set after the Sheet reload below; anything added after this is a NEW alert this run
today = t.strftime("%Y-%m-%d")
if SL.enabled() and S.get("sheet_day") != today:  # after a restart, reload today's alerts so they are not repeated
    S["sheet_day"] = today
    for r in SL.read_alerts():
        if str(r.get("date")) == today:
            try:
                fk0 = (today, r.get("index"), str(r.get("action", "")).replace("BUY ", ""), float(r.get("strike")))
                if str(r.get("source")) in ("Greeks", "Stock", "ORB", "VEC", "FIB"):
                    fk0 = fk0 + (str(r.get("source")),)
            except Exception:
                continue
            if not any(f["key"] == fk0 for f in fired):
                fired.append(dict(key=fk0, time=r.get("time"), index=r.get("index"), action=r.get("action"),
                                  strike=r.get("strike"), entry=r.get("entry"), sl=r.get("sl"),
                                  t1=r.get("t1"), t2=r.get("t2")))
_n_fired0 = len(fired)
if bu_confirmed and not ONLY_GREEKS:
    fk = (t.strftime("%Y-%m-%d"), name, bsig["side"], bsig["strike"])
    if not any(f["key"] == fk for f in fired):
        fired.append(dict(key=fk, time=t.strftime("%H:%M:%S"), index=name, action=bsig["action"],
                          strike=bsig["strike"], entry=bsig["opt"]["entry"], sl=bsig["opt"]["sl"],
                          t1=bsig["opt"]["t1"], t2=bsig["opt"]["t2"]))
        new_alert = True
        if SL.enabled():
            ok, err = SL.append_alert(dict(date=today, time=t.strftime("%H:%M:%S"), index=name, expiry=str(expiry),
                                           action=bsig["action"], strike=bsig["strike"], source="Build-up",
                                           entry=round(bsig["opt"]["entry"], 1), sl=round(bsig["opt"]["sl"], 1),
                                           t1=round(bsig["opt"]["t1"], 1), t2=round(bsig["opt"]["t2"], 1),
                                           **{k_: v_ for k_, v_ in size_cols(name, expiry, bsig["opt"]["entry"], bsig["opt"]["sl"]).items()
                                              if k_ != "note"}))
            if not ok:
                st.warning(f"Could not write to Google Sheet: {err}")
            else:
                SL.read_alerts.clear()

# ---------- Greeks scanner (price action = trigger, OI = confirmation, Greeks = strike selection) ----------
try:
    _a = chain.loc[atm]
    atm_iv = float(np.nanmean([_a["ce_iv"], _a["pe_iv"]]))
except Exception:
    atm_iv = float("nan")
ivh = S.setdefault("ivh", {}).setdefault(bkey, [])
if atm_iv == atm_iv and (not ivh or (t - ivh[-1][0]).total_seconds() >= 20):
    ivh.append((t, atm_iv))
    del ivh[:-500]
iv_ref = next((v for (tt, v) in reversed(ivh) if (t - tt).total_seconds() >= lookback * 60), None)
vwap_idx, vol_ratio = float("nan"), None
if fut_hist is not None and len(fut_hist) > 25:
    try:
        vwap_idx = float((E.vwap_daily(fut_hist) - basis).iloc[-1])
        vv = fut_hist["volume"]
        j = -2 if market_open else -1          # skip the candle still forming
        base_v = vv.iloc[:j].tail(20).mean()
        vol_ratio = float(vv.iloc[j] / base_v) if base_v and base_v > 0 else None
    except Exception:
        pass
ind_idx = E.indicators(fut_hist) if fut_hist is not None else {}
vix_v, vix_c = float("nan"), float("nan")
try:                                                   # India VIX from Kite (live), used for a premium-cost warning
    _vq = kite.quote(["NSE:INDIA VIX"])["NSE:INDIA VIX"]
    vix_v = float(_vq["last_price"])
    _vp = float(_vq.get("ohlc", {}).get("close") or 0)
    vix_c = (vix_v / _vp - 1) * 100 if _vp > 0 else float("nan")
except Exception:
    pass
vix_w = E.vix_warning(vix_v, vix_c)
# ---------- market regime scorecard (display and log only: never blocks an alert) ----------
reg = None
try:
    _hcr = heavy_confirm(kite, name)
    _hbr = E.heavy_bias(_hcr[3], E.HEAVY_W.get(name)) if _hcr else None
    _ev_soon = False
    try:
        _gcr0, _ = fetch_global_calendar()
        _ev_soon = any(r_["impact"] == "High" and r_["country"] in ("USD", "INR") and 0 <= (r_["when"] - t).total_seconds() <= 4 * 3600 for r_ in _gcr0)
    except Exception:
        pass
    # today's candles only: ADX / DI built on older days made a gap-up morning look like a trend (1 Dec)
    _tdf = fut_hist[fut_hist.index.date == t.date()] if fut_hist is not None and len(fut_hist) else None
    _tb = 0 if _tdf is None else len(_tdf)
    _er = float("nan")
    if _tb >= RG.MIN_TODAY_BARS:
        _cw = _tdf["close"].tail(30).astype(float).values            # today only, last 2.5 hours at most
        _path = float(np.abs(np.diff(_cw)).sum())
        _er = float((_cw[-1] - _cw[0]) / _path) if _path > 0 else 0.0
    _gap = None
    try:
        _prev = fut_hist[fut_hist.index.date < t.date()]
        if _tb and len(_prev):
            _gap = (float(_tdf["open"].iloc[0]) / float(_prev["close"].iloc[-1]) - 1) * 100
    except Exception:
        _gap = None
    _hb_ok = bool(_hbr) and (_hbr["up"] + _hbr["down"]) > 0
    reg = RG.score(dict(trend=tr["label"], er=_er,
                        spot=spot, vwap=vwap_idx, atr=ind_idx.get("atr"), global_score=gscore, gift_pct=gift,
                        heavy_pct=_hbr["w_pct"] if _hb_ok else None, heavy_up=_hbr["up"] if _hb_ok else 0,
                        heavy_down=_hbr["down"] if _hb_ok else 0, breadth_pct=S.get("breadth_pct"),
                        vix=vix_v, vix_chg=vix_c, pcr=summ["pcr"], expiry_day=bool(is_expiry_day), event_soon=_ev_soon,
                        today_bars=_tb, gap_pct=_gap))
    S.setdefault("regime", {})[name] = reg
    # one snapshot row every 30 minutes into the 'Regime_log' tab (so regime can be compared with results later)
    _rl = S.setdefault("regime_logged", {})
    if market_open and in_window and SL._can_sheet() and not reg["early"] and (
            _rl.get((today, name)) is None or (t - _rl[(today, name)]).total_seconds() >= 1800):
        _rl[(today, name)] = t
        SL.log_regime([dict(date=today, time=t.strftime("%H:%M"), index=name, spot=round(spot, 1), regime=reg["regime"],
                            overlays="/".join(reg["overlays"]), direction=reg["direction"], efficiency="" if _er != _er else round(_er, 2),
                            vix=_r1(vix_v), global_score=round(gscore, 2), gift_pct=gift,
                            gap_pct="" if _gap is None else round(_gap, 2), stretched="YES" if reg["stretch_side"] else "",
                            heavy_pct="" if not _hb_ok else round(_hbr["w_pct"], 2),
                            breadth_pct="" if S.get("breadth_pct") is None else round(S["breadth_pct"]),
                            vs_vwap_atr="" if not (vwap_idx == vwap_idx and ind_idx.get("atr")) else round((spot - vwap_idx) / ind_idx["atr"], 2),
                            expiry_day="YES" if is_expiry_day else "")])
except Exception as _re:
    reg = None
oi_ok = {sd: E.oi_confirmation(sd, chain, ref, summ) for sd in ("CE", "PE")}
try:
    gres, gbest = E.greeks_scan(chain, atm, cfg["step"], spot, tr, vwap_idx, atm_iv, iv_ref, vol_ratio, oi_ok,
                                is_expiry_day, itm=g_strike.startswith("1"),
                                live=in_window and not (block_expiry and is_expiry_day),
                                closed=market_open, mode=g_mode)
except Exception as e:
    gres, gbest = None, None
    st.warning(f"Greeks scanner could not run: {e}")
rsi_stop = ""

# ---------- near-miss tracker: why no alert today? (kept in server memory, resets daily / on reboot) ----------
NM = S.setdefault("near", {})
if NM.get("day") != today:
    NM.clear(); NM["day"] = today
if gres and market_open:
    _rec = NM.setdefault(name, dict(scans=0, ce_max=0, pe_max=0, ce_t="", pe_t="", ge8=0, why={}))
    _rec["scans"] += 1
    for _sd in ("CE", "PE"):
        _r = gres[_sd]
        if _r["score"] > _rec[_sd.lower() + "_max"]:
            _rec[_sd.lower() + "_max"], _rec[_sd.lower() + "_t"] = _r["score"], t.strftime("%H:%M")
        if _r["score"] >= 8 and not _r["entry_ok"]:
            _rec["ge8"] += 1
            _why = ("outside entry window" if not in_window else _r.get("conflict") and "opposite side too high" or
                    "trend/VWAP/EMA/breakout not all agreeing" if not _r.get("direction_ok") else
                    "option spread above 3%" if not _r.get("spread_ok") else "other")
            _rec["why"][_why] = _rec["why"].get(_why, 0) + 1

# ---------- entry context: how stretched is the move, and do the heavyweights agree (shown and logged only) ----------
ctx_g, hb_g, hv_txt = {}, None, ""
if gbest:
    ctx_g = E.entry_context(fut_hist, gbest["side"], ind_idx.get("atr", float("nan")))
    _hc0 = heavy_confirm(kite, name)
    if _hc0:
        hb_g = E.heavy_bias(_hc0[3], E.HEAVY_W.get(name))
    if hb_g:
        _ag = E.heavy_agrees(gbest["side"], hb_g)
        hv_txt = (f"{hb_g['label']} {hb_g['w_pct']:+.2f}% ({hb_g['up']} up/{hb_g['down']} down)"
                  + (" - confirms" if _ag else " - AGAINST" if _ag is False else " - mixed"))

# ---------- log Greeks entries to the Sheet (so the outcome tracker can follow them) ----------
dup_blocked = False
if gbest and LEGACY_ALERTS:
    gk = (today, name, gbest["side"], float(gbest["strike"]), "Greeks")
    if not any(f["key"] == gk for f in fired) and False:
        dup_blocked = True                              # same side already alerted within 60 min: same move, not logged again
    if not dup_blocked and not any(f["key"] == gk for f in fired):
        GL = gbest["levels"]
        SZ_G = size_cols(name, expiry, GL["entry"], GL["sl_premium"])
        prem_ru = None
        try:                                           # option premium run-up over the last 3 five-minute candles
            _m = inst[(inst.name == name) & (inst.expiry.astype(str) == str(expiry)) & (inst.strike == float(gbest["strike"]))
                      & (inst.instrument_type == gbest["side"])]
            if not _m.empty:
                _d = pd.DataFrame(kite.historical_data(int(_m.iloc[0].instrument_token),
                                                       dt.datetime.combine(t.date(), dt.time(9, 15)), t.replace(tzinfo=None), "5minute"))
                prem_ru = E.premium_runup(_d)
        except Exception:
            prem_ru = None
        # AI judge, shadow mode: writes a verdict next to the alert, never blocks it
        _jd = S.setdefault("judge", {})
        _jv = ("", "", "", "", "")
        try:
            import judge as _J
            _facts = dict(index=name, side=gbest["side"], strike=gbest["strike"], time=t.strftime("%H:%M"),
                          expiry_day=bool(is_expiry_day), score=f"{gbest['score']}/{gbest['max']}",
                          checklist=[f"{i_['factor']}: {'PASS' if i_['ok'] is True else 'FAIL' if i_['ok'] is False else 'n/a'} ({i_['detail']})"
                                     for i_ in gbest["items"]],
                          premium=round(GL["entry"], 1), spread_pct=None if gbest.get("spread") is None else round(gbest["spread"], 1),
                          india_vix=None if vix_v != vix_v else round(vix_v, 2), vix_change_pct=None if vix_c != vix_c else round(vix_c, 1),
                          adx=_r1(ind_idx.get("adx")), rsi=_r1(ind_idx.get("rsi")), atr=_r1(ind_idx.get("atr")),
                          atr_from_vwap=ctx_g.get("ext_vwap"), atr_from_open=ctx_g.get("ext_open"),
                          breakout_candles_ago=ctx_g.get("brk_age"), premium_runup_3c=prem_ru, heavyweights=hv_txt,
                          other_side_score=gres["PE" if gbest["side"] == "CE" else "CE"]["score"])
            _jv = _J.judge(st.secrets.get("GEMINI_API_KEY", ""), _facts)
        except Exception as _je:
            _jv = ("", "", "", "", str(_je)[:100])
        _jd[gk] = _jv
        fired.append(dict(key=gk, time=t.strftime("%H:%M:%S"), index=name, action=f"BUY {gbest['side']}",
                          strike=gbest["strike"], entry=GL["entry"], sl=GL["sl_premium"], t1=GL["t1"], t2=GL["t2"]))
        if SL.enabled():
            ok, err = SL.append_alert(dict(date=today, time=t.strftime("%H:%M:%S"), index=name, expiry=str(expiry),
                                           action=f"BUY {gbest['side']}", strike=gbest["strike"], source="Greeks",
                                           entry=round(GL["entry"], 1), sl=round(GL["sl_premium"], 1),
                                           t1=round(GL["t1"], 1), t2=round(GL["t2"], 1),
                                           adx=_r1(ind_idx.get("adx")), rsi=_r1(ind_idx.get("rsi")), atr=_r1(ind_idx.get("atr")),
                                           note="; ".join(x for x in (RG.log_text(reg, gbest["side"]), E.ind_warnings(gbest["side"], ind_idx), vix_w,
                                                                      (f"AI {_jv[0]} {_jv[1]}%: {_jv[2]}" if _jv[0] else f"AI judge error: {_jv[4]}")) if x),
                                           ext_vwap="" if ctx_g.get("ext_vwap") is None else ctx_g["ext_vwap"],
                                           ext_open="" if ctx_g.get("ext_open") is None else ctx_g["ext_open"],
                                           brk_age="" if ctx_g.get("brk_age") is None else ctx_g["brk_age"],
                                           prem_runup="" if prem_ru is None else prem_ru, heavy=hv_txt,
                                           **{k_: v_ for k_, v_ in SZ_G.items() if k_ != "note"}))
            if ok:
                SL.read_alerts.clear()
            else:
                st.warning(f"Could not write Greeks entry to Google Sheet: {err}")

# ---------- second strategy (paper only): Opening Range Breakout + retest. Silent: no sound, no effect on the Greeks scanner ----------
orb, orb_msg, orb_new = None, "", False
if market_open and not ONLY_GREEKS and name in ("BANKNIFTY", "NIFTY") and fut_hist is not None and gres:
    orb = E.orb_signal(fut_hist, ind_idx.get("atr", float("nan")))
    _od = S.setdefault("orb_day", {})
    if orb.get("range_ratio") is not None and SL.enabled() and _od.get((today, name)) is None:
        _rr = orb["range_ratio"]
        _od[(today, name)] = SL.log_orb_day(dict(
            date=today, index=name, or_low=round(orb["orl"], 1), or_high=round(orb["orh"], 1),
            or_width=round(orb["orh"] - orb["orl"], 1), range_ratio=_rr,
            status=("too narrow" if _rr < E.ORB_RANGE_MIN else "too wide" if _rr > E.ORB_RANGE_MAX else "in range"),
            logged_at=t.strftime("%H:%M:%S"))) or True
    if orb["ok"]:
        _os = orb["side"]
        _n_orb = sum(1 for f in fired if f["key"][-1] == "ORB" and f["key"][1] == name and f["key"][0] == today)
        _gs_o = gres[_os]
        _lv_o = _gs_o["levels"]
        _e_o = float(_gs_o.get("ltp") or _lv_o.get("entry") or 0)
        if _n_orb >= E.ORB_MAX_PER_DAY:
            orb_msg = f"ORB setup seen but the limit of {E.ORB_MAX_PER_DAY} paper trades per day is used"
        elif E.rsi_blocked(_os, ind_idx):
            orb_msg = f"ORB {_os} setup skipped: RSI {ind_idx['rsi']:.0f} is extreme"
        elif E.recent_same_side(fired, name, _os, t, 60, source="ORB"):
            orb_msg = f"ORB {_os} already alerted in the last 60 minutes"
        elif _e_o <= 0:
            orb_msg = "ORB setup seen but no option price is available"
        else:
            _ol = E.orb_option_levels(_e_o, _lv_o.get("delta", 0.5), orb["risk_idx"])
            ok_key = (today, name, _os, float(_gs_o["strike"]), "ORB")
            if not any(f["key"] == ok_key for f in fired):
                _sz_o = size_cols(name, expiry, _ol["entry"], _ol["sl"])
                _cx_o = E.entry_context(fut_hist, _os, ind_idx.get("atr", float("nan")))
                _hb_o = None
                _hc_o = heavy_confirm(kite, name)
                if _hc_o:
                    _hb_o = E.heavy_bias(_hc_o[3], E.HEAVY_W.get(name))
                _hv_o = (f"{_hb_o['label']} {_hb_o['w_pct']:+.2f}%" if _hb_o else "")
                fired.append(dict(key=ok_key, time=t.strftime("%H:%M:%S"), index=name, action=f"BUY {_os}",
                                  strike=_gs_o["strike"], entry=_ol["entry"], sl=_ol["sl"], t1=_ol["t1"], t2=_ol["t2"]))
                orb.update(strike=_gs_o["strike"], levels=_ol, size=_sz_o, heavy=_hv_o)
                orb_new = True
                if SL.enabled():
                    ok_o, err_o = SL.append_alert(dict(
                        date=today, time=t.strftime("%H:%M:%S"), index=name, expiry=str(expiry), action=f"BUY {_os}",
                        strike=_gs_o["strike"], source="ORB", entry=round(_ol["entry"], 1), sl=round(_ol["sl"], 1),
                        t1=round(_ol["t1"], 1), t2=round(_ol["t2"], 1), adx=_r1(ind_idx.get("adx")), rsi=_r1(ind_idx.get("rsi")),
                        atr=_r1(ind_idx.get("atr")),
                        note=f"ORB {orb['orl']:.0f}-{orb['orh']:.0f}; breakout {orb['brk_time']}, retest {orb['retest_time']}; idx stop {orb['sl_idx']:.0f}",
                        ext_vwap="" if _cx_o.get("ext_vwap") is None else _cx_o["ext_vwap"],
                        ext_open="" if _cx_o.get("ext_open") is None else _cx_o["ext_open"],
                        brk_age="" if _cx_o.get("brk_age") is None else _cx_o["brk_age"], heavy=_hv_o,
                        **{k_: v_ for k_, v_ in _sz_o.items() if k_ != "note"}))
                    if ok_o:
                        SL.read_alerts.clear()
                    else:
                        st.warning(f"Could not write ORB entry to Google Sheet: {err_o}")
            else:
                _prev_o = next((f for f in fired if f["key"] == ok_key), {})
                orb.update(strike=_gs_o["strike"], levels=_ol, size=size_cols(name, expiry, _ol["entry"], _ol["sl"]), heavy="",
                           logged_at=_prev_o.get("time"))

# ---------- third strategy (paper only): VWAP/EMA order + volume + cumulative delta. Silent ----------
vec, vec_msg, vec_new = None, "", False
if market_open and not ONLY_GREEKS and name in ("BANKNIFTY", "NIFTY") and fut_hist is not None and gres:
    vec = E.vec_signal(fut_hist)
    if vec["ok"]:
        _vs = vec["side"]
        _n_vec = sum(1 for f in fired if f["key"][-1] == "VEC" and f["key"][1] == name and f["key"][0] == today)
        _gs_v = gres[_vs]
        _lv_v = _gs_v["levels"]
        _e_v = float(_gs_v.get("ltp") or _lv_v.get("entry") or 0)
        _vkey = (today, name, _vs, float(_gs_v["strike"]), "VEC")
        _recent_v = E.recent_same_side(fired, name, _vs, t, 60, source="VEC")
        if _n_vec >= E.VEC_MAX_PER_DAY:
            vec_msg = f"VEC setup seen but the limit of {E.VEC_MAX_PER_DAY} paper trades per day is used"
        elif _recent_v:
            vec_msg = f"VEC {_vs} already alerted in the last 60 minutes"
        elif _e_v <= 0:
            vec_msg = "VEC setup seen but no option price is available"
        else:
            _vl = E.vec_option_levels(_e_v, _lv_v.get("delta", 0.5), vec["risk_idx"])
            if not any(f["key"] == _vkey for f in fired):
                _sz_v = size_cols(name, expiry, _vl["entry"], _vl["sl"])
                fired.append(dict(key=_vkey, time=t.strftime("%H:%M:%S"), index=name, action=f"BUY {_vs}",
                                  strike=_gs_v["strike"], entry=_vl["entry"], sl=_vl["sl"], t1=_vl["t1"], t2=_vl["t2"]))
                vec.update(strike=_gs_v["strike"], levels=_vl, size=_sz_v)
                vec_new = True
                if SL.enabled():
                    ok_v, err_v = SL.append_alert(dict(
                        date=today, time=t.strftime("%H:%M:%S"), index=name, expiry=str(expiry), action=f"BUY {_vs}",
                        strike=_gs_v["strike"], source="VEC", entry=round(_vl["entry"], 1), sl=round(_vl["sl"], 1),
                        t1=round(_vl["t1"], 1), t2=round(_vl["t2"], 1), adx=_r1(ind_idx.get("adx")), rsi=_r1(ind_idx.get("rsi")),
                        atr=_r1(ind_idx.get("atr")),
                        note=(f"VEC candle {vec['candle']}: EMA9 {vec['ema9']:.0f} EMA21 {vec['ema21']:.0f} VWAP {vec['vwap']:.0f}; "
                              f"prev vol {vec['vol_ratio']:.1f}x; cum delta {vec['cdelta']:,.0f}; R {vec['risk_idx']:.0f} pts; "
                              f"T3 {_vl['t3']:.1f}; idx SL {vec['sl_idx']:.0f}"),
                        **{k_: v_ for k_, v_ in _sz_v.items() if k_ != "note"}))
                    if ok_v:
                        SL.read_alerts.clear()
                    else:
                        st.warning(f"Could not write VEC entry to Google Sheet: {err_v}")
            else:
                _pv = next((f for f in fired if f["key"] == _vkey), {})
                vec.update(strike=_gs_v["strike"], levels=_vl, size=size_cols(name, expiry, _vl["entry"], _vl["sl"]),
                           logged_at=_pv.get("time"))

# ---------- fourth strategy (paper only): Fibonacci Mirror, Bank Nifty only. Silent ----------
fibr, fib_msg, fib_new = None, "", False
if market_open and not ONLY_GREEKS and name == "BANKNIFTY" and fut_hist is not None:
    _fs = S.setdefault("fib", {})
    if _fs.get("day") != today:
        _fs.clear()
        _fs["day"] = today
    try:
        _now_n = t.replace(tzinfo=None)
        _idx5 = E.completed_candles(fut_hist, 5, _now_n)
        if _fs.get("strike") is None:
            _di = _idx5[_idx5.index.date == t.date()] if _idx5 is not None and len(_idx5) else None
            if _di is not None and len(_di) >= 2 and (_di.iloc[1:]["close"] < _di.iloc[1:]["open"]).any():
                _fs["strike"] = float(round(spot / cfg["step"]) * cfg["step"])       # strike locked at the first run after the red index candle
        if _fs.get("strike") is None:
            fibr = dict(ok=False, reason="waiting for the first red Bank Nifty 5-min candle (first candle is skipped)", checks=[])
        else:
            _rows = inst[(inst.name == name) & (inst.expiry == expiry) & (inst.strike == _fs["strike"])]
            _ce_tok = int(_rows[_rows.instrument_type == "CE"].iloc[0].instrument_token)
            _pe_tok = int(_rows[_rows.instrument_type == "PE"].iloc[0].instrument_token)
            _ce5 = E.completed_candles(opt_candles(kite, _ce_tok, "5minute"), 5, _now_n)
            _pe5 = E.completed_candles(opt_candles(kite, _pe_tok, "5minute"), 5, _now_n)
            fibr = {}
            for _fsd, _tok in (("CE", _ce_tok), ("PE", _pe_tok)):
                _st = E.fib_setup(_idx5, _ce5, _pe5, _fsd, _now_n)
                _st["side"] = _fsd
                _st["strike"] = _fs["strike"]
                if _st.get("ok"):
                    _fk = (today, name, _fsd, float(_fs["strike"]), "FIB")
                    _s1 = E.completed_candles(opt_candles(kite, _tok, "minute"), 1, _now_n)
                    _en = E.fib_entry(_st, _s1, _now_n)
                    _st["entry"] = _en
                    if _en["ok"]:
                        _vs_prev = next((f for f in fired if f["key"] == _fk), None)
                        if _vs_prev is None:
                            _sz_f = size_cols(name, expiry, _en["entry"], _en["sl"])
                            fired.append(dict(key=_fk, time=t.strftime("%H:%M:%S"), index=name, action=f"BUY {_fsd}",
                                              strike=_fs["strike"], entry=_en["entry"], sl=_en["sl"], t1=_en["t1"], t2=_en["t2"]))
                            _st["new"] = True
                            fib_new = True
                            if SL.enabled():
                                ok_f, err_f = SL.append_alert(dict(
                                    date=today, time=t.strftime("%H:%M:%S"), index=name, expiry=str(expiry), action=f"BUY {_fsd}",
                                    strike=_fs["strike"], source="FIB", entry=round(_en["entry"], 1), sl=round(_en["sl"], 1),
                                    t1=round(_en["t1"], 1), t2=round(_en["t2"], 1), adx=_r1(ind_idx.get("adx")),
                                    rsi=_r1(ind_idx.get("rsi")), atr=_r1(ind_idx.get("atr")),
                                    note=(f"FIB setup {_st['setup_time']} (index red {_st['index_setup']}); setup high {_st['s_high']:.1f} "
                                          f"low {_st['s_low']:.1f}; stop = fib 0.50 {_st['stop']:.1f} (exit on a 5-min CLOSE below it); "
                                          f"1-min entry candle {_en['candle']}; R {_en['r']:.1f}; T3 {_en['t3']:.1f}"),
                                    **{k_: v_ for k_, v_ in _sz_f.items() if k_ != "note"}))
                                if ok_f:
                                    SL.read_alerts.clear()
                                else:
                                    st.warning(f"Could not write FIB entry to Google Sheet: {err_f}")
                        else:
                            _st["logged_at"] = _vs_prev.get("time")
                fibr[_fsd] = _st
    except Exception as _fe:
        fibr = dict(ok=False, reason=f"Fibonacci data error: {type(_fe).__name__}: {_fe}", checks=[])

if keep_awake:   # best effort: asks the browser not to dim the screen; ignored if the browser refuses
    import streamlit.components.v1 as _c
    _c.html("<script>let l=null;async function w(){try{l=await navigator.wakeLock.request('screen');}catch(e){}}"
            "w();document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')w();});</script>",
            height=0)

# ---------- header ----------
st.caption(f"{t.strftime('%a %d %b %Y %H:%M:%S')} IST | {'MARKET OPEN' if market_open else 'MARKET CLOSED (last data)'}"
           f" | OI baseline taken {b['at']} | trend data: {hsrc}"
           f"{f' | auto-refresh {refresh}s' if refresh and market_open else ''}")
_po_has = bool(_po.get("rows") and (_po["rows"]["NIFTY"] or _po["rows"]["BANKNIFTY"] or _po.get("stocks") or preopen_now))
# the pre-open tables are heavy for a phone browser: show them during 9:00-9:30, afterwards only when switched on
_po_show = _po_has and ((t.weekday() < 5 and t.time() < dt.time(9, 30)) or st.toggle("Show today's pre-open tracker (heavy, slows the page)", value=False, key="po_show"))
if _po_show:
    with st.expander("Pre-open tracker (9:00-9:15): Nifty and Bank Nifty futures, minute by minute", expanded=preopen_now):
        for _nm in ("NIFTY", "BANKNIFTY"):
            _rr = _po["rows"][_nm]
            if not _rr:
                continue
            _df = pd.DataFrame([{"time": r["time"][:5], "fut price": r["last"], "gap %": r["gap_pct"], "volume": r["volume"],
                                 "added": r["added"], "buy qty": r["buy_qty"], "sell qty": r["sell_qty"],
                                 "imbalance %": r["imbalance_pct"], "NSE est %": r.get("iep_pct", float("nan")),
                                 "NSE view": r.get("iep_label", ""), "stocks vol": r.get("st_vol", float("nan")),
                                 "adv/dec": f'{r.get("adv", "")}/{r.get("dec", "")}', "heavy wtd %": r["heavy_pct"], "heavy": r["heavy_label"]}
                                for r in _rr]).round(2)
            st.write(f"**{_nm}** (current-month futures)")
            st.dataframe(_df, hide_index=True, width="stretch")
        _sr = _po.get("stocks")
        if _sr:
            _sd = pd.DataFrame(_sr)
            _sd["time"] = _sd["time"].str[:5]
            _sd = _sd.drop_duplicates(["time", "symbol"], keep="last")
            st.write("**Heavyweight stocks** (Nifty and Bank Nifty), pre-open")
            st.caption("Indicative price change % by minute")
            st.dataframe(_sd.pivot(index="time", columns="symbol", values="change_pct").round(2), width="stretch")
            st.caption("Matched quantity by minute")
            st.dataframe(_sd.pivot(index="time", columns="symbol", values="matched_qty"), width="stretch")
            _last = _sd[_sd["time"] == _sd["time"].max()][["symbol", "group", "price", "prev_close", "change_pct", "matched_qty",
                                                          "buy_qty", "sell_qty", "imbalance_pct", "kite_volume", "source"]].round(2)
            st.caption(f"Latest minute ({_sd['time'].max()})")
            st.dataframe(_last, hide_index=True, width="stretch")
        st.caption("Volume is cumulative; 'added' is the increase since the previous minute. Imbalance = (buy qty - sell qty) / total pending. "
                   "NSE pre-open for futures: orders 9:00-9:08, price matching 9:08-9:12, then normal trading at 9:15. "
                   f"NSE pre-open feed: {S.get('nse_pre_err') or 'OK' if _po.get('stocks') else 'not fetched yet'}. "
                   "'NSE est %' is the weighted indicative (equilibrium) price move of the index heavyweights from NSE's pre-open feed, which keeps "
                   "changing before 9:08, while the futures price stays at yesterday's close until matching. "
                   "Rows are also saved to the 'PreOpen' tab of your Sheet. Needs the app open during 9:00-9:15; fields come straight "
                   "from Kite and are blank when the feed does not supply them."
                   + (f" Last error: {_po['err']}" if _po.get("err") else ""))
if holiday_stop:
    st.warning("No candles for today yet: this looks like an exchange holiday or the Kite feed is not live. "
               "Everything below is the LAST trading day's data. Signals, alerts and logging are paused.")
# ---------- AI Trading Intelligence Hub (paper only: nothing here places an order) ----------
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def fetch_delivery_days(day_key, symbols):
    """Last ~21 NSE daily delivery files (sec_bhavdata_full). Returns (days oldest-first as [(date, {SYMBOL: dict})], error text)."""
    import requests
    days, err, tried, d = [], "", 0, now().date()
    while len(days) < 22 and tried < 40:
        d -= dt.timedelta(days=1)
        if d.weekday() >= 5:
            continue
        tried += 1
        try:
            r = requests.get(f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv", headers=_UA, timeout=15)
            if r.status_code == 200:
                days.append((d.isoformat(), SC.parse_delivery_csv(r.text, set(symbols))))
            elif r.status_code not in (403, 404):
                err = f"HTTP {r.status_code}"
            elif r.status_code == 403:
                err = "NSE refused the delivery file (HTTP 403)"
        except Exception as e_:
            err = type(e_).__name__
        if len(days) == 0 and tried >= 6:
            break
    days.sort()
    return days, ("" if len(days) >= 6 else (err or f"only {len(days)} delivery files found"))


def hub_log_trade(out, sub, expiry_s, lot, kind_note=""):
    """Write ONE paper trade (CONFIRMED, or EARLY when allowed) to the Hub_journal tab. Returns (done, message)."""
    fin, opt = out["final"], out["option"]
    if not (fin["paper_allowed"] and opt and opt["cand"]):
        return False, ""
    if out["grade"] == "EARLY" and not allow_early:
        return False, "EARLY signal: shown only, not paper-traded (sidebar option is off)"
    hl = S.setdefault("hub_logged", {})
    if (today, sub) in hl:
        return False, ""
    c_, l_, r_, tm_ = opt["cand"], opt["lv"], out["risk"], opt["tm"]["rows"]
    qty_ = r_["lots"] * lot
    ok_, er_ = SL.append_hub(dict(
        date=today, time=t.strftime("%H:%M:%S"), index=sub, expiry=expiry_s, action="BUY " + c_["side"], strike=int(c_["strike"]),
        entry=round(c_["entry"], 1), sl=l_["sl"], t1=l_["t1"], t2=l_["t2"], mode="Hub intraday",
        regime=reg["regime"] if (reg and kind_note != "stock") else "", decision=fin["final"], confidence=fin["score"],
        spread_pct=round(c_["spread_pct"], 2), delta=round(c_["delta"], 2), iv=round(c_["iv"], 1),
        theta_day=round(c_["theta"], 1) if c_["theta"] == c_["theta"] else "", lots=r_["lots"], qty=qty_, cost=round(c_["entry"] * qty_),
        risk_amt=r_["planned_loss"], down_net=tm_[0]["Net_PnL"], side_net=tm_[1]["Net_PnL"], up_net=tm_[2]["Net_PnL"],
        reasons=" | ".join(x for sg_ in out["signals"] if sg_["signal"] != "WAIT" for x in sg_["reasons"])[:400],
        strategy=(fin["strategy"] or "")[:1], grade=out["grade"], judge=" | ".join(fin["reasons"])[:300]))
    if ok_:
        hl[(today, sub)] = t
        S["hub_new"] = True
        SL.read_hub.clear()
        return True, ""
    return False, "Could not write the Hub trade to the Sheet: " + er_


hub_out, hub_err, hub_note, hub_rows = None, "", "", []
HUBS = S.setdefault("hub_obj", HC.Hub())
try:
    hub_rows = SL.read_hub() if SL.enabled() else []
    _hs = HB.day_state(hub_rows, today)
    _lsx = inst[(inst.name == name) & (inst.expiry == expiry) & inst.instrument_type.isin(["CE", "PE"])]
    _hlot = int(_lsx.iloc[0].lot_size) if not _lsx.empty else 0
    _vwf = float("nan")
    try:
        _vwf = float(E.vwap_daily(fut_hist).iloc[-1])
    except Exception:
        pass
    _evs = [dict(title=str(r_.get("title") or r_.get("event") or r_.get("name") or "event"), impact=r_.get("impact"),
                 country=r_.get("country"), when=r_["when"]) for r_ in (globals().get("_gcr0") or [])]
    _prevc = None
    try:
        _pp = hist[hist.index.date < t.date()]
        _prevc = float(_pp["close"].iloc[-1]) if len(_pp) else None
    except Exception:
        pass
    _hbx, _hbok = globals().get("_hbr"), globals().get("_hb_ok", False)
    _hcfg = dict(capital=float(cap_amt), risk_pct=float(risk_pct), risk_pct_early=float(risk_pct) / 2.0, daily_loss_pct=float(daily_loss_pct))
    hub_out = OR.evaluate_index(dict(
        subject=name, now=t, market_open=bool(market_open), feed_live=not holiday_stop, spot=spot, prev_close=_prevc, spot5=hist, fut5=fut_hist,
        fut_ltp=F, chain_n=int(chain[["ce_ltp", "pe_ltp"]].notna().all(axis=1).sum()), vix=vix_v, vix_chg=vix_c, global_score=gscore, gift_pct=gift,
        heavy_pct=(_hbx["w_pct"] if (_hbx and _hbok) else None), events=_evs, journal=hub_rows, state=_hs, cfg=_hcfg, reg=reg, chain=chain, F=F, T=T,
        atm=atm, step=cfg["step"], atr=ind_idx.get("atr"), lot_size=_hlot, vwap_fut=_vwf, is_expiry_day=bool(is_expiry_day),
        event_soon=bool(globals().get("_ev_soon", False))), HUBS)
    hub_out["cfg"], hub_out["state"] = _hcfg, _hs
    if market_open and in_window and not holiday_stop and SL.enabled():
        _done, _msg = hub_log_trade(hub_out, name, str(expiry), _hlot)
        hub_note = _msg
        _hd = S.setdefault("hub_dec", {})
        _hk = (hub_out["final"]["final"], hub_out["grade"] or "", reg["regime"] if reg else "")
        _hp = _hd.get((today, name))
        if not (reg and reg.get("early")) and (_hp is None or _hp[0] != _hk or (t - _hp[1]).total_seconds() >= 1800):
            _hd[(today, name)] = (_hk, t)
            _oo = hub_out["option"]
            SL.log_hub_decision([dict(date=today, time=t.strftime("%H:%M"), index=name, spot=round(spot, 1), regime=_hk[2],
                                      decision=_hk[0], strategy=(hub_out["final"]["strategy"] or "")[:1], grade=_hk[1],
                                      side=(hub_out["signals"][1]["extra"] or {}).get("side", ""),
                                      strike=int(_oo["cand"]["strike"]) if _oo and _oo["cand"] else "",
                                      lots=hub_out["risk"]["lots"] if hub_out["risk"] else "",
                                      blockers=" | ".join(hub_out["global_vetoes"] + ((hub_out["risk"] or {}).get("vetoes") or []))[:300],
                                      reasons=" | ".join(hub_out["final"]["reasons"])[:400])])
except Exception as _he:
    hub_err = f"{type(_he).__name__}: {str(_he)[:200]}"

# ---- Strategy A: F&O stock scan (opt-in, slow) ----
HSTK = S.setdefault("hub_stk", dict(at=None, cands=[], rows=[], err="", deliv_err=""))
if hub_stock_scan and market_open and in_window and not holiday_stop and hub_err == "" and (
        HSTK["at"] is None or (t - HSTK["at"]).total_seconds() >= 600):
    HSTK["at"] = t
    try:
        with st.spinner("AI Hub: scanning F&O stocks (about a minute)..."):
            _syms = tuple(sorted(set(K.STOCKS.values())))
            _ddays, HSTK["deliv_err"] = fetch_delivery_days(today, _syms)
            _futs = inst[(inst.instrument_type == "FUT") & (inst.expiry >= t.date()) & (inst.exchange == "NFO")]
            _fno = set(_futs.name)
            _sq = kite.quote([f"NSE:{s_}" for s_ in _syms])
            _sp = {k_[4:]: v_.get("ohlc", {}).get("close") for k_, v_ in _sq.items()}
            _sl = {k_[4:]: v_.get("last_price") for k_, v_ in _sq.items()}
            _data = {}
            for s_ in _syms:
                if s_ not in _fno:
                    continue
                try:
                    _fr = _futs[_futs.name == s_].sort_values("expiry").iloc[0]
                    _time.sleep(0.34)
                    _data[s_] = dict(fut5=stock_candles(kite, int(_fr.instrument_token)), prev_close=_sp.get(s_), spot_last=_sl.get(s_), fr=_fr)
                except Exception:
                    continue
            HSTK["cands"] = SC.scan_all(_data, t, top=12)
            _rows = []
            for cd_ in HSTK["cands"][:8]:
                sym_ = cd_["symbol"]
                dd_ = _data[sym_]
                _dctx = SC.delivery_context(_ddays, sym_) if _ddays else None

                def _chain_fn(sym_=sym_, dd_=dd_):
                    ex_ = sorted(e for e in inst[(inst.name == sym_) & inst.instrument_type.isin(["CE", "PE"])].expiry.unique() if e >= t.date())[0]
                    ks_ = inst[(inst.name == sym_) & (inst.expiry == ex_) & (inst.instrument_type == "CE")].strike
                    last_ = float(dd_["spot_last"] or dd_["fut5"]["close"].iloc[-1])
                    step_ = K.pick_step(ks_, last_)
                    ch_, atm_ = build_chain(kite, inst, sym_, ex_, last_, step_, 3)
                    T_ = max((dt.datetime.combine(ex_, dt.time(15, 30), tzinfo=IST) - t).total_seconds() / (365 * 86400), 1e-6)
                    ch_ = E.add_greeks(ch_, last_, T_)
                    ls_ = inst[(inst.name == sym_) & (inst.expiry == ex_) & inst.instrument_type.isin(["CE", "PE"])]
                    return dict(chain=ch_, F=last_, T=T_, atm=atm_, step=step_, lot_size=int(ls_.iloc[0].lot_size),
                                atr=E.indicators(dd_["fut5"]).get("atr"), expiry=ex_)
                try:
                    so_ = OR.evaluate_stock(dict(
                        subject=sym_, now=t, market_open=True, feed_live=True, spot=dd_["spot_last"], prev_close=dd_["prev_close"], spot5=None,
                        fut5=dd_["fut5"], fut_ltp=float(dd_["fut5"]["close"].iloc[-1]), vix=vix_v, vix_chg=vix_c, global_score=gscore, gift_pct=gift,
                        events=_evs, journal=hub_rows, state=HB.day_state(hub_rows, today), cfg=_hcfg, idx_fut5=fut_hist, delivery=_dctx,
                        delivery_err=HSTK["deliv_err"] or "No delivery history for this stock", candidate=cd_, chain_fn=_chain_fn,
                        event_soon=bool(globals().get("_ev_soon", False))), HUBS)
                except Exception as e_:
                    _rows.append(dict(symbol=sym_, final="ERROR", why=f"{type(e_).__name__}: {str(e_)[:80]}"))
                    continue
                msg_ = ""
                if so_["option"] and so_["option"]["cand"] and so_["final"]["paper_allowed"]:
                    _mt = so_["option"].get("meta") or {}
                    ex2_, lot2_ = str(_mt.get("expiry", "")), int(_mt.get("lot_size", 0))
                    done_, msg_ = hub_log_trade(so_, sym_, ex2_, lot2_, "stock")
                _rows.append(dict(symbol=sym_, final=so_["final"]["final"], hint=cd_["direction_hint"], scan_score=cd_["score"],
                                  delivery=so_["cards"][0]["summary"], why=" | ".join(so_["final"]["reasons"])[:220], note=msg_))
            HSTK["rows"] = _rows
            HSTK["err"] = ""
    except Exception as _se:
        HSTK["err"] = f"{type(_se).__name__}: {str(_se)[:200]}"

# ---------- IVNI (Agent 11): NIFTY + India VIX, PAPER ONLY, read-only Kite data. Isolated: a failure here only affects its own tab ----------
IVNI = dict(out=None, err="", ran=False, rows=[])
IVNI_DB_PATH = "ivni_paper.sqlite"                          # NOTE: Streamlit Cloud disk is temporary; the Sheet tab IVNI_journal is the permanent record
if IVNI_OK and t.weekday() < 5 and t.time() >= dt.time(9, 15):
    try:
        _iv = S.setdefault("ivni", dict(db=_ID.IvniDB(IVNI_DB_PATH), toks=None, vd=None, vd_day=None, last=0.0, out=None, journal=set()))
        if _time.time() - _iv["last"] >= 30 or _iv["out"] is None:
            _tn = t.replace(tzinfo=None)
            if _iv["toks"] is None:
                _iv["toks"] = _IH.index_tokens(kite)
            if _iv["vd_day"] != today:
                _iv["vd"], _iv["vd_day"] = _IH.fetch_vix_daily(kite, _iv["toks"][1], _tn), today
            _n5, _v5 = _IH.fetch_5m(kite, _iv["toks"][0], _tn), _IH.fetch_5m(kite, _iv["toks"][1], _tn)
            _hs2 = HB.day_state(hub_rows, today)

            def _ivni_ctx(info):                              # Hub-side facts for the Central Risk Engine (real values, no defaults that approve)
                _own = _iv["db"].day_counters(today, "REAL")
                return dict(holiday_or_feed_down=False, event_soon=bool(globals().get("_ev_soon", False)),
                            today_net=float(_hs2["today_net"]) + float(_own["realized"]), consec_losses=int(_hs2["consec_losses"]),
                            open_total=len(_hs2["open_idx"]))
            _iv["out"] = _IH.live_cycle(_IA.IvniAgent, _iv["db"], kite, load_instruments(kite, t.strftime("%Y-%m-%d")), _IC.load_config(), RK,
                                         dict(capital=float(cap_amt), daily_loss_pct=float(daily_loss_pct)), _ivni_ctx, _tn, _n5, _v5, _iv["vd"])
            _iv["last"] = _time.time()
            IVNI["ran"] = True
            try:                                              # permanent journal of closed paper trades (skips rows already in the Sheet)
                _new = _IH.journal_rows(_iv["db"], t.date(), _iv["journal"])
                if _new and SL.enabled():
                    _sh = SL._gc().open_by_key(st.secrets["SHEET_ID"])
                    try:
                        _ws = _sh.worksheet("IVNI_journal")
                    except Exception:
                        _ws = _sh.add_worksheet("IVNI_journal", rows=1000, cols=len(_IH.JOURNAL_HEADERS))
                    if _ws.row_values(1) != _IH.JOURNAL_HEADERS:
                        _ws.update(values=[_IH.JOURNAL_HEADERS], range_name="A1")
                    _have = {(r_[0], r_[1], r_[2], r_[3], r_[4]) for r_ in _ws.get_all_values()[1:] if len(r_) > 4}
                    for _r in _new:
                        if tuple(str(x) for x in _r[:5]) not in _have:
                            _ws.append_row(_r, value_input_option="USER_ENTERED")
            except Exception as _je:
                IVNI["err"] = f"journal: {type(_je).__name__}: {str(_je)[:120]}"
        IVNI["out"] = _iv["out"]
    except Exception as _ie2:
        IVNI["err"] = f"{type(_ie2).__name__}: {str(_ie2)[:200]}"

thub, tag, tsc, tpp, tmv, t1, t2, t3, t4, t6, t9, t10, tarch, tivni = st.tabs(
    ["AI Hub", "Agents", "Scanner", "Paper & Journal", "Market view", "Chart", "Option chain", "OI chart", "Global", "Zones", "Pre-market", "Events",
     "Archive (old)", "IVNI (Agent 11)"])
with tivni:
    st.caption("IVNI - India VIX & NIFTY Intelligence Agent (Agent 11). PAPER ONLY, read-only Kite data, no orders. NIFTY + India VIX only. Needs the app open to run.")
    if not IVNI_OK:
        st.warning(f"IVNI files are not installed or failed to load: {IVNI_IMPORT_ERR}")
    elif IVNI["err"] and IVNI["out"] is None:
        st.error(f"IVNI could not run: {IVNI['err']}")
    elif IVNI["out"] is None:
        st.info("IVNI starts after 09:15 on trading days.")
    else:
        _o = IVNI["out"]
        _c, _m = _o["card"], _o["meta"]
        if _m.get("verified"):
            st.success(f"Contract data verified from the Kite contract master ({_m['asof']}): lot size {_m['lot_size']}, strike step {_m['strike_step']:.0f}, next expiry {_m['expiries'][0]}")
        else:
            st.error(f"Paper entries are BLOCKED: contract data not verified ({_m.get('reason')})")
        (st.warning if _c["status"] != "OK" else st.info)(f"{_c['summary']}   (data quality: {_c['quality']})")
        for _f in _c["findings"]:
            st.write("- " + str(_f))
        _d = _o.get("detail") or {}
        _sg = _d.get("signals") or []
        if _sg:
            st.markdown("**Signals today** (every rejection has a reason)")
            st.dataframe(pd.DataFrame([dict(time=s_["trigger_ts"][11:16], model=s_["model"], side=s_["side"], level=round(s_["level"], 1), status=s_["status"],
                                            quality=s_["quality"], why=(s_["detail"] or "")[:160]) for s_ in _sg]), use_container_width=True, hide_index=True)
        _tr = [x_ for x_ in S["ivni"]["db"].trades("REAL") if str(x_["trade_date"]) == today] if "ivni" in S else []
        if _tr:
            st.markdown("**Closed paper trades today**")
            st.dataframe(pd.DataFrame([dict(model=x_["model"], side=x_["side"], entry=x_["entry_ts"][11:16], exit=x_["exit_ts"][11:16], entry_fill=round(x_["entry_fill"], 2),
                                            exit_fill=round(x_["exit_fill"], 2), reason=x_["exit_reason"], lots=x_["lots"], net=round(x_["net"])) for x_ in _tr]),
                         use_container_width=True, hide_index=True)
        if IVNI["err"]:
            st.caption("Note: " + IVNI["err"])
    st.caption("Rules and assumptions: IVNI_DEFINITIONS.md. Entry needs: verified contract data, fresh two-sided option quote with volume, Central Risk Engine approval. The temporary disk is wiped on a restart; closed trades are copied to the Sheet tab IVNI_journal.")
with tarch:
    st.caption("The old strategies are switched OFF: no new alerts, no Sheet rows. These screens are only an archive of the old layout and will be deleted once the AI Hub has proven itself.")
    tsig, t5, t7, t8 = st.tabs(["Signals (old)", "Build-up (old)", "Tracker (old)", "Stocks (old)"])
import streamlit.components.v1 as _swipe                 # swipe left / right on the page to move to the next / previous tab
_swipe.html("""<script>
(function () {
  const d = window.parent.document;
  if (d.__mdSwipe) return;
  d.__mdSwipe = true;
  let x0 = null, y0 = 0, t0 = 0, skip = false;
  const bad = el => el.closest && el.closest('[data-testid="stDataFrame"], .js-plotly-plot, canvas, input, [role="slider"], [data-baseweb="select"], [data-testid="stSidebar"]');
  d.addEventListener('touchstart', e => {
    if (e.touches.length !== 1) { x0 = null; return; }
    const p = e.touches[0]; x0 = p.clientX; y0 = p.clientY; t0 = Date.now(); skip = !!bad(e.target);
  }, {passive: true});
  d.addEventListener('touchend', e => {
    if (x0 === null || skip) return;
    const p = e.changedTouches[0], dx = p.clientX - x0, dy = p.clientY - y0; x0 = null;
    if (Math.abs(dx) < 90 || Math.abs(dy) > 60 || Date.now() - t0 > 700) return;
    const list = d.querySelector('[data-baseweb="tab-list"]'); if (!list) return;
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    const i = tabs.findIndex(b => b.getAttribute('aria-selected') === 'true');
    const j = dx < 0 ? i + 1 : i - 1;
    if (j >= 0 && j < tabs.length) {
      tabs[j].click(); tabs[j].scrollIntoView({inline: 'center', block: 'nearest'});
      const m = d.querySelector('[data-testid="stMain"]') || d.querySelector('section.main'); if (m) m.scrollTo({top: 0});
    }
  }, {passive: true});
})();
</script>""", height=0)
with thub:
    st.markdown("**AI Trading Intelligence Hub** | paper trading only. It never places an order: you decide and trade yourself.")
    if hub_err:
        st.warning("AI Hub error: " + hub_err)
    if hub_out is None:
        st.info("The Hub is not ready yet (waiting for data).")
    else:
        _fin = hub_out["final"]
        _col = {"LONG": "#16a34a", "SHORT": "#dc2626", "WAIT": "#64748b"}[_fin["final"]]
        _tag = f" | {_fin['strategy'][:1]} | {hub_out['grade']}" if _fin["final"] != "WAIT" and _fin["strategy"] else ""
        st.markdown(f'<div class="mdmood" style="background:{_col}">{name}: FINAL {_fin["final"]}{_tag}</div>', unsafe_allow_html=True)
        for _r_ in _fin["reasons"]:
            st.write("- " + _r_)
        if hub_note:
            st.info(hub_note)
        if hub_out["global_vetoes"]:
            st.error("Risk Engine blocks new trades now: " + "; ".join(hub_out["global_vetoes"]))
        _pl = hub_out["plan"]
        st.markdown("**Today's plan (Strategy C, adaptive)**")
        st.info(f"Regime: **{_pl['regime']}**. {_pl['headline']}")
        st.write("Wait for: " + "; ".join(_pl.get("wait_for", [])) + ".  Avoid: " + "; ".join(_pl.get("avoid", [])) + ".")
        st.caption("Strategy library and validation status: " + " | ".join(f"{x['name']}: {x['status']}" for x in _pl["library"]))
        st.markdown("**The three strategies (independent)**")
        st.dataframe(pd.DataFrame([dict(Strategy=s_["strategy"], Signal=s_["signal"], Score=s_["score"], Why=" | ".join(s_["reasons"])[:260])
                                   for s_ in hub_out["signals"]]), hide_index=True, width="stretch")
        _o = hub_out["option"]
        if _o and _o["cand"]:
            _c, _l = _o["cand"], _o["lv"]
            _rk = hub_out["risk"] or {}
            st.markdown("**Option candidate**" + ("" if not _o["reason"] else " (NOT qualified)"))
            st.dataframe(pd.DataFrame([dict(
                Contract=f"{int(_c['strike'])} {_c['side']}", Entry_ask=round(_c["entry"], 1), Stop=_l["sl"], Target1=_l["t1"], Target2=_l["t2"],
                Lots=(_rk.get("lots") or _o["rk"]["lots"]), Max_loss_Rs=(_rk.get("planned_loss") or _o["rk"]["planned_loss"]),
                Spread_pct=round(_c["spread_pct"], 1), Delta=round(_c["delta"], 2), IV_pct=round(_c["iv"], 1),
                Theta_day=round(_c["theta"], 1) if _c["theta"] == _c["theta"] else None)]), hide_index=True, width="stretch")
            if _o["reason"]:
                st.warning(_o["reason"])
            _zr = 0.2 * (ind_idx.get("atr") or 0)
            st.write(f"Index levels: entry zone {spot - _zr:,.0f} to {spot + _zr:,.0f} | stop {_l['idx_sl']:,.0f} | T1 {_l['idx_t1']:,.0f} | T2 {_l['idx_t2']:,.0f}")
            st.caption("Invalid if a 5-min candle closes beyond VWAP against the trade, or the index reaches the stop level. Paper exit by 15:15. "
                       "Plan: book half at T1 and move the stop to entry, the rest at T2.")
            if _o["alt"]:
                _a = _o["alt"]
                st.caption(f"Alternative: {int(_a['strike'])} {_a['side']} at ask {_a['entry']:.1f} (delta {abs(_a['delta']):.2f}, spread {_a['spread_pct']:.1f}%)")
            if _o["tm"]:
                st.markdown("**Time Machine (what-if, after charges and slippage)**")
                st.dataframe(pd.DataFrame(_o["tm"]["rows"]).rename(columns={"Index_move": "Index move", "Index_end": "Index end", "Option_price": "Option price",
                                                                           "Net_PnL": "Net P&L (Rs)", "R": "R multiple"}), hide_index=True, width="stretch")
                st.caption("Probability: Insufficient Data | Expected value: Insufficient Data (no honest sample yet).")
        _cf, _hs2 = hub_out["cfg"], hub_out["state"]
        st.markdown("**Risk Engine** (fixed rules: no AI can change or override them)")
        st.write(f"Paper capital Rs {_cf['capital']:,.0f} | risk per confirmed trade {_cf['risk_pct']:g}% = Rs {_cf['capital'] * _cf['risk_pct'] / 100:,.0f} "
                 f"(EARLY {_cf['risk_pct_early']:g}%) | daily loss limit {_cf['daily_loss_pct']:g}% = Rs {_cf['capital'] * _cf['daily_loss_pct'] / 100:,.0f}")
        st.write(f"Today net Rs {_hs2['today_net']:,.0f} | losses in a row {_hs2['consec_losses']}/{RK.DEFAULTS['max_consec_losses']} | "
                 f"open paper positions {len(_hs2['open_idx'])}/{RK.DEFAULTS['max_open_total']} | minimum reward/risk 1:{RK.DEFAULTS['min_rr']:g}")
        st.caption("Blocks: spread above 3%, stop wider than 40% of premium, expiry day, VIX 25+ or +10%, event within 4 hours, before 9:30 and after 14:30, "
                   "stale or missing data, a second trade on the same underlying. A Risk block ALWAYS makes the final answer WAIT.")
        st.caption("News agent and Chief AI (Claude API): not connected yet | Swing mode: later | Live orders: none, by design.")
    _td = [r for r in hub_rows if str(r.get("date")) == today]
    if _td:
        st.markdown("**Today's AI Hub paper trades**")
        st.dataframe(pd.DataFrame(_td)[["time", "index", "action", "strike", "entry", "sl", "t1", "t2", "lots", "strategy", "grade", "outcome", "pnl_pct", "net_amt"]],
                     hide_index=True, width="stretch")

with tag:
    st.markdown("**Ten specialist agents: report cards** (each agent writes its card to the Hub; the Judge reads them)")
    if hub_out is None:
        st.info("No reports yet.")
    else:
        _rows = []
        for c_ in hub_out["cards"]:
            _rows.append(dict(Agent=c_["agent"], Subject=c_["subject"], Status=c_["status"], Quality=c_["quality"], Score=c_["score"],
                              Summary=c_["summary"], Data_as_of=None if c_["data_asof"] is None else str(c_["data_asof"])[11:16]))
        st.dataframe(pd.DataFrame(_rows), hide_index=True, width="stretch")
        for c_ in hub_out["cards"]:
            with st.expander(f"{c_['agent']}: {c_['status']} / {c_['quality']}"):
                st.write(c_["summary"])
                for f_ in c_["findings"]:
                    st.write("- " + f_)
        st.caption("UNAVAILABLE means the data is missing and nothing is invented. NA means the agent does not apply to this symbol. Agents never talk to each other.")

with tsc:
    st.markdown("**Free Pre-Signal Scanner and Strategy A (high-delivery F&O stocks)**")
    if not hub_stock_scan:
        st.info("Stock scanning is OFF. Turn on 'AI Hub: scan F&O stocks' in the sidebar (it takes about a minute per scan, every 10 minutes, and needs the page open).")
    else:
        if HSTK["err"]:
            st.warning("Scanner error: " + HSTK["err"])
        if HSTK["deliv_err"]:
            st.warning("Delivery data: " + HSTK["deliv_err"] + ". Without it Strategy A can only say WAIT.")
        if HSTK["at"] is not None:
            st.caption(f"Last scan {HSTK['at'].strftime('%H:%M:%S')} IST")
        if HSTK["cands"]:
            st.markdown("Candidates (the scanner is NOT a signal engine):")
            st.dataframe(pd.DataFrame([dict(Symbol=c_["symbol"], Hint=c_["direction_hint"], Score=c_["score"], Volume_x=c_["vol_x"], Day_pct=c_["day_pct"],
                                            Data=c_["quality"], Reason=c_["reason"]) for c_ in HSTK["cands"]]), hide_index=True, width="stretch")
        elif HSTK["at"] is not None:
            st.caption("No candidate right now.")
        if HSTK["rows"]:
            st.markdown("Hub verdict per candidate:")
            st.dataframe(pd.DataFrame(HSTK["rows"]), hide_index=True, width="stretch")

with tpp:
    st.markdown("**Paper trading, journal and performance** (all virtual: net of charges and slippage)")
    _m = HB.metrics(hub_rows)
    if _m["n"] == 0:
        st.caption("No finished AI Hub paper trades yet.")
    else:
        st.dataframe(pd.DataFrame([dict(Trades=_m["n"], Win_pct=round(_m["win_rate"]), Avg_win=round(_m["avg_win"]), Avg_loss=round(_m["avg_loss"]),
                                        Expectancy=round(_m["expectancy"]), Profit_factor=None if _m["profit_factor"] is None else round(_m["profit_factor"], 2),
                                        Max_drawdown=round(_m["max_dd"]), Net_total=round(_m["total_net"]))]), hide_index=True, width="stretch")
        if _m["small_sample"]:
            st.warning(f"Only {_m['n']} finished trades: too few to judge. Wait for 30+ trades over 10+ trading days before changing any rule.")
    _stt = ST_lib = None
    try:
        import strategies as _ST
        _stt = _ST.library_status(_m, float(cap_amt))
        st.caption("Validation status (fixed rules): trend-following = " + _stt["trend-following"] +
                   ". PAPER APPROVED needs 30+ trades, positive expectancy, profit factor 1.3+ and drawdown within 3% of capital.")
    except Exception:
        pass
    if hub_rows:
        _jr = pd.DataFrame(hub_rows)
        _cols = [c_ for c_ in ("date", "time", "index", "action", "strike", "entry", "sl", "t1", "t2", "lots", "strategy", "grade", "outcome", "pnl_pct", "net_amt", "down_net", "side_net", "up_net") if c_ in _jr.columns]
        st.markdown("Journal (latest 60):")
        st.dataframe(_jr[_cols].iloc[::-1].head(60), hide_index=True, width="stretch")
        st.caption("The Sheet tabs Hub_journal (trades) and Hub_decisions (every Hub decision with its reasons) hold the full history.")
    else:
        st.caption("Journal is empty. The Hub writes a row only when the Judge says LONG/SHORT and the Risk Engine approves.")

with tsig:
    if reg:
        _rc = {"TREND UP": "#16a34a", "TREND DOWN": "#dc2626", "SIDEWAYS": "#d97706", "UNCLEAR": "#64748b", "TOO EARLY": "#64748b"}[reg["regime"]]
        st.markdown(f'<div class="mdmood" style="background:{_rc}">REGIME: {reg["regime"]} &nbsp;|&nbsp; {reg["direction_text"]} ({reg["direction"]:+.1f}) '
                    f'&nbsp;|&nbsp; {reg["adx_text"]}</div>', unsafe_allow_html=True)
        st.caption(reg["regime_text"] + ("  Overlays: " + ", ".join(reg["overlays"]) + "." if reg["overlays"] else ""))
        for _on in reg["overlay_notes"]:
            st.warning(_on)
        _pb = reg["playbook"]
        if _pb:
            st.markdown(f"**Fits this regime:** {_pb['fits']}")
        if gbest:
            _ft, _fl = RG.fit(gbest["side"], reg)
            (st.success if _fl == "ok" else st.error if _fl == "bad" else st.warning)(f"Greeks {gbest['side']} alert vs regime: {_ft}")
        with st.expander("Why this regime? (scorecard and what big institutions do)"):
            st.dataframe(pd.DataFrame(reg["rows"]), hide_index=True, width="stretch")
            if _pb:
                st.markdown(f"**How to handle it:** {_pb['how']}")
                st.markdown(f"**What big institutions do:** {_pb['big']}")
                st.markdown(f"**Avoid:** {_pb['avoid']}")
            st.caption("This is a reading of TODAY from live data, not a prediction. It is shown and logged beside every alert so that after "
                       "10 or more trading days we can check whether the alerts did better in some regimes. It does not block any alert. "
                       "Paper trade first, with a stop loss. You place the orders yourself.")
    _ms = S.get("mv_sum")
    if _ms:
        st.markdown("".join(f'<span class="mdchip {k_}">{txt_}</span>' for txt_, k_ in _ms), unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(name, f"{spot:,.1f}")
    c2.metric("PCR", f"{summ['pcr']:.2f}")
    c3.metric("OI support / resistance", f"{summ['support']:.0f} / {summ['resistance']:.0f}")
    c4.metric("Max pain", f"{summ['max_pain']:.0f}")
    sell_up = sorted([z for z in zones if z["kind"] == "SELL" and z["high"] >= spot], key=lambda z: z["low"])
    buy_dn = sorted([z for z in zones if z["kind"] == "BUY" and z["low"] <= spot], key=lambda z: -z["high"])
    nz = []
    if sell_up:
        nz.append(f"Nearest seller zone above: {sell_up[0]['low']:.0f}-{sell_up[0]['high']:.0f} ({sell_up[0]['source']})")
    if buy_dn:
        nz.append(f"Nearest buyer zone below: {buy_dn[0]['low']:.0f}-{buy_dn[0]['high']:.0f} ({buy_dn[0]['source']})")
    if nz:
        st.caption(" | ".join(nz))

    # ---------- build-up signal card ----------
    if new_alert:
        st.toast("New Greeks alert" if ONLY_GREEKS else f"{bsig['action']} {name} {bsig['strike']:.0f}", icon="🔔")
        import streamlit.components.v1 as components
        components.html("<script>try{const c=new (window.AudioContext||window.webkitAudioContext)();"
                        "const o=c.createOscillator();o.connect(c.destination);o.frequency.value=880;"
                        "o.start();setTimeout(()=>o.stop(),700);}catch(e){}</script>", height=0)
    try:
        _gcr, _ = fetch_global_calendar()
        _soon = [r_ for r_ in _gcr if r_["impact"] == "High" and r_["country"] in ("USD", "INR")
                 and 0 <= (r_["when"] - t).total_seconds() <= 4 * 3600]
        if _soon:
            st.warning("Event risk soon (IST): " + "; ".join(f"{r_['when'].strftime('%H:%M')} {r_['country']} {r_['title']}" for r_ in _soon[:4]))
    except Exception:
        pass
    # futures market signal (price + OI), heavyweight confirmation and data freshness - from the scanner blueprint PDF
    try:
        _dp = fut_px_chg / b["fut_px"] * 100 if b["fut_px"] else 0.0
        _doi = fut_oi_chg / b["fut_oi"] * 100 if b["fut_oi"] else 0.0
        _fs = E.classify(_dp, _doi, 0.03, 0.1)
        st.caption(f"Futures market signal (live estimate, not FII): **{E.STATE_NAME[_fs]}** (price {_dp:+.2f}%, OI {_doi:+.2f}% since {b['at']}). "
                   f"Participant (FII) positions are end-of-day only, see Market view.")
    except Exception:
        pass
    try:
        if SL.enabled():
            _me = [e_ for e_ in SL.read_my_events() if e_["date"] in (t.strftime("%Y-%m-%d"), (t + dt.timedelta(days=1)).strftime("%Y-%m-%d"))]
            if _me:
                st.warning("Your events: " + "; ".join(f"{'today' if e_['date'] == t.strftime('%Y-%m-%d') else 'tomorrow'} {e_['time']} {e_['title']} ({e_['impact']})" for e_ in _me))
    except Exception:
        pass
    try:
        _evr, _ = fetch_events(FNO_NAMES)
        _hv = [r_ for r_ in _evr if r_["symbol"] in (BANKNIFTY_ALL if name == "BANKNIFTY" else NIFTY_ALL if name in ("NIFTY", "SENSEX") else HEAVY.get(name, [])) and r_["category"] == "Results"
               and r_["date"] <= t.date() + dt.timedelta(days=1)]
        if _hv:
            st.warning(f"Results for {name} heavyweights: " + ", ".join(
                f"{r_['symbol']} ({'today' if r_['date'] == t.date() else 'tomorrow'})" for r_ in _hv) + ". Index can gap or whip around the result.")
    except Exception:
        pass
    _hc = heavy_confirm(kite, name)
    if _hc:
        _up, _dn, _fl, _rows = _hc
        _agree = _up if fut_px_chg >= 0 else _dn
        _tot = len(_rows)
        st.caption(f"Heavyweights ({name}): {_up} up / {_dn} down of {_tot} - "
                   + ", ".join(f"{s_} {p_:+.1f}%" for s_, p_ in _rows)
                   + (" | confirm the futures move" if _agree >= _tot * 0.6 else " | do NOT clearly confirm the futures move (caution)"))
    try:
        _ts = fq.get("timestamp") or fq.get("last_trade_time")
        if _ts is not None and market_open:
            _age = (t.replace(tzinfo=None) - _ts.replace(tzinfo=None)).total_seconds()
            if _age > 180:
                st.warning(f"DATA DELAYED: futures quote is {_age / 60:.0f} min old. Do not trust signals until it refreshes.")
    except Exception:
        pass
    ce_s, pe_s = bsig["ce"], bsig["pe"]
    st.caption(f"Build-up ({rule}, lookback {lookback} min{'' if ref_full or ref is None else ', short history so far'}): "
               f"CE = {E.STATE_NAME[ce_s['state']]} | PE = {E.STATE_NAME[pe_s['state']]}")
    if ONLY_GREEKS:
        st.caption("Build-up signal is switched off: only the Greeks scanner gives entries.")
    elif bsig["side"] and bu_confirmed:
        (st.success if bsig["side"] == "CE" else st.error)(
            f"**BUILD-UP SIGNAL: {bsig['action']} - {name} {bsig['strike']:.0f} {bsig['side']} ({expiry})**")
        o, ix = bsig["opt"], bsig["idx"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Entry (premium)", f"{o['entry']:.1f}")
        m2.metric("Stop loss", f"{o['sl']:.1f}")
        m3.metric("Target 1", f"{o['t1']:.1f}")
        m4.metric("Target 2", f"{o['t2']:.1f}")
        st.write(f"Index: entry {ix['entry']:.0f}, SL {ix['sl']:.0f}, T1 {ix['t1']:.0f}, T2 {ix['t2']:.0f}. "
                 f"Pattern strongest at strike {bsig['pattern_strike']:.0f}.")
        for line in bsig["exits"]:
            st.write("- " + line)
        zw = E.zone_warning(bsig["side"], bsig["idx"], zones)
        if zw:
            st.warning(zw)
    elif bsig["side"]:
        st.info(f"Pattern forming for {bsig['action']} - waiting for confirmation ({c_n}/{confirm_n}).")
    else:
        st.warning(f"No build-up signal - {bsig['reason']}")
    if fired:
        with st.expander(f"Today's build-up alerts ({len([f for f in fired if f['key'][0] == t.strftime('%Y-%m-%d')])})"):
            st.dataframe(pd.DataFrame([{k: v for k, v in f.items() if k != "key"} for f in fired[::-1]]),
                         hide_index=True, width="stretch")

    if SL.enabled():
        with st.expander("All past alerts (Google Sheet)"):
            past = SL.read_alerts()
            if past:
                st.dataframe(pd.DataFrame(past).iloc[::-1], hide_index=True, width="stretch")
            else:
                st.write("No alerts logged yet (or the sheet could not be read).")
    else:
        st.caption("Google Sheet logging is off (add SHEET_ID and gcp_service_account to Secrets to turn it on).")

    # ---------- Greeks scanner card ----------
    if gres:
        st.subheader("Greeks scanner")
        with st.expander("AI judge: test and today's verdicts"):
            _kk = st.secrets.get("GEMINI_API_KEY", "")
            st.caption("Key found in Secrets: " + ("yes" if _kk else "NO - add GEMINI_API_KEY and reboot"))
            if st.button("Test AI judge now (dummy data)", key="judge_test"):
                try:
                    import judge as _JT
                    _r = _JT.judge(_kk, dict(index="TEST", side="CE", score="8/10", note="connection test, not a real trade"))
                    if _r[0]:
                        st.success(f"Working: {_r[0]} {_r[1]}% - {_r[2]}")
                    else:
                        st.error("Failed: " + str(_r[4]))
                except Exception as _te:
                    st.error("judge.py problem: " + str(_te)[:200])
            _tj = [(k_[1], k_[2], k_[3], v_) for k_, v_ in S.get("judge", {}).items() if k_[0] == today]
            if _tj:
                for _n, _sd, _st, _v in _tj:
                    st.write(f"- {_n} {_st:.0f} {_sd}: " + (f"**{_v[0]}** {_v[1]}% - {_v[2]} (risk: {_v[3]})" if _v[0] else f"no verdict ({_v[4]})"))
            else:
                st.caption("No verdicts since the last app restart today.")
        gc1, gc2 = st.columns(2)
        for col, sd in ((gc1, "CE"), (gc2, "PE")):
            r = gres[sd]
            col.metric(f"{sd} {r['strike']:.0f}", f"{r['score']}/{r['max']}", r["grade"], delta_color="off")
        if ind_idx.get("adx", float("nan")) == ind_idx.get("adx", float("nan")):
            st.caption(f"{name} 5-min: RSI {ind_idx['rsi']:.0f} | ADX {ind_idx['adx']:.0f} (+DI {ind_idx['pdi']:.0f} / -DI {ind_idx['mdi']:.0f})"
                       f" | ATR {ind_idx['atr']:.1f} pts. Stop loss -25%, T1 +25%, T2 +45% of the option premium (original Greeks plan).")
        if vix_v == vix_v:
            st.caption(f"India VIX {vix_v:.2f}" + (f" ({vix_c:+.1f}% today)" if vix_c == vix_c else "")
                       + (" | " + vix_w if vix_w else " | normal range"))
        if dup_blocked:
            st.info("Repeat signal: same side already alerted in the last 60 minutes, so it is not logged again (same move, not a new setup).")
        if rsi_stop:
            st.warning("No alert: " + rsi_stop + ". Chasing an overbought/oversold move has been losing in paper trades.")
        if gbest:
            L, side = gbest["levels"], gbest["side"]
            (st.success if side == "CE" else st.error)(
                f"**GREEKS ENTRY - BUY {side}** {name} {gbest['strike']:.0f} {side} ({expiry}) - score {gbest['score']}/{gbest['max']}")
            a, b_, c_ = st.columns(3)
            a.metric("Entry / premium SL", f"{L['entry']:.1f} / {L['sl_premium']:.1f}")
            b_.metric("T1 / T2", f"{L['t1']:.1f} / {L['t2']:.1f}")
            c_.metric("Delta", f"{L['delta']:.2f}")
            _jx = S.get("judge", {}).get((today, name, side, float(gbest["strike"]), "Greeks"))
            if _jx and _jx[0]:
                (st.success if _jx[0] == "TAKE" else st.warning)(
                    f"AI judge (shadow, does not block): **{_jx[0]}** {_jx[1]}% - {_jx[2]}" + (f" | Risk: {_jx[3]}" if _jx[3] else ""))
            elif _jx and _jx[4] and _jx[4] != "no key":
                st.caption("AI judge could not answer: " + _jx[4])
            _run = [k_ for k_ in S.get("trail_live", {}) if k_[0] == today and k_[2] == name and f"BUY {side}" == k_[3]]
            if _run:
                _tl = S.get("trail_lvl", {}).get(name)
                st.info(f"**Plan B (paper):** an earlier {name} {side} trade is still running, so this alert is NOT a new trade in plan B. "
                        f"Keep that trade; exit it when a 5-min index candle closes " + ("below" if side == "CE" else "above") +
                        " the previous candle's " + ("low" if side == "CE" else "high") +
                        (f" (last completed candle {_tl[2]}: low {_tl[0]:.0f}, high {_tl[1]:.0f})" if _tl else "") + ".")
            for line in E.greeks_exit_rules(gbest):
                st.write("- " + line)
            _sz = size_cols(name, expiry, L["entry"], L["sl_premium"])
            if _sz["lots"] != "":
                st.info(f"**Paper size:** {_sz['lots']} lot(s) x {_sz['lot_size']} = qty {_sz['qty']} | amount Rs {_sz['cost']:,} "
                        f"| loss if stop hits about Rs {_sz['risk_amt']:,} (capital Rs {cap_amt:,}, risk {risk_pct}%)"
                        + (f" | {_sz['note']}" if _sz["note"] else ""))
            _cx = []
            if ctx_g.get("ext_vwap") is not None:
                _cx.append(f"{ctx_g['ext_vwap']:+.1f} ATR from VWAP, {ctx_g['ext_open']:+.1f} ATR from day open")
            if ctx_g.get("brk_age") is not None:
                _cx.append("breakout on the last candle" if ctx_g["brk_age"] == 0 else f"breakout {ctx_g['brk_age']} candles ago ({ctx_g['brk_age'] * 5} min)")
            if _cx:
                st.caption("Move so far: " + " | ".join(_cx) + " (bigger numbers = more of the move is already done; logged for study, not blocking)")
            if hv_txt:
                (st.caption if "AGAINST" not in hv_txt else st.warning)("Heavyweights (weighted): " + hv_txt)
            _w = "; ".join(x for x in (E.ind_warnings(side, ind_idx), vix_w) if x)
            if _w:
                st.warning("Heads-up (does not block the entry): " + _w)
            st.caption("Estimate only. You place the order yourself; keep the stop loss.")
        else:
            for sd in ("CE", "PE"):                # WATCH: Greeks already strong, only the price trigger is missing
                _rw = gres[sd]
                if (_rw["score"] >= SCORE_NEED(g_mode) and not _rw.get("conflict") and not _rw["direction_ok"]
                        and E.heavy_agrees(sd, E.heavy_bias((heavy_confirm(kite, name) or (0, 0, 0, []))[3], E.HEAVY_W.get(name))) is not False):
                    st.info(f"**WATCH {sd}** {name} {_rw['strike']:.0f}: Greeks score {_rw['score']}/{_rw['max']} is ready, "
                            "waiting only for trend / VWAP / EMA / breakout to agree. Not an entry yet.")
            why = []
            for sd in ("CE", "PE"):
                r = gres[sd]
                if r.get("conflict"):
                    why.append(f"{sd}: {r['conflict']}")
                elif r["score"] >= SCORE_NEED(g_mode) and not r["direction_ok"]:
                    why.append(f"{sd}: score is enough but trend/VWAP/EMA/breakout do not all agree")
                elif r["score"] >= SCORE_NEED(g_mode) and not r["spread_ok"]:
                    why.append(f"{sd}: bid-ask spread is above 3%")
            st.warning("**No Greeks entry** - " + ("; ".join(why) if why else
                       f"needs a score of {SCORE_NEED(g_mode)}+ with trend, VWAP, EMA and a candle-close breakout in the same direction"
                       + ("" if in_window else " (and outside the 9:20-15:15 entry window)")))
        if orb is not None:
            st.markdown("---")
            st.markdown("**Second strategy (paper only): Opening Range Breakout + retest**")
            if orb.get("ok") and orb.get("levels"):
                _L, _o = orb["levels"], orb
                (st.success if _o["side"] == "CE" else st.error)(
                    f"**ORB PAPER SIGNAL - BUY {_o['side']}** {name} {_o['strike']:.0f} ({expiry}) - range {_o['orl']:.0f}-{_o['orh']:.0f}, "
                    f"breakout {_o['brk_time']}, retest {_o['retest_time']}"
                    + (f" (logged {_o['logged_at']})" if _o.get("logged_at") else (" - logged now" if orb_new else "")))
                _c1, _c2, _c3 = st.columns(3)
                _c1.metric("Entry / premium SL", f"{_L['entry']:.1f} / {_L['sl']:.1f}")
                _c2.metric("T1 (1R) / T2 (2R)", f"{_L['t1']:.1f} / {_L['t2']:.1f}")
                _c3.metric("Index stop", f"{_o['sl_idx']:.0f}")
                st.caption(f"Exit if the index closes a 5-min candle beyond {_o['sl_idx']:.0f}. Book half at T1 and move the stop to entry. "
                           f"Paper only, silent (no sound). Max {E.ORB_MAX_PER_DAY} per day, entries 9:30-11:30."
                           + (f" Heavyweights: {_o['heavy']}." if _o.get("heavy") else ""))
            else:
                st.caption("No ORB setup now: " + (orb_msg or orb.get("reason") or "waiting")
                           + (f" (opening range {orb['orl']:.0f}-{orb['orh']:.0f})" if orb.get("orh") else ""))
            if orb.get("ok") and orb_msg:
                st.caption(orb_msg)
        if vec is not None:
            st.markdown("---")
            st.markdown("**Third strategy (paper only): VWAP / EMA order + volume + cumulative delta**")
            if vec.get("ok") and vec.get("levels"):
                _L, _o = vec["levels"], vec
                (st.success if _o["side"] == "CE" else st.error)(
                    f"**VEC PAPER SIGNAL - BUY {_o['side']}** {name} {_o['strike']:.0f} ({expiry}) - candle {_o['candle']}"
                    + (f" (logged {_o['logged_at']})" if _o.get("logged_at") else (" - logged now" if vec_new else "")))
                _c1, _c2, _c3 = st.columns(3)
                _c1.metric("Entry / premium SL (1R)", f"{_L['entry']:.1f} / {_L['sl']:.1f}")
                _c2.metric("T1 / T2 / T3 (1R/2R/3R)", f"{_L['t1']:.1f} / {_L['t2']:.1f} / {_L['t3']:.1f}")
                _c3.metric("Index SL / R", f"{_o['sl_idx']:.0f} / {_o['risk_idx']:.0f} pts")
                st.caption(f"EMA9 {_o['ema9']:.0f}, EMA21 {_o['ema21']:.0f}, VWAP {_o['vwap']:.0f}; previous candle volume {_o['vol_ratio']:.1f}x; "
                           f"cumulative delta {_o['cdelta']:,.0f} (estimated from candles). R = the signal candle's 5-min range. Paper only, silent. "
                           f"Max {E.VEC_MAX_PER_DAY} per day.")
            else:
                st.caption("No VEC setup now: " + (vec_msg or vec.get("reason") or "waiting"))
            if vec.get("ok") and vec_msg:
                st.caption(vec_msg)
        if fibr is not None:
            st.markdown("---")
            st.markdown("**Fourth strategy (paper only): Fibonacci Mirror (Bank Nifty, 5-min setup + 1-min entry)**")
            if "CE" in fibr or "PE" in fibr:
                st.caption(f"Strike locked for today: {fibr.get('CE', fibr.get('PE'))['strike']:.0f} (ATM when the first red index candle was seen).")
                for _fsd in ("CE", "PE"):
                    _f = fibr.get(_fsd)
                    if not _f:
                        continue
                    _en = _f.get("entry")
                    if _f.get("ok") and _en and _en.get("ok"):
                        (st.success if _fsd == "CE" else st.error)(
                            f"**FIB PAPER SIGNAL - BUY {_fsd}** {name} {_f['strike']:.0f} - entry {_en['entry']:.1f} (1-min close {_en['candle']}), "
                            f"stop = fib 0.50 {_en['sl']:.1f} (exit on a 5-min CLOSE below it), T1/T2/T3 {_en['t1']:.1f} / {_en['t2']:.1f} / {_en['t3']:.1f}"
                            + (f" (logged {_f['logged_at']})" if _f.get("logged_at") else (" - logged now" if _f.get("new") else "")))
                    elif _f.get("ok"):
                        st.info(f"{_fsd}: 5-min setup confirmed (setup {_f['setup_time']}). " + (_en.get("reason", "") if _en else ""))
                    else:
                        st.caption(f"{_fsd}: " + (_f.get("reason") or "waiting"))
                    if _f.get("checks"):
                        st.caption(" | ".join(("OK " if c_[1] else "NO ") + c_[0] for c_ in _f["checks"]))
            else:
                st.caption("No Fibonacci setup now: " + fibr.get("reason", "waiting"))
        with st.expander("Greeks checklists (CE and PE)"):
            for sd in ("CE", "PE"):
                r = gres[sd]
                st.write(f"**{sd} {r['strike']:.0f}** - {r['score']}/{r['max']} ({g_mode}), option price {r['ltp']:.1f}"
                         + (f", bid-ask spread {r['spread']:.1f}%" if r["spread"] is not None else ""))
                gdf = pd.DataFrame(r["items"])
                gdf["ok"] = gdf["ok"].map({True: "YES", False: "NO", None: "n/a"})
                st.dataframe(gdf, hide_index=True, width="stretch")

    _nm = NM.get(name)
    if _nm and _nm["scans"] > 0:
        with st.expander(f"Why no alert? Today's scans for {name} ({_nm['scans']} checks)"):
            st.write(f"Best CE score today: **{_nm['ce_max']}/10** (at {_nm['ce_t'] or '-'}) | best PE score: **{_nm['pe_max']}/10** (at {_nm['pe_t'] or '-'})")
            if _nm["ge8"]:
                st.write(f"Score reached 8+ but entry was blocked **{_nm['ge8']}** time(s): "
                         + ", ".join(f"{k} x{v}" for k, v in sorted(_nm["why"].items(), key=lambda x: -x[1])))
            else:
                st.write("Score never reached 8, so there was simply no setup (not a blocked alert).")
            st.caption("Kept in memory while the app runs: a reboot or a closed page resets it. Only counts checks done while this page was open.")

    if not ONLY_GREEKS:
        # ---------- signal card ----------
        if sig["action"] == "NO TRADE":
            WHY = {"Market open": "Market is closed",
                   "Entry window (9:20-15:15 IST)": "outside the 9:20-15:15 IST entry window",
                   "Trend is one-sided": "5-min trend is sideways",
                   "OI agrees with trend": "OI does not agree with the trend",
                   "Global cues not against": "global cues are against the trend"}
            fails = [WHY.get(c["check"], c["check"]) for c in sig["checks"] if not c["ok"]]
            st.warning("**NO TRADE** - " + ("; ".join(fails) if fails else sig["reason"]))
        else:
            L = sig["levels"]
            side, mult = sig["side"], (0 if strike_pref == "ATM" else 1)
            k = atm + (mult * cfg["step"] if side == "CE" else -mult * cfg["step"])
            k = min(chain.index, key=lambda x: abs(x - k))
            ltp_o, dlt = chain.loc[k, f"{side.lower()}_ltp"], chain.loc[k, f"{side.lower()}_delta"]
            ol = E.option_levels(sig, ltp_o, dlt)
            (st.success if side == "CE" else st.error)(f"**{sig['action']}** - {name} {k:.0f} {side} ({expiry})")
            a, b_, c_ = st.columns(3)
            a.metric("Index entry / SL", f"{L['entry']:.0f} / {L['sl']:.0f}")
            b_.metric("Index T1 / T2", f"{L['t1']:.0f} / {L['t2']:.0f}")
            c_.metric("Option premium now", f"{ltp_o:.1f}", f"delta {dlt:.2f}")
            _al = dict(entry=float(ltp_o), delta=abs(float(dlt)) if dlt == dlt else 0.5)
            if E.apply_atr_levels(_al, ind_idx.get("atr", float("nan"))):
                st.write(f"Option levels (ATR based): SL **{_al['sl_premium']:.1f}** ({-_al['risk_pct']:.0f}%), T1 **{_al['t1']:.1f}**, "
                         f"T2 **{_al['t2']:.1f}**. Signal is void if index closes a 5-min candle beyond the SL level. You place the order yourself.")
            else:
                st.write(f"Approx. option levels (delta based): SL **{ol['sl']:.1f}**, T1 **{ol['t1']:.1f}**, T2 **{ol['t2']:.1f}**. "
                         "Signal is void if index closes a 5-min candle beyond the SL level. You place the order yourself.")
            _w = E.ind_warnings(side, ind_idx)
            if _w:
                st.error("Caution: " + _w + ". This card is a technical signal, not a Greeks entry.")
            try:
                _gs = gres[side]
                if not _gs.get("entry_ok"):
                    st.warning(f"Greeks scanner says WAIT: {side} {_gs['score']}/{_gs['max']} ({_gs.get('grade', '')}). "
                               "Paper trade only when the Greeks scanner gives an entry.")
                else:
                    st.success(f"Greeks scanner agrees: {side} {_gs['score']}/{_gs['max']}.")
            except Exception:
                pass

        with st.expander("Why? (checklist)", expanded=sig["action"] == "NO TRADE"):
            chk = pd.DataFrame(sig["checks"])
            chk["ok"] = chk["ok"].map({True: "YES", False: "NO"})
            st.dataframe(chk, hide_index=True, width="stretch")
            st.write(f"OI score {oscore:+.1f}: " + "; ".join(onotes))
            st.write(f"Global score {gscore:+.2f} (Gift Nifty {'included' if gift else 'not included'})")

# ---------- outcome tracker: replay each alert's option candles and write WIN / LOSS back to the Sheet ----------
trk_live = S.setdefault("trk_live", {})
if SL.enabled() and (S.get("trk_at") is None or (t - S["trk_at"]).total_seconds() >= 60):
    S["trk_at"] = t
    try:
        def _fetch(r, at):
            side = "CE" if "CE" in str(r.get("action")) else "PE"
            m = inst[(inst.name == r.get("index")) & (inst.expiry.astype(str) == str(r.get("expiry")))
                     & (inst.strike == float(r.get("strike"))) & (inst.instrument_type == side)]
            if m.empty:
                return None
            frm = dt.datetime.combine(at.date(), dt.time(9, 15))
            d = kite.historical_data(int(m.iloc[0].instrument_token), frm, t.replace(tzinfo=None), "5minute")
            df = pd.DataFrame(d)
            if df.empty:
                return None
            ix = pd.to_datetime(df["date"])
            if ix.dt.tz is not None:
                ix = ix.dt.tz_convert(IST).dt.tz_localize(None)
            df.index = ix
            return df[["high", "low", "close"]]
        _oc = {}

        def _fetch_c(r, at):                               # one Kite call per option per minute, shared by plan A and plan B
            k_ = (str(r.get("index")), str(r.get("expiry")), str(r.get("strike")), str(r.get("action")), at.date())
            if k_ not in _oc:
                _oc[k_] = _fetch(r, at)
            return _oc[k_]
        ups, live_now = E.track_rows(SL.read_alerts() if LEGACY_ALERTS else [], _fetch_c, t.replace(tzinfo=None), slip_pct=slip_pct)
        trk_live.clear()
        trk_live.update(live_now)
        if ups:
            for row_no, ev in ups:
                SL.update_outcome(row_no, ev)
            SL.read_alerts.clear()
        # ----- plan B (paper): one trade per run, trailing stop on the index 5-min candles -----
        _ic = {}
        _lvl = S.setdefault("trail_lvl", {})

        def _fetch_idx(nm, at):
            k_ = (nm, at.date())
            if k_ not in _ic:
                sp_ = UND[nm]["spot"]
                tok_ = int(kite.quote([sp_])[sp_]["instrument_token"])
                d_ = pd.DataFrame(kite.historical_data(tok_, dt.datetime.combine(at.date(), dt.time(9, 15)),
                                                       dt.datetime.combine(at.date(), dt.time(15, 30)), "5minute"))
                if d_.empty:
                    _ic[k_] = None
                else:
                    ix_ = pd.to_datetime(d_["date"])
                    if ix_.dt.tz is not None:
                        ix_ = ix_.dt.tz_convert(IST).dt.tz_localize(None)
                    d_.index = ix_
                    _ic[k_] = d_[["high", "low", "close"]]
                    if at.date() == t.date():                 # last COMPLETED candle = the current trailing level
                        done_ = _ic[k_][_ic[k_].index + pd.Timedelta(minutes=5) <= t.replace(tzinfo=None)]
                        if len(done_):
                            _lvl[nm] = (float(done_["low"].iloc[-1]), float(done_["high"].iloc[-1]), done_.index[-1].strftime("%H:%M"))
            return _ic[k_]
        tups, tlive = E.trail_rows(SL.read_alerts() if LEGACY_ALERTS else [], _fetch_c, _fetch_idx, t.replace(tzinfo=None), slip_pct=slip_pct)
        S["trail_live"] = tlive
        if tups:
            for row_no, ev in tups:
                SL.update_trail(row_no, ev)
            SL.read_alerts.clear()
        # ----- AI Hub paper trades: same replay and cost model, written to the Hub_journal tab -----
        hups, _hlive = E.track_rows(SL.read_hub(), _fetch_c, t.replace(tzinfo=None), slip_pct=slip_pct)
        if hups:
            for row_no, ev in hups:
                SL.update_hub_outcome(row_no, ev)
            SL.read_hub.clear()
    except Exception as e:
        st.caption(f"Outcome tracker: {type(e).__name__}: {str(e)[:120]}")

# ---------- stock scanner: momentum + clear direction, then option pick, liquidity check, alert ----------
STK = S.setdefault("stk", dict(rows=[], at=None, alerts=[], new=False))
STK["new"] = False
if stock_scan and not ONLY_GREEKS and (STK["at"] is None or (t - STK["at"]).total_seconds() >= 120) and (market_open or not STK["rows"]):
    STK["at"] = t
    rows_ = []
    futs_ = inst[(inst.instrument_type == "FUT") & (inst.expiry >= t.date()) & (inst.exchange == "NFO")]
    try:                                                   # spot previous closes (true day-change reference)
        _sq = kite.quote([f"NSE:{s_}" for s_ in K.STOCKS.values()])
        spot_prev_ = {k_[4:]: v_.get("ohlc", {}).get("close") for k_, v_ in _sq.items()}
        spot_last_ = {k_[4:]: v_.get("last_price") for k_, v_ in _sq.items()}
    except Exception:
        spot_prev_, spot_last_ = {}, {}
    _ev_rows, _ = fetch_events(FNO_NAMES)
    _res_soon = {r_["symbol"]: r_["date"] for r_ in _ev_rows
                 if r_["category"] == "Results" and r_["date"] <= t.date() + dt.timedelta(days=1)}
    _fno = set(futs_.name)
    for disp, sym in [(d_, s_) for d_, s_ in K.STOCKS.items() if s_ in _fno]:
        row_ = dict(stock=disp, symbol=sym, direction="", clear="no", last=np.nan, day_pct=np.nan, state="-",
                    vol_x=np.nan, score=0, note="", checks=[], rsi=np.nan, adx=np.nan, atr_pct=np.nan)
        try:
            fr_ = futs_[futs_.name == sym].sort_values("expiry")
            if fr_.empty:
                row_["note"] = "no futures contract (not in F&O?)"
                rows_.append(row_)
                continue
            fr_ = fr_.iloc[0]
            _time.sleep(0.34)                                  # Kite allows about 3 history calls per second
            sdf = stock_candles(kite, int(fr_.instrument_token))
            _rtag = (f"RESULTS {'today' if _res_soon[sym] == t.date() else 'tomorrow'}: gap/volatility risk. " if sym in _res_soon else "")
            a_ = K.analyze_stock(sdf, prev_close=spot_prev_.get(sym), spot_last=spot_last_.get(sym))
            row_.update(direction={"BULL": "Bullish", "BEAR": "Bearish"}.get(a_["direction"], "none"), last=a_["last"],
                        day_pct=a_["day_pct"], state=K.OI_NAMES.get(a_["state"], "-"), vol_x=a_["vol_ratio"],
                        score=a_["score"], note=_rtag + a_["why"], checks=a_["checks"],
                        rsi=a_["ind"].get("rsi", np.nan), adx=a_["ind"].get("adx", np.nan), atr_pct=a_["ind"].get("atr_pct", np.nan))
            if a_["clear"] and in_window and t.time() >= dt.time(9, 30):
                row_["clear"] = "YES"
                exps_ = sorted(e for e in inst[(inst.name == sym) & inst.instrument_type.isin(["CE", "PE"])].expiry.unique()
                               if e >= t.date())
                ex_ = exps_[0]
                ks_ = inst[(inst.name == sym) & (inst.expiry == ex_) & (inst.instrument_type == "CE")].strike
                step_ = K.pick_step(ks_, a_["last"])
                ch_, _ = build_chain(kite, inst, sym, ex_, a_["last"], step_, 3)
                T_ = max((dt.datetime.combine(ex_, dt.time(15, 30), tzinfo=IST) - t).total_seconds() / (365 * 86400), 1e-6)
                ch_ = E.add_greeks(ch_, a_["last"], T_)
                atm_ = min(ch_.index, key=lambda k_: abs(k_ - a_["last"]))
                aiv_ = float(np.nanmean([ch_.at[atm_, "ce_iv"], ch_.at[atm_, "pe_iv"]]))
                bull_ = a_["direction"] == "BULL"
                gr_, gb_ = E.greeks_scan(ch_, atm_, step_, a_["last"], a_["trend"], a_["vwap"], aiv_, None, a_["vol_ratio"],
                                         {"CE": bull_, "PE": not bull_}, ex_ == t.date(), itm=False, live=True,
                                         closed=True, mode=g_mode)
                side_ = "CE" if bull_ else "PE"
                pick_ = gr_[side_]
                for _s2 in ("CE", "PE"):
                    E.apply_atr_levels(gr_[_s2]["levels"], a_["ind"].get("atr", float("nan")))
                ind_ = a_["ind"]
                warn_ = E.ind_warnings(side_, ind_)
                lq_ok, lq_txt = K.option_liquidity(ch_, pick_["strike"], side_)
                row_["note"] = _rtag + f"{side_} {pick_['strike']:.0f}: score {pick_['score']}/{pick_['max']}; {lq_txt}"
                if gb_ and gb_["side"] == side_ and E.rsi_blocked(side_, ind_):
                    row_["note"] += f"; blocked: RSI {ind_.get('rsi', 0):.0f} extreme"
                    gb_ = None
                if gb_ and gb_["side"] == side_ and lq_ok:
                    row_["clear"] = "ALERT"
                    gk_ = (today, sym, side_, float(pick_["strike"]), "Stock")
                    if not any(f["key"] == gk_ for f in fired) and not E.recent_same_side(fired, sym, side_, t, 60):
                        L_ = pick_["levels"]
                        sz_ = size_cols(sym, ex_, L_["entry"], L_["sl_premium"])
                        fired.append(dict(key=gk_, time=t.strftime("%H:%M:%S"), index=sym, action=f"BUY {side_}",
                                          strike=pick_["strike"], entry=L_["entry"], sl=L_["sl_premium"], t1=L_["t1"], t2=L_["t2"]))
                        STK["alerts"].append(dict(time=t.strftime("%H:%M:%S"), stock=disp, action=f"BUY {side_}",
                                                  strike=pick_["strike"], expiry=str(ex_), entry=round(L_["entry"], 1),
                                                  sl=round(L_["sl_premium"], 1), t1=round(L_["t1"], 1), t2=round(L_["t2"], 1),
                                                  sl_pct=round((L_["sl_premium"] / L_["entry"] - 1) * 100, 0),
                                                  rsi=_r1(ind_.get("rsi")), adx=_r1(ind_.get("adx")), warn=warn_,
                                                  lots=sz_["lots"], qty=sz_["qty"], cost=sz_["cost"], risk_Rs=sz_["risk_amt"]))
                        STK["new"] = True
                        if SL.enabled():
                            ok_, err_ = SL.append_alert(dict(date=today, time=t.strftime("%H:%M:%S"), index=sym, expiry=str(ex_),
                                                             action=f"BUY {side_}", strike=pick_["strike"], source="Stock",
                                                             entry=round(L_["entry"], 1), sl=round(L_["sl_premium"], 1),
                                                             t1=round(L_["t1"], 1), t2=round(L_["t2"], 1),
                                                             adx=_r1(ind_.get("adx")), rsi=_r1(ind_.get("rsi")),
                                                             atr=_r1(ind_.get("atr")), note=warn_,
                                                             **{k_: v_ for k_, v_ in sz_.items() if k_ != "note"}))
                            if ok_:
                                SL.read_alerts.clear()
                elif not lq_ok:
                    row_["clear"] = "illiquid"
        except Exception as e_:
            row_["note"] = f"{type(e_).__name__}: {str(e_)[:80]}"
        rows_.append(row_)
    STK["rows"] = rows_
if STK["new"]:
    st.toast("Stock alert - see the Stocks tab", icon="🔔")

# ---------- tabs ----------
with t1:
    d = tr["df"]
    if d is not None and len(d) > 5:
        d = d.iloc[-150:]
        xs = list(d.index.strftime("%d %b %H:%M"))
        has_vol = fut_hist is not None and len(fut_hist) > 20
        fig = make_subplots(rows=2 if has_vol else 1, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                            row_heights=[0.74, 0.26] if has_vol else [1.0])
        fig.add_trace(go.Candlestick(x=xs, open=d.open, high=d.high, low=d.low, close=d.close, name=name), row=1, col=1)
        if "ema9" in d:
            fig.add_scatter(x=xs, y=d.ema9, name="EMA9", row=1, col=1)
            fig.add_scatter(x=xs, y=d.ema21, name="EMA21", row=1, col=1)
        if has_vol:
            vol = fut_hist["volume"].reindex(d.index).fillna(0)
            vavg = fut_hist["volume"].rolling(20).mean().reindex(d.index)
            vw = (E.vwap_daily(fut_hist) - basis).reindex(d.index)
            fig.add_scatter(x=xs, y=vw, name="VWAP", line=dict(color="#ffffff", dash="dot", width=1.5), row=1, col=1)
            fig.add_bar(x=xs, y=vol, name="Volume (futures)",
                        marker_color=np.where(d.close >= d.open, "#2e8b57", "#d9534f"), row=2, col=1)
            fig.add_scatter(x=xs, y=vavg, name="Vol avg 20", line=dict(color="#ffc107", width=1.5), row=2, col=1)
        lo, hi = float(d.low.min()), float(d.high.max())
        last = float(d.close.iloc[-1])
        shown = sorted([z for z in zones if abs((z["low"] + z["high"]) / 2 - last) / last < 0.012],
                       key=lambda z: abs((z["low"] + z["high"]) / 2 - last))[:6]
        for z in shown:
            sell = z["kind"] == "SELL"
            fig.add_hrect(y0=z["low"], y1=z["high"], row=1, col=1,
                          fillcolor="rgba(255,193,7,0.30)" if sell else "rgba(255,255,255,0.25)",
                          line=dict(color="#ffc107" if sell else "#ffffff", width=1),
                          annotation_text=("SELL " if sell else "BUY ") + f"{(z['low'] + z['high']) / 2:.0f}",
                          annotation_position="top right", annotation_font_size=10,
                          annotation_font_color="#ffc107" if sell else "#ffffff")
            lo, hi = min(lo, z["low"]), max(hi, z["high"])
        for lvl, txt, col in ((summ["resistance"], "R", "#d9534f"), (summ["support"], "S", "#2e8b57")):
            if lvl == lvl and abs(lvl - last) / last < 0.012:
                fig.add_hline(y=lvl, line_dash="dot", line_color=col, row=1, col=1,
                              annotation_text=f"{txt} {lvl:.0f}", annotation_position="bottom left",
                              annotation_font_size=10)
                lo, hi = min(lo, lvl), max(hi, lvl)
        pad = (hi - lo) * 0.04
        fig.update_yaxes(range=[lo - pad, hi + pad], row=1, col=1)
        fig.update_layout(template="plotly_dark", height=560 if has_vol else 460, bargap=0.1,
                          margin=dict(l=0, r=0, t=10, b=0),
                          legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="left", x=0))
        fig.update_xaxes(type="category", tickmode="array", tickvals=xs[::30], ticktext=xs[::30],
                         tickangle=-45, rangeslider_visible=False)
        st.plotly_chart(fig, width="stretch")
        st.caption("Gold boxes = seller (supply) zones, white boxes = buyer (demand) zones. Volume and VWAP are from the "
                   "futures contract, shifted to the index scale by the current basis. Zones are inferred from volume "
                   "spikes and OI walls; Kite does not reveal who is trading." if has_vol else
                   "Futures volume data not available, so volume, VWAP and volume-spike zones are hidden (OI zones still show).")
    st.write(f"5-min trend: **{tr['label']}**")
with t2:
    show = chain.reset_index().rename(columns={"strike": "STRIKE"})
    cols = ["ce_oi", "ce_chg", "ce_iv", "ce_delta", "ce_vega", "ce_ltp", "STRIKE",
            "pe_ltp", "pe_vega", "pe_delta", "pe_iv", "pe_chg", "pe_oi"]
    st.dataframe(show[cols].round(2), hide_index=True, width="stretch", height=520)
    st.caption("OI chg = change since the first snapshot today. IV/delta/vega computed here from futures price (approximate).")
with t3:
    fig = go.Figure()
    fig.add_bar(x=chain.index, y=chain.ce_oi, name="Call OI", marker_color="#d9534f")
    fig.add_bar(x=chain.index, y=chain.pe_oi, name="Put OI", marker_color="#2e8b57")
    fig.add_vline(x=spot, line_dash="dash")
    fig.update_layout(barmode="group", height=380, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, width="stretch")
with t4:
    st.dataframe(gdf, hide_index=True, width="stretch")
    st.caption("Daily change from Yahoo Finance (can lag). Yield change in basis points. Gift Nifty: automatic (sidebar).")

with t5:
    if len(bu_df):
        v = bu_df.copy()
        v["state"] = v["state"].map(E.STATE_NAME)
        v = v.rename(columns={"dp": "price chg %", "doi": "OI chg %", "d_oi": "OI chg"}).round(2)
        st.dataframe(v.sort_values(["side", "strike"]), hide_index=True, width="stretch", height=480)
        st.caption("Price and OI change compared with the snapshot taken about the lookback minutes ago (ATM +/- 3 strikes). "
                   "A change under 2% counts as no clear change. History resets if the server restarts.")
    else:
        st.info("Collecting snapshots - build-up needs at least a minute of history.")

with t6:
    if zones:
        rows = []
        for z in sorted(zones, key=lambda z: -(z["low"] + z["high"]) / 2):
            rows.append(dict(
                side="SELL (gold)" if z["kind"] == "SELL" else "BUY (white)",
                zone=f"{z['low']:.0f} - {z['high']:.0f}", source=z["source"],
                strength=(f"{z['strength']:.1f}x average volume" if z["source"] == "Volume spike" else f"OI {z['strength']:,.0f}"),
                when=(z["time"].strftime("%d %b %H:%M") if z["time"] is not None else "-")))
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    else:
        st.info("No zones found yet.")
    if vp:
        centers = vp["centers"] - basis
        fig = go.Figure(go.Bar(x=vp["prof"], y=centers, orientation="h", name="Volume",
                               marker_color=np.where(vp["hvn"], "#ffc107", "#6c757d")))
        for val, txt in ((vp["poc"], "POC"), (vp["vah"], "VAH"), (vp["val"], "VAL")):
            fig.add_hline(y=val - basis, line_dash="dot", line_color="#ffffff",
                          annotation_text=f"{txt} {val - basis:.0f}", annotation_position="top right",
                          annotation_font_size=10)
        fig.add_hline(y=spot, line_color="#00bcd4", annotation_text=f"Spot {spot:.0f}",
                      annotation_position="bottom right", annotation_font_size=10)
        fig.update_layout(template="plotly_dark", height=520, bargap=0.05, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis_title="Volume", yaxis_title="Price (index scale)")
        st.plotly_chart(fig, width="stretch")
        st.caption("Volume profile from roughly the last 4 sessions of futures 5-min candles (volume spread across each "
                   "candle's range, so it is an estimate). Gold bars = high-volume nodes. POC = price with the most volume; "
                   "VAH/VAL = range holding about 70% of volume.")
    else:
        st.info("Futures volume data not available.")

with t7:
    if not SL.enabled():
        st.info("Turn on Google Sheet logging first - the tracker reads and writes the Alerts sheet.")
    else:
        recs = SL.read_alerts()
        if not recs:
            st.write("No alerts yet. Every build-up alert and Greeks entry is followed here automatically.")
        else:
            tdf = pd.DataFrame(recs)
            for c_ in ("source", "outcome", "pnl_pct", "exit", "lots", "qty", "cost", "risk_amt", "pnl_amt", "charges", "slippage", "net_amt"):
                if c_ not in tdf.columns:
                    tdf[c_] = ""
            tdf["source"] = tdf["source"].replace("", "Build-up")
            for c_ in ("outcome", "pnl_pct", "exit", "pnl_amt", "charges", "slippage", "net_amt"):      # these hold text and numbers; keep them as generic objects
                tdf[c_] = tdf[c_].astype(object)
            for i_, r_ in tdf.iterrows():                    # show the running status of unfinished alerts
                if str(r_["outcome"]) in E.TRACK_RETRY:
                    lv = trk_live.get((str(r_["date"]), str(r_["time"]), str(r_["index"]), str(r_["action"]), str(r_["strike"])))
                    if lv:
                        tdf.at[i_, "outcome"], tdf.at[i_, "pnl_pct"], tdf.at[i_, "exit"] = lv["outcome"], lv["pnl_pct"], lv["exit"]
                        tdf.at[i_, "pnl_amt"] = E.pnl_amount(lv["pnl_pct"], r_["cost"])
                        for k_, v_ in E.trade_costs(r_["cost"], lv["pnl_pct"], 2, slip_pct).items():
                            if k_ != "gross_amt":
                                tdf.at[i_, {"charges": "charges", "slippage": "slippage", "net_amt": "net_amt"}[k_]] = v_
            pick = st.radio("Show", ["All", "Greeks"], horizontal=True)
            if pick != "All":
                tdf = tdf[tdf["source"] == pick]
            sm = E.tracker_summary(tdf.to_dict("records"))
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Finished", sm["n"])
            m2.metric("Win rate", f"{sm['win_rate']:.0f}%")
            m3.metric("Avg result", f"{sm['avg']:+.1f}%")
            m4.metric("Total (premium %)", f"{sm['total']:+.0f}%")
            if sm["total_amt"] or sm["total_net"]:
                n1, n2 = st.columns(2)
                n1.metric("Gross result (Rs)", f"Rs {sm['total_amt']:+,.0f}")
                n2.metric("NET after charges + slippage", f"Rs {sm['total_net']:+,.0f}",
                          f"{sm['total_net'] / cap_amt * 100:+.1f}% of Rs {cap_amt:,} capital")
            if sm["n"]:
                st.caption(f"Best {sm['best']:+.1f}% | Worst {sm['worst']:+.1f}% (percent of option premium, per trade)")
            show = ["date", "time", "index", "action", "strike", "source", "lots", "qty", "cost", "entry", "sl", "risk_amt",
                    "t1", "t2", "outcome", "pnl_pct", "pnl_amt", "charges", "slippage", "net_amt"]
            st.dataframe(paint(tdf[show].iloc[::-1], ("pnl_pct", "pnl_amt", "net_amt")), hide_index=True, width="stretch")
            if "trail_outcome" in tdf.columns:
                _g = tdf[(tdf["source"] == "Greeks") & (tdf["trail_outcome"].astype(str).str.len() > 0)
                         & ~tdf["trail_outcome"].astype(str).str.startswith("NO DATA")].copy()
                if len(_g):
                    with st.expander("Plan A (every alert) vs Plan B (one trade at a time + trailing stop), paper"):
                        _g["A_pct"] = pd.to_numeric(_g["pnl_pct"], errors="coerce")
                        _g["A_net"] = pd.to_numeric(_g["net_amt"], errors="coerce")
                        _g["B_pct"] = pd.to_numeric(_g["trail_pnl_pct"], errors="coerce")
                        _g["B_net"] = pd.to_numeric(_g["trail_net"], errors="coerce")
                        _g["B_taken"] = _g["B_pct"].notna()
                        _t = _g.groupby("date").agg(A_trades=("A_pct", "count"), A_net_Rs=("A_net", "sum"),
                                                    B_trades=("B_taken", "sum"), B_net_Rs=("B_net", "sum")).reset_index()
                        _t.loc[len(_t)] = ["TOTAL", _t["A_trades"].sum(), _t["A_net_Rs"].sum(), _t["B_trades"].sum(), _t["B_net_Rs"].sum()]
                        st.dataframe(_t, hide_index=True, width="stretch")
                        st.caption("Plan B takes the first alert, ignores repeat alerts on the same side while that trade is running, books half at T1 "
                                   "(+25%) with the stop at entry, then exits the rest when a 5-min INDEX candle closes beyond the previous candle's "
                                   "low (CE) / high (PE). Only days where plan B could be computed are shown (expired contracts have no candles). "
                                   "Few days = hints, not proof.")
            st.caption("How it is judged: option 5-min candles after the alert. SL touched = loss. T1 touched = half booked and the "
                       "stop moves to entry; the rest exits at T2, at entry, or at the day-end price. If SL and T1 are both inside one "
                       "candle it counts as SL. Percent is on the option premium, before charges and slippage. "
                       "'T1 hit, runner open' and 'OPEN' are still running and are not counted yet. "
                       "cost = amount invested (premium x quantity); risk_amt = loss in Rs if the stop hits; "
                       "pnl_amt = result in Rs (percent x cost, before costs); charges = Zerodha brokerage, STT, exchange fee, GST, stamp "
                       "duty; slippage = your sidebar % on both fills; net_amt = pnl_amt - charges - slippage. "
                       "Alerts logged before this update have no lot data.")

with t8:
    if not stock_scan:
        st.info("Turn on 'Stock scanner' in the sidebar.")
    else:
        st.caption("An alert needs ALL of: one-sided 5-min trend, price on the right side of VWAP, candle-close breakout, "
                   "volume surge, and futures build-up in the same direction - plus a liquid ATM option (spread 3% or less, "
                   "traded value 25 lakh or more) and the Greeks score. Alerts only after 9:30 and before 15:15 IST.")
        if STK["alerts"]:
            st.subheader("Stock alerts today")
            st.dataframe(paint(pd.DataFrame(STK["alerts"]).iloc[::-1]), hide_index=True, width="stretch")
        rr = pd.DataFrame(STK["rows"])
        if rr.empty:
            st.info("Scanning... (first scan takes about 10 seconds; it refreshes every 2 minutes)")
        else:
            rr["_o"] = rr["clear"].map({"ALERT": 0, "YES": 1, "illiquid": 2}).fillna(3)
            rr["_m"] = rr["day_pct"].abs().fillna(0)
            rr = rr.sort_values(["_o", "_m"], ascending=[True, False])
            v = rr[["stock", "clear", "direction", "day_pct", "last", "state", "vol_x", "score", "rsi", "adx", "atr_pct", "note"]].copy()
            v.columns = ["Stock", "Signal", "Direction", "Day %", "Price", "Futures OI", "Volume x", "Checks (of 7)",
                         "RSI", "ADX", "ATR %", "Note"]
            for c_ in ("Day %", "Price", "Volume x", "RSI", "ADX", "ATR %"):
                v[c_] = v[c_].round(2)
            st.dataframe(paint(v, ("Day %",)), hide_index=True, width="stretch")
            pk = st.selectbox("See the checklist for", list(rr["stock"]))
            ck = rr[rr["stock"] == pk].iloc[0]["checks"]
            if ck:
                cdf = pd.DataFrame(ck)[["check", "ok", "detail"]]
                cdf["ok"] = cdf["ok"].map({True: "YES", False: "NO"})
                st.dataframe(paint(cdf, yes_no=True), hide_index=True, width="stretch")
        if STK["at"] is not None:
            st.caption(f"Last scan {STK['at'].strftime('%H:%M:%S')} IST. Illiquid = direction was clear but the option is too thin to trade.")

with tmv:
    _kind = lambda x_: "mdg" if x_ > 0 else "mdr" if x_ < 0 else "mdn"
    chips = []
    # ---- 1. global / commodity / currency / bond mood ----
    st.subheader("Global mood for today")
    try:
        md_ = mood_data()
        mv = MV.mood_from_data(md_, gift)
        col_ = "#16a34a" if mv["label"] == "Positive" else "#dc2626" if mv["label"] == "Negative" else "#d97706"
        meaning = {"Positive": "Global cues lean POSITIVE: a steady-to-higher start is more likely.",
                   "Negative": "Global cues lean NEGATIVE: a weak start is more likely, be careful with CE buying.",
                   "Neutral / mixed": "Global cues are MIXED: no clear help from outside, rely on the live signals."}[mv["label"]]
        st.markdown(f'<div class="mdmood" style="background:{col_}">{mv["label"].upper()} ({mv["score"]:+.2f}) - {meaning}</div>',
                    unsafe_allow_html=True)
        st.markdown("".join(f'<span class="mdchip {_kind(v_ if abs(v_) >= 0.15 else 0)}">{g_} {v_:+.2f}</span>'
                            for g_, v_ in mv["groups"].items()), unsafe_allow_html=True)
        rows_m = pd.DataFrame(mv["rows"])
        up_ = rows_m[rows_m["Impact"] == "Positive"]
        dn_ = rows_m[rows_m["Impact"] == "Negative"]
        fmt_ = lambda r_: f"{r_['Market']} {r_['Change']:+.2f}{r_['Unit']}"
        if len(up_):
            st.markdown("**Supporting:** " + ", ".join(fmt_(r_) for _, r_ in up_.head(6).iterrows()))
        if len(dn_):
            st.markdown("**Against:** " + ", ".join(fmt_(r_) for _, r_ in dn_.head(6).iterrows()))
        _lim = {"Equities": 3.5, "Commodities": 6.0, "Currency": 1.5, "Bonds": 25.0, "Volatility": 40.0}
        odd_ = [f"{r_['Market']} {r_['Change']:+.2f}{r_['Unit']}" for _, r_ in rows_m.iterrows()
                if r_["Change"] == r_["Change"] and abs(r_["Change"]) > _lim.get(r_["Group"], 99)]
        if odd_:
            st.warning("Unusually large moves, please cross-check in another app before trusting them (a futures contract roll or "
                       "stale Yahoo data can cause this): " + ", ".join(odd_))
        shown = rows_m[["Group", "Market", "Last", "Change", "Unit", "Impact"]].copy()
        shown.columns = ["Group", "Market", "Last", "Change (% or bp)", "Unit", "Impact on India"]
        shown["Impact on India"] = shown["Impact on India"].replace({"n/a": "-"})
        st.dataframe(paint(shown, ("Change (% or bp)",)), hide_index=True, width="stretch", height=420)
        st.caption("Daily change from Yahoo Finance (can lag; Asian markets may still be live). Crude, dollar, yields and VIX going UP "
                   "count as negative for India; the number colour shows direction, the Impact column shows what it means for India. "
                   "Gift Nifty is fetched automatically (sidebar shows the source).")
        chips.append((f"Global {mv['label']} {mv['score']:+.2f}", "mdg" if mv["label"] == "Positive" else "mdr" if mv["label"] == "Negative" else "mda"))
    except Exception as e_:
        st.warning(f"Global data could not be loaded: {type(e_).__name__}: {str(e_)[:100]}")

    # ---- 2. advance / decline (breadth) ----
    st.subheader("Advance / decline (F&O stocks)")
    try:
        fo_names = sorted(set(inst[(inst.instrument_type == "FUT") & (inst.exchange == "NFO")].name) - {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"})
        bd = fo_breadth(kite, tuple("NSE:" + n_ for n_ in fo_names))
        if bd.get("total"):
            kcol = "mdg" if bd["label"] == "Broad strength" else "mdr" if bd["label"] == "Broad weakness" else "mdn" if bd["label"] == "Market not open yet" else "mda"
            st.markdown(f'<span class="mdchip mdg">Advances {bd["adv"]} ({bd["adv_pct"]:.0f}%)</span>'
                        f'<span class="mdchip mdr">Declines {bd["dec"]} ({bd["dec_pct"]:.0f}%)</span>'
                        f'<span class="mdchip mdn">Unchanged {bd["unch"]}</span>'
                        f'<span class="mdchip {kcol}">{bd["label"]}</span>', unsafe_allow_html=True)
            st.markdown(f'<div class="mdbar"><div style="width:{bd["adv_pct"]}%;background:#16a34a"></div>'
                        f'<div style="width:{100 - bd["adv_pct"] - bd["dec_pct"]}%;background:#94a3b8"></div>'
                        f'<div style="width:{bd["dec_pct"]}%;background:#dc2626"></div></div>', unsafe_allow_html=True)
            ratio_ = "-" if bd["ratio"] != bd["ratio"] else "all up" if bd["ratio"] == float("inf") else f"{bd['ratio']:.2f}"
            if bd["label"] == "Market not open yet":
                st.info("Market has not opened yet, so every stock still shows yesterday's close (0% change). Live advance / decline starts after 9:15 IST.")
            b1, b2, b3, b4 = st.columns(4)
            b1.metric("Stocks counted", bd["total"])
            b2.metric("Advance : decline", ratio_)
            b3.metric("Average change", f"{bd['avg']:+.2f}%")
            b4.metric("Up 2%+ / down 2%+", f"{bd['strong_up']} / {bd['strong_dn']}")
            g1, g2 = st.columns(2)
            gdf2 = pd.DataFrame([(a_.replace("NSE:", ""), round(c_, 2)) for a_, c_ in bd["gainers"]], columns=["Top gainers", "Change %"])
            ldf2 = pd.DataFrame([(a_.replace("NSE:", ""), round(c_, 2)) for a_, c_ in bd["losers"]], columns=["Top losers", "Change %"])
            if bd["label"] != "Market not open yet":
                g1.dataframe(paint(gdf2, ("Change %",)), hide_index=True, width="stretch")
                g2.dataframe(paint(ldf2, ("Change %",)), hide_index=True, width="stretch")
            st.caption("Counted over all F&O stocks (the liquid ones), live from Kite. Above 60% advancing = broad strength, below 40% = broad weakness. "
                       "A rise in the index with few advances means only a few heavy stocks are pulling it.")
            if bd["label"] != "Market not open yet":
                S["breadth_pct"] = bd["adv_pct"]            # used by the regime scorecard on the next refresh
            chips.append((f"Breadth {bd['adv']}↑ {bd['dec']}↓", kcol))
        else:
            st.info("No quotes received for breadth right now.")
    except Exception as e_:
        st.warning(f"Breadth could not be loaded: {type(e_).__name__}: {str(e_)[:100]}")

    # ---- 3. FII / DII ----
    st.subheader("FII / DII positions")
    got_, err_ = fetch_participant_oi()
    if not got_:
        st.warning(f"FII / DII futures data could not be loaded ({err_}). NSE sometimes refuses cloud servers. Try again later; "
                   "the same table is on NSE's website under Reports > F&O > Participant wise open interest.")
        if st.button("Retry FII / DII"):
            fetch_participant_oi.clear()
            fetch_cash_flows.clear()
            st.rerun()
    else:
        d0, today_oi = got_[0]
        prev_oi = got_[1][1] if len(got_) > 1 else None
        prow = MV.participant_table(today_oi, prev_oi)
        fii_ = next((r_ for r_ in prow if r_["Participant"] == "FII"), None)
        if fii_:
            improving = fii_["dShort"] == fii_["dShort"] and (fii_["dShort"] < 0 or fii_["dLong"] > 0)
            weakening = fii_["dShort"] == fii_["dShort"] and (fii_["dShort"] > 0 or fii_["dLong"] < 0)
            # net short but covering = amber; net long but cutting = amber; otherwise red (short) / green (long)
            c_fii = (("#d97706" if improving else "#dc2626") if fii_["Net"] < 0 else ("#d97706" if weakening and not improving else "#16a34a"))
            st.markdown(f'<div class="mdmood" style="background:{c_fii}">FII index futures: {fii_["Reading"]}</div>', unsafe_allow_html=True)
            _nz = lambda v: 0 if v != v else v
            _dn = fii_["dNet"]
            if _dn == _dn:
                _tag = ("Short exposure reduced" if _dn > 0 else "Short exposure increased") if fii_["Net"] < 0 else ("Long exposure increased" if _dn > 0 else "Long exposure reduced")
                _good = _dn > 0
                _tagc = "#16a34a" if _good else "#dc2626"
                _sub = f'<span style="background:{_tagc}22;color:{_tagc};padding:2px 10px;border-radius:10px;font-weight:600;font-size:0.85rem">{_tag}</span> <span style="color:{_tagc};font-weight:600">{abs(_dn):,.0f} {"fewer" if (_dn > 0 and fii_["Net"] < 0) else "more" if fii_["Net"] < 0 else "more" if _dn > 0 else "fewer"} net {"shorts" if fii_["Net"] < 0 else "longs"}</span>'
            else:
                _sub = ""
            def _chg(v):
                if v != v: return ""
                return f'<div style="color:{"#16a34a" if v > 0 else "#dc2626"};font-size:0.85rem">{v:+,.0f}</div>'
            _lc, _sc = fii_["dLong"], fii_["dShort"]
            _lcol = "#16a34a" if _nz(_lc) >= 0 else "#dc2626"
            _scol = "#16a34a" if _nz(_sc) <= 0 else "#dc2626"
            _chgl = "" if _lc != _lc else f'<div style="color:{_lcol};font-size:0.85rem">{_lc:+,.0f}</div>'
            _chgs = "" if _sc != _sc else f'<div style="color:{_scol};font-size:0.85rem">{_sc:+,.0f}</div>'
            st.markdown(
                f'<div style="border:1px solid #8884;border-radius:14px;padding:14px 16px;margin:8px 0">'
                f'<div style="opacity:.7;font-size:0.85rem">FII net index-futures position</div>'
                f'<div style="font-size:1.8rem;font-weight:700;color:{"#dc2626" if fii_["Net"] < 0 else "#16a34a"}">{fii_["Net"]:+,} contracts</div>'
                f'<div style="margin:4px 0 10px 0">{_sub}</div>'
                f'<div style="display:flex;justify-content:space-between;gap:12px">'
                f'<div><div style="opacity:.7;font-size:0.85rem">FII long contracts</div><div style="font-size:1.3rem;font-weight:700">{fii_["Long"]:,}</div>{_chgl}</div>'
                f'<div style="text-align:right"><div style="opacity:.7;font-size:0.85rem">FII short contracts</div><div style="font-size:1.3rem;font-weight:700">{fii_["Short"]:,}</div>{_chgs}</div></div>'
                f'<div class="mdbar" style="margin-top:12px"><div style="width:{fii_["LongPct"]:.1f}%;background:#16a34a"></div><div style="width:{fii_["ShortPct"]:.1f}%;background:#dc2626"></div></div>'
                f'<div style="display:flex;justify-content:space-between;font-size:0.85rem"><span style="color:#16a34a">{fii_["LongPct"]:.1f}% long</span><span style="color:#dc2626">{fii_["ShortPct"]:.1f}% short</span></div>'
                f'<div style="opacity:.6;font-size:0.78rem;margin-top:8px">NSE participant-wise index futures as on {d0}. Covers Nifty, Bank Nifty and other index futures together.</div>'
                f'</div>', unsafe_allow_html=True)
            ob = fii_["OptBull"]
            st.markdown(f"**FII index options net bullish exposure:** {ob:+,.0f} contracts"
                        + (f" (change {fii_['dOptBull']:+,.0f})" if fii_["dOptBull"] == fii_["dOptBull"] else "")
                        + " (positive = more calls bought / puts sold)")
            chips.append((f"FII fut {'NET SHORT' if fii_['Net'] < 0 else 'NET LONG'} {abs(fii_['Net']) / 1000:.0f}k", "mda" if c_fii == "#d97706" else "mdr" if fii_["Net"] < 0 else "mdg"))
        pdf = pd.DataFrame(prow)[["Participant", "Long", "Short", "Net", "ShortPct", "LongPct", "dLong", "dShort", "dNet", "Reading"]]
        pdf.columns = ["Who", "Long", "Short", "Net", "Short %", "Long %", "Change in long", "Change in short", "Change in net", "Reading"]
        st.dataframe(paint(pdf, ("Net", "Change in long", "Change in net"), inv_cols=("Change in short",),
                           int_cols=("Long", "Short", "Net", "Change in long", "Change in short", "Change in net")),
                     hide_index=True, width="stretch")
        st.caption(f"Index futures open interest as on {d0}" + (f" (change is versus {got_[1][0]})" if prev_oi else "")
                   + ". NSE publishes this after the market closes, so in the morning you see yesterday's positions. "
                   "More short contracts = red (bearish pressure), fewer shorts / more longs = green. Net = long minus short.")
    cf_, cerr_ = fetch_cash_flows()
    if cf_:
        k1, k2 = st.columns(2)
        for col_, who_ in ((k1, "FII"), (k2, "DII")):
            if who_ in cf_:
                v_ = cf_[who_]
                col_.markdown(f'<div class="mdmood" style="background:{"#16a34a" if v_["net"] > 0 else "#dc2626"}">'
                              f'{who_} cash: {"BUYING" if v_["net"] > 0 else "SELLING"} Rs {abs(v_["net"]):,.0f} crore net'
                              f'<br><span style="font-weight:500;font-size:0.9rem">buy {v_["buy"]:,.0f} | sell {v_["sell"]:,.0f} | {v_["date"]}</span></div>',
                              unsafe_allow_html=True)
        if "FII" in cf_:
            chips.append((f"FII cash {cf_['FII']['net']:+,.0f} cr", "mdg" if cf_["FII"]["net"] > 0 else "mdr"))
    else:
        st.caption(f"FII / DII cash-market figures could not be loaded ({cerr_}).")
    # save one FII / DII row per report date to the Sheet (futures positions + cash flows), so it can be compared with paper results later
    try:
        if got_ and SL.enabled():
            _fd = got_[0][0]
            _done = S.setdefault("fiidii_logged", set())
            if _fd not in _done:
                _pf = next((r_ for r_ in prow if r_["Participant"] == "FII"), {})
                _pd = next((r_ for r_ in prow if r_["Participant"] == "DII"), {})
                _cf = cf_ or {}
                _n = lambda v_: ("" if v_ is None or (isinstance(v_, float) and v_ != v_) else (round(v_, 2) if isinstance(v_, float) else v_))
                _res = SL.log_fiidii(dict(oi_date=_fd, cash_date=(_cf.get("FII") or {}).get("date", ""),
                                   fii_fut_long=_n(_pf.get("Long")), fii_fut_short=_n(_pf.get("Short")), fii_fut_net=_n(_pf.get("Net")),
                                   fii_fut_dnet=_n(_pf.get("dNet")), fii_long_pct=_n(_pf.get("LongPct")), dii_fut_net=_n(_pd.get("Net")),
                                   fii_cash_buy=_n((_cf.get("FII") or {}).get("buy")), fii_cash_sell=_n((_cf.get("FII") or {}).get("sell")),
                                   fii_cash_net=_n((_cf.get("FII") or {}).get("net")), dii_cash_buy=_n((_cf.get("DII") or {}).get("buy")),
                                   dii_cash_sell=_n((_cf.get("DII") or {}).get("sell")), dii_cash_net=_n((_cf.get("DII") or {}).get("net")),
                                   logged_at=now().strftime("%Y-%m-%d %H:%M")))
                S["fiidii_msg"] = f"{_fd}: {_res}"
                if not str(_res).startswith("failed"):
                    _done.add(_fd)
        if S.get("fiidii_msg"):
            st.caption(f"FII_DII sheet log: {S['fiidii_msg']}")
    except Exception as e_:
        st.caption(f"FII_DII sheet log error: {type(e_).__name__}: {str(e_)[:90]}")
    if chips:
        S["mv_sum"] = chips

with t9:
    st.caption("Gap versus yesterday's close and where yesterday closed inside its range. Best viewed 9:00-9:15 IST "
               "(pre-open prices) - it still works later in the day (then it shows the current gap). Bias is a starting "
               "point for the day, not an entry signal: entries still need the Stocks / Greeks alerts.")
    if st.button("Load / refresh pre-market data") or t.time() < dt.time(9, 30):
        try:
            qk = ["NSE:" + v_ for v_ in K.STOCKS.values()] + ["NSE:NIFTY 50", "NSE:NIFTY BANK"]
            qq = kite.quote(qk)
            pm, pm_err = [], ""
            for disp, sym in list(K.STOCKS.items()) + [("NIFTY 50", "NIFTY 50"), ("BANKNIFTY", "NIFTY BANK")]:
                q1 = qq.get("NSE:" + sym) or {}
                last_ = q1.get("last_price") or 0
                pc_ = (q1.get("ohlc") or {}).get("close") or 0
                ph_ = pl_ = float("nan")
                try:                                            # yesterday's high/low from DAILY candles of the stock itself
                    _time.sleep(0.34)
                    dd9 = pd.DataFrame(kite.historical_data(int(q1["instrument_token"]), t.date() - dt.timedelta(days=10),
                                                            t.date(), "day"))
                    dd9["d"] = pd.to_datetime(dd9["date"]).dt.date
                    dd9 = dd9[dd9["d"] < t.date()]
                    ph_, pl_ = float(dd9["high"].iloc[-1]), float(dd9["low"].iloc[-1])
                except Exception as e9:
                    pm_err = pm_err or f"{sym}: {type(e9).__name__}: {str(e9)[:100]}"
                r9 = K.premarket_row(last_, pc_, ph_, pl_)
                pm.append(dict(Stock=disp, Price=round(last_, 2), PrevClose=round(pc_, 2), GapPct=round(r9["gap"], 2),
                               PrevClosePos=round(r9["pos"], 0) if r9["pos"] == r9["pos"] else None,
                               Bias=r9["bias"], Note=r9["note"]))
            S["pm"] = dict(rows=pm, at=t, err=pm_err)
        except Exception as e:
            st.warning(f"Pre-market data could not be loaded: {type(e).__name__}: {str(e)[:120]}")
    pm_ = S.get("pm")
    if pm_ and pm_["rows"]:
        pdf_ = pd.DataFrame(pm_["rows"])
        idx_rows = pdf_[pdf_["Stock"].isin(["NIFTY 50", "BANKNIFTY"])]
        stk_rows = pdf_[~pdf_["Stock"].isin(["NIFTY 50", "BANKNIFTY"])].copy()
        c_a, c_b = st.columns(2)
        for col_, (_, r_) in zip((c_a, c_b), idx_rows.iterrows()):
            col_.metric(r_["Stock"], f"{r_['Price']:.0f}", f"{r_['GapPct']:+.2f}% gap")
        if gift:
            st.write(f"Gift Nifty: {gift:+.2f}% ({gift_info})")
        stk_rows["_o"] = stk_rows["Bias"].map({"Bullish": 0, "Bearish": 0, "Mixed": 1, "Flat": 2}).fillna(3)
        stk_rows["_g"] = stk_rows["GapPct"].abs().fillna(0)
        stk_rows = stk_rows.sort_values(["_o", "_g"], ascending=[True, False]).drop(columns=["_o", "_g"])
        stk_rows.columns = ["Stock", "Price", "Prev close", "Gap %", "Prev close in range % (100 = at high)", "Bias", "Note"]
        st.dataframe(paint(stk_rows, ("Gap %",)), hide_index=True, width="stretch")
        if pm_.get("err"):
            st.caption(f"Yesterday's range could not be read for some stocks (first error - {pm_['err']}).")
        st.caption(f"Loaded {pm_['at'].strftime('%H:%M:%S')} IST. Bullish = gap up of 0.5%+ and yesterday closed in the upper 60% of its range; "
                   "Bearish = the mirror. Mixed = gap goes against yesterday's close, wait for confirmation.")
    else:
        st.info("Press the button to load gap data.")

with t10:
    st.subheader("Global economic calendar")
    gc_rows, gc_err = fetch_global_calendar()
    if not gc_rows:
        st.warning(f"Global calendar could not be loaded ({gc_err}). Try again later.")
        if st.button("Retry global calendar"):
            fetch_global_calendar.clear()
            st.rerun()
    else:
        _all_c = sorted({r_["country"] for r_ in gc_rows})
        _def_c = [c_ for c_ in ("USD", "INR", "CNY", "EUR", "GBP", "JPY") if c_ in _all_c]
        gc1, gc2 = st.columns(2)
        sel_c = gc1.multiselect("Countries", _all_c, default=_def_c)
        sel_i = gc2.multiselect("Impact", ["High", "Medium", "Low", "Holiday"], default=["High", "Medium"])
        _today = now().date()
        gshow = [r_ for r_ in gc_rows if r_["country"] in sel_c and r_["impact"] in sel_i and r_["when"].date() >= _today]
        _hi_today = [r_ for r_ in gshow if r_["impact"] == "High" and r_["when"].date() == _today and r_["when"] >= now()]
        if _hi_today:
            st.warning("High-impact still to come today (IST): " + "; ".join(f"{r_['when'].strftime('%H:%M')} {r_['country']} {r_['title']}" for r_ in _hi_today)
                       + ". Expect sharp moves around these times; avoid fresh entries just before them.")
        if gshow:
            gdf = pd.DataFrame([dict(Day=r_["when"].strftime("%a %d %b"), Time=r_["when"].strftime("%H:%M"), Country=r_["country"],
                                     Event=r_["title"], Impact=r_["impact"], Forecast=r_["forecast"], Previous=r_["previous"]) for r_ in gshow])
            def _imp(v):
                return {"High": "background-color:rgba(220,38,38,.35)", "Medium": "background-color:rgba(245,158,11,.30)"}.get(v, "")
            st.dataframe(gdf.style.map(_imp, subset=["Impact"]), hide_index=True, width="stretch")
        else:
            st.info("No upcoming events for these filters. Next week's calendar is often published only around the weekend, "
                    "so try again Sunday/Monday, or add Low impact / other countries above.")
        st.caption(f"Feed status: {gc_err}. India (INR) events such as RBI policy are not in this feed; see the sidebar/news for those.")
        st.caption("Times are IST. Source: weekly economic calendar feed (this week and next). Impact = how much the event usually moves markets. "
                   "US events (CPI, Fed, jobs) often land in the evening IST and move the next morning's Gift Nifty and India open.")
    st.subheader("My events (SEBI, tax, budget, any news date)")
    if SL.enabled():
        with st.form("my_event_form", clear_on_submit=True):
            c1_, c2_ = st.columns(2)
            me_date = c1_.date_input("Date", value=now().date())
            me_time = c2_.text_input("Time (IST, e.g. 14:30, optional)", value="")
            me_title = st.text_input("What is it? (e.g. SEBI board meeting, Budget, LTCG change)")
            me_imp = st.selectbox("Impact", ["High", "Medium", "Low"], index=0)
            if st.form_submit_button("Add event") and me_title.strip():
                ok_, err_ = SL.add_my_event(me_date.strftime("%Y-%m-%d"), me_time.strip(), me_title.strip(), me_imp)
                st.success("Saved to your Google Sheet (MyEvents tab).") if ok_ else st.error(f"Could not save: {err_}")
        mine = SL.read_my_events()
        upcoming = [e_ for e_ in mine if e_["date"] >= now().strftime("%Y-%m-%d")]
        if upcoming:
            st.dataframe(pd.DataFrame([dict(Date=e_["date"], Time=e_["time"], Event=e_["title"], Impact=e_["impact"]) for e_ in sorted(upcoming, key=lambda x: (x["date"], x["time"]))]),
                         hide_index=True, width="stretch")
            del_pick = st.selectbox("Delete an event", ["-"] + [f"{e_['date']} {e_['title']} (row {e_['row']})" for e_ in upcoming])
            if del_pick != "-" and st.button("Delete selected event"):
                SL.delete_my_event(int(del_pick.rsplit("row ", 1)[1].rstrip(")")))
                st.rerun()
        else:
            st.caption("No upcoming events saved yet.")
    else:
        st.caption("Needs the Google Sheet connection (same one used for alerts).")
    st.subheader("India policy and expiry dates")
    _rows_fx = [dict(Date=d_.strftime("%a %d %b %Y"), Event=txt_) for d_, txt_ in RBI_MPC if d_ >= now().date()]
    for _n in UND:
        try:
            _ex = sorted(e_ for e_ in inst[inst.name == _n].expiry.unique() if e_ >= now().date())[:1]
            if _ex:
                _rows_fx.append(dict(Date=_ex[0].strftime("%a %d %b %Y"), Event=f"{_n} nearest expiry (from Kite)"))
        except Exception:
            pass
    _rows_fx.sort(key=lambda r_: dt.datetime.strptime(r_["Date"], "%a %d %b %Y"))
    st.dataframe(pd.DataFrame(_rows_fx), hide_index=True, width="stretch")
    st.caption("RBI dates are from the RBI's published FY27 MPC calendar. SEBI rules, tax changes (such as LTCG), Budget and government "
               "announcements are not scheduled in any data feed, so they cannot appear here automatically.")
    st.subheader("Earnings and NSE company events (next 10 days)")
    ev_rows, ev_err = fetch_events(FNO_NAMES)
    if not ev_rows:
        st.warning(f"Events could not be loaded ({ev_err or 'no results scheduled'}). NSE sometimes refuses cloud servers. "
                   "The same list is on NSE's website under Corporate Filings > Event Calendar.")
        if st.button("Retry earnings calendar"):
            fetch_events.clear()
            st.rerun()
    else:
        st.caption("Only F&O stocks (stocks that have options) are shown; other companies are ignored.")
        cats_all = sorted({r_["category"] for r_ in ev_rows})
        cats = st.multiselect("Event types", cats_all, default=cats_all)
        show = [r_ for r_ in ev_rows if r_["category"] in cats and r_["watch"]]
        nf_ev = [r_ for r_ in ev_rows if r_["symbol"] in NIFTY_ALL and r_["symbol"] not in BANKNIFTY_ALL]
        if nf_ev:
            st.warning("Nifty 50 stocks with events: " + ", ".join(f"{r_['symbol']} {r_['category']} ({r_['date'].strftime('%a %d %b')})" for r_ in nf_ev))
        else:
            st.success("No other Nifty 50 stock results/events in the next 10 days.")
        bn_ev = [r_ for r_ in ev_rows if r_["symbol"] in BANKNIFTY_ALL]
        if bn_ev:
            st.warning("Bank Nifty stocks with events: " + ", ".join(f"{r_['symbol']} {r_['category']} ({r_['date'].strftime('%a %d %b')})" for r_ in bn_ev))
        else:
            st.success("No Bank Nifty stock results/events in the next 10 days.")
        today_ = now().date()
        soon = [r_ for r_ in ev_rows if r_["watch"] and r_["category"] == "Results" and r_["date"] <= today_ + dt.timedelta(days=1)]
        if soon:
            st.warning("Results today / tomorrow in F&O stocks: " + ", ".join(
                f"{r_['symbol']} ({'today' if r_['date'] == today_ else 'tomorrow'})" for r_ in soon)
                + ". Expect gaps and wild option premiums around results; the stock scanner marks these.")
        corp = [r_ for r_ in ev_rows if r_["watch"] and r_["category"] in ("Dividend", "Split", "Bonus") and r_["date"] <= today_ + dt.timedelta(days=2)]
        if corp:
            st.info("Corporate action soon in F&O stocks: " + ", ".join(f"{r_['symbol']} {r_['category']} ({r_['date'].strftime('%d %b')})" for r_ in corp)
                    + ". Prices adjust around these dates.")
        if show:
            edf = pd.DataFrame([dict(Date=r_["date"].strftime("%a %d %b"), Stock=r_["symbol"], Type=r_["category"],
                                     Company=r_["company"][:26], F_O="YES" if r_["watch"] else "") for r_ in show])
            st.dataframe(edf, hide_index=True, width="stretch")
        else:
            st.info("No events of the chosen types in the next 10 days.")
        if show:
            with st.expander("Event details (what NSE says)"):
                for r_ in show:
                    st.write(f"**{r_['date'].strftime('%d %b')} {r_['symbol']}** ({r_['category']}): {r_['purpose'] or '-'}")
        st.caption("Source: NSE event calendar (refreshed hourly). Results days bring gaps and IV crush, so avoid fresh option buying on that stock unless you planned for it.")

st.caption("Educational analysis only. Not investment advice. Read-only: this app cannot place orders.")

# ---------- sound + vibration + toast for a NEW alert (this run only) ----------
_new_n = (len(fired) - _n_fired0) if _n_fired0 is not None else 0
if S.pop("hub_new", False):
    _new_n += 1
if sound_on and (_new_n > 0 or S.pop("test_sound", False)):
    try:
        import io, wave
        sr_ = 22050
        tone_ = np.concatenate([np.concatenate([0.6 * np.sin(2 * np.pi * f_ * np.arange(int(sr_ * 0.22)) / sr_),
                                                np.zeros(int(sr_ * 0.08))]) for f_ in (880, 1175, 880, 1175, 1480)])
        buf_ = io.BytesIO()
        with wave.open(buf_, "wb") as w_:
            w_.setnchannels(1); w_.setsampwidth(2); w_.setframerate(sr_)
            w_.writeframes((tone_ * 32767).astype(np.int16).tobytes())
        try:
            st.audio(buf_.getvalue(), format="audio/wav", autoplay=True)
        except TypeError:
            st.audio(buf_.getvalue(), format="audio/wav")
        st.toast(f"{_new_n} new AI Hub paper signal(s) - open the AI Hub tab" if _new_n else "Test sound", icon="🔔")
        import streamlit.components.v1 as _cv
        _cv.html("<script>try{navigator.vibrate&&navigator.vibrate([300,150,300,150,500]);}catch(e){}</script>", height=0)
    except Exception:
        pass

# ---------- stock trackers (Nifty 50 / Bank Nifty) -> Google Sheets: every 20 min in market hours, once after the close ----------
_tk = S.setdefault("trk2", dict(last=None, close_day=None, msg=""))
with st.sidebar:
    with st.expander("Stock trackers (Google Sheets)"):
        _run = st.button("Update trackers now")
        st.caption(_tk["msg"] or "Not updated yet in this session.")
_after_close = (t.weekday() < 5 and t.time() >= dt.time(15, 45) and _tk["close_day"] != today
                and S.get("holiday_day") != today)
_age_ok = _tk["last"] is None or (t - _tk["last"]).total_seconds() >= 1200
if SL.enabled() and (_run or _tk["last"] is None or (market_open and _age_ok) or _after_close):
    with st.sidebar:
        with st.spinner("Updating Nifty 50 / Bank Nifty trackers..."):
            _tk["msg"] = f"{t.strftime('%d %b %H:%M')}: " + run_trackers() + (" (holiday: last trading day's data)" if S.get("holiday_day") == today else "")
    _tk["last"] = t
    if _after_close:
        _tk["close_day"] = today

if refresh and (market_open or preopen_now):      # built-in auto refresh: wait, then rerun the script
    _time.sleep(min(refresh, 20) if preopen_now else refresh)      # faster during pre-open so every minute is captured
    st.rerun()
