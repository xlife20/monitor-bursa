import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf
import base64, json, re, urllib.request
from pathlib import Path

try:
    from tvDatafeed import TvDatafeed, Interval
    HAS_TV = True
except Exception:
    HAS_TV = False

TV_MAP = {
    "VTOP.DE": ("VT0P", "XETR"),
    "VETH.DE": ("VETH", "XETR"),
    "VBTC.DE": ("VBTC", "XETR"),
    "SPYD.DE": ("SPYD", "XETR"),
    "ABF.L":   ("ABF",  "LSE"),
}

if "_gh_last_err" in st.session_state and st.session_state["_gh_last_err"]:
    st.error(st.session_state.pop("_gh_last_err"))

def save_csv_permanent(df, csv_path):
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False)
    try:
        tok = str(st.secrets.get("GITHUB_TOKEN", "")).strip()
        repo = str(st.secrets.get("GITHUB_REPO", "")).strip()
        for prefix in ("https://github.com", "http://github.com", "://github.com"):
            if repo.startswith(prefix):
                repo = repo[len(prefix):]
        repo = repo.strip("/").removesuffix(".git")
        if not tok or not repo:
            st.session_state["_gh_last_err"] = "Diagnostic: GITHUB_TOKEN sau GITHUB_REPO lipsesc din Secrets!"
            return False
        base_dir = Path(__file__).resolve().parent
        rel_path = csv_path.resolve().relative_to(base_dir).as_posix()
        proto = "".join([chr(104), chr(116), chr(116), chr(112), chr(115), chr(58), chr(47), chr(47)])
        host = "".join(["api", chr(46), "github", chr(46), "com"])
        url = f"{proto}{host}/repos/{repo}/contents/{rel_path}"
        hdrs = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "StreamlitApp"}
        sha = ""
        try:
            req_get = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req_get, timeout=10) as resp:
                sha = json.loads(resp.read().decode("utf-8")).get("sha", "")
        except Exception:
            pass
        b64 = base64.b64encode(csv_path.read_bytes()).decode("ascii")
        body = {"message": f"Update {rel_path}", "content": b64}
        if sha:
            body["sha"] = sha
        req_put = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="PUT")
        with urllib.request.urlopen(req_put, timeout=10):
            return True
    except Exception as e:
        st.session_state["_gh_last_err"] = f"Diagnostic GitHub API ({repo}): {e}"
        return False

def load_csv(csv_path, cols):
    if not csv_path.exists():
        return pd.DataFrame(columns=cols)
    df = pd.read_csv(csv_path).fillna("")
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    return df

@st.cache_data(ttl=86400, show_spinner=False)
def get_meta(t):
    comp, sec, curr = t, "", ""
    try:
        info = yf.Ticker(t).info or {}
        comp = info.get("shortName") or info.get("longName") or t
        sec = info.get("sector") or info.get("category") or ""
        curr = info.get("currency") or ""
    except Exception:
        pass
    if not sec and "." not in t and "-" not in t:
        try:
            proto = "".join([chr(104), chr(116), chr(116), chr(112), chr(115), chr(58), chr(47), chr(47)])
            fv_url = f"{proto}finviz{chr(46)}com/quote.ashx?t={t}"
            req = urllib.request.Request(fv_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as r:
                html = r.read().decode("utf-8", errors="ignore")
                m = re.search(r'f=sec_[^"]+">([^<]+)</a>', html)
                if m: sec = m.group(1).strip()
                if comp == t:
                    mc = re.search(r'<title>[A-Z]+ - ([^-]+) - Stock', html)
                    if mc: comp = mc.group(1).strip()
        except Exception:
            pass
    if not sec:
        if "-EUR" in t or "-USD" in t: sec = "Crypto"
        elif any(x in str(comp).upper() for x in ("ETF", "ETC", "ETN", "ISHARES", "VANGUARD", "VANECK", "SPDR", "INVESCO", "GLOBAL X", "FIDELITY")): sec = "ETF"
        else: sec = "Acțiuni / Altele"
    if not curr:
        curr = "EUR" if (t.endswith(".DE") or t.endswith(".MC") or "-EUR" in t) else ("GBP" if t.endswith(".L") else "USD")
    return str(comp), str(sec), str(curr).upper()
@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_tv_hist(t):
    if not HAS_TV:
        return pd.DataFrame()
    try:
        if t in TV_MAP:
            tv_sym, tv_exch = TV_MAP[t]
        elif t.endswith(".DE"):
            tv_sym, tv_exch = t.split(".")[0], "XETR"
        elif t.endswith(".L"):
            tv_sym, tv_exch = t.split(".")[0], "LSE"
        elif t.endswith(".MC"):
            tv_sym, tv_exch = t.split(".")[0], "BME"
        elif "-EUR" in t or "-USD" in t:
            tv_sym, tv_exch = t.replace("-", ""), "CRYPTO"
        else:
            tv_sym, tv_exch = t, "NASDAQ"

        tv = TvDatafeed()
        df = tv.get_hist(symbol=tv_sym, exchange=tv_exch, interval=Interval.in_daily, n_bars=250)
        if df is not None and not df.empty:
            return df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
    except Exception:
        pass
    return pd.DataFrame()

def _calc_metrics_from_df(sub_d, sc):
    s = sub_d["Close"].dropna()
    if s.empty:
        return None
    p_cur = float(s.iloc[-1]) * sc
    lo_s = sub_d["Low"].dropna() if "Low" in sub_d else s
    hi_s = sub_d["High"].dropna() if "High" in sub_d else s
    lo52 = float(lo_s.min()) * sc
    hi52 = float(hi_s.max()) * sc
    chg = None
    if len(s) >= 2:
        p_prev = float(s.iloc[-2]) * sc
        if p_prev > 0:
            chg = (p_cur - p_prev) / p_prev * 100.0
    rsi = None
    if len(s) >= 15:
        d = s.diff()
        g = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
        l = (-d.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
        rs = g.iloc[-1] / l.iloc[-1] if l.iloc[-1] != 0 else 100.0
        rsi = 100.0 - (100.0 / (1.0 + rs))
    sma = float(s.tail(200).mean()) * sc if len(s) >= 200 else None
    return p_cur, chg, rsi, sma, lo52, hi52, len(s)

@st.cache_data(ttl=60, show_spinner=False)
def fetch_data(tickers, currencies):
    prices, changes, rsim, smam, lo52m, hi52m = {}, {}, {}, {}, {}, {}
    uk_p = {"DGE.L", "BATS.L", "ABF.L"}
    clean_tks = [str(t).strip() for t in tickers if str(t).strip()]
    if clean_tks:
        data = pd.DataFrame()
        try:
            data = yf.download(clean_tks, period="1y", interval="1d", group_by="ticker", progress=False, threads=True)
        except Exception:
            pass
        for t in clean_tks:
            sc = 0.01 if t in uk_p else 1.0
            res = None
            try:
                if not data.empty:
                    sub_d = data[t] if len(clean_tks) > 1 else data
                    res = _calc_metrics_from_df(sub_d, sc)
            except Exception:
                pass

            if res is None or res[6] < 200:
                tv_df = _fetch_tv_hist(t)
                if not tv_df.empty:
                    tv_res = _calc_metrics_from_df(tv_df, sc)
                    if tv_res is not None and (res is None or tv_res[6] > res[6]):
                        res = tv_res

            if res is not None:
                p_cur, chg, rsi, sma, lo52, hi52, _ = res
                prices[t] = p_cur
                lo52m[t] = lo52
                hi52m[t] = hi52
                if chg is not None:
                    changes[t] = chg
                if rsi is not None:
                    rsim[t] = rsi
                if sma is not None:
                    smam[t] = sma

    fx = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27}
    for c in currencies:
        cu = str(c).strip().upper()
        if not cu or cu == "USD":
            continue
        try:
            h = yf.Ticker(f"{cu}USD=X").history(period="5d")
            if not h.empty:
                fx[cu] = float(h["Close"].dropna().iloc[-1])
        except Exception:
            pass
    st.session_state["_52w_cache"] = (lo52m, hi52m)
    return prices, changes, rsim, smam, fx

@st.cache_data(ttl=86400, show_spinner=False)
def _get_pe_single(t):
    if "-EUR" in t or "-USD" in t:
        return ""
    try:
        tk = yf.Ticker(t)
        info = tk.info or {}
        pe = info.get("trailingPE") or info.get("forwardPE")
        if isinstance(pe, (int, float)) and pe > 0:
            return f"{float(pe):.2f}"
        q_inc = tk.quarterly_income_stmt
        if q_inc is not None and not q_inc.empty:
            for row_name in ("Diluted EPS", "Basic EPS"):
                if row_name in q_inc.index:
                    eps_vals = pd.to_numeric(q_inc.loc[row_name], errors="coerce").dropna()
                    if len(eps_vals) >= 4:
                        eps_ttm = float(eps_vals.iloc[:4].sum())
                        p_cur = tk.fast_info.get("lastPrice") or info.get("currentPrice")
                        if eps_ttm > 0 and p_cur and float(p_cur) > 0:
                            return f"{(float(p_cur) / eps_ttm):.2f}"
    except Exception:
        pass
    return ""

def fetch_fundamentals(tickers):
    lo_map, hi_map = st.session_state.get("_52w_cache", ({}, {}))
    pe_map = {}
    for t in tickers:
        v = _get_pe_single(t)
        if v: pe_map[t] = v
    return pe_map, lo_map, hi_map

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_annual_dividends(tickers):
    res = {}
    uk_p = {"DGE.L", "BATS.L", "ABF.L"}
    cutoff = pd.Timestamp.utcnow() - pd.Timedelta(days=365)
    for t in tickers:
        try:
            tk = yf.Ticker(t)
            sc = 0.01 if t in uk_p else 1.0
            divs = tk.dividends
            if divs is not None and not divs.empty:
                rec = divs[divs.index >= cutoff]
                if not rec.empty:
                    res[t] = float(rec.sum()) * sc
        except Exception:
            pass
    return res
def c_pnl(v):
    if pd.isna(v) or str(v).strip() == "": return ""
    try:
        n = float(str(v).replace("%", "").replace("+", "").replace(",", ""))
        return "color: #00e676; font-weight: bold;" if n > 0 else ("color: #ff5252; font-weight: bold;" if n < 0 else "")
    except Exception: return ""

def c_rsi(v):
    if pd.isna(v) or str(v).strip() == "": return ""
    try:
        n = float(str(v).replace("%", ""))
        return "color: #00e676; font-weight: bold;" if n <= 30 else ("color: #ff5252; font-weight: bold;" if n >= 70 else "")
    except Exception: return ""

f_price = lambda x: "" if (pd.isna(x) or x == "") else (f"{float(x):,.4f}" if abs(float(x)) < 2 else f"{float(x):,.2f}")
f_shares = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):,.6f}".rstrip("0").rstrip(".")
f_num2 = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):,.2f}"
f_rsi = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):.1f}"
f_sma = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):+.2f}%"
f_pct = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):+.2f}%"

def clean_table(df, fmt_map):
    out = df.copy()
    for col, fn in fmt_map.items():
        if col in out.columns:
            out[col] = out[col].apply(fn)
    return out

def compact_col_cfg(cols):
    css = "<" + "style>" + """
    div[data-testid='stDataFrame'] [role='columnheader'] {
        white-space: pre-line !important;
        text-align: center !important;
        line-height: 1.15 !important;
        font-size: 13px !important;
    }
    @media (max-width: 1024px), (pointer: coarse) {
        .block-container {
            padding-left: 0.35rem !important;
            padding-right: 0.35rem !important;
            padding-top: 0.6rem !important;
            padding-bottom: 0.5rem !important;
        }
        [data-testid="stDataFrame"] {
            font-size: 16px !important;
        }
        div[data-testid="stMetricValue"] {
            font-size: 24px !important;
        }
    }
    """ + "<" + "/style>"
    st.markdown(css, unsafe_allow_html=True)
    cfg = {}
    for c in cols:
        if c == "Tiker":
            cfg[c] = st.column_config.TextColumn(c, pinned=True, width="small")
        elif c in ("Companie", "Monedă / Activ"):
            cfg[c] = st.column_config.TextColumn(c, width="medium")
        else:
            cfg[c] = st.column_config.TextColumn(c, width="small")
    return cfg

def quick_del(df, req_cols, csv_path, key_prefix):
    with st.expander("🗑️ Șterge o poziție rapid", expanded=False):
        tks = df["Ticker"].astype(str).tolist() if not df.empty else []
        if tks:
            c1, c2 = st.columns((3, 1))
            sel = c1.selectbox("Alege tikerul de șters:", tks, key=f"{key_prefix}_sel")
            if c2.button("Confirmă ștergerea", type="primary", key=f"{key_prefix}_btn"):
                ndf = df[df["Ticker"].astype(str) != sel].reindex(columns=req_cols)
                ok = save_csv_permanent(ndf, csv_path)
                st.success(f"✅ {sel} a fost șters!" if ok else "❌ Eroare la salvare pe GitHub!")
                st.cache_data.clear()
                st.rerun()
