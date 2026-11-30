import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf
from pathlib import Path
from streamlit_searchbox import st_searchbox
from utils import save_csv_permanent, get_meta, fetch_data, fetch_annual_dividends, fetch_fundamentals, c_pnl, c_rsi, f_price, f_rsi, f_sma, f_pct, clean_table, compact_col_cfg

st.set_page_config(page_title="Watchlist", layout="wide")
BASE = Path(__file__).resolve().parent.parent
CSV_PATH, XTB_PATH = BASE / "watchlist.csv", BASE / "portfolio.csv"

st.markdown("<style>div[data-testid='stButton'] button p {font-size: 15px !important; font-weight: 700 !important;}</style>", unsafe_allow_html=True)
for k_ss in ("w_add", "w_del"):
    if k_ss not in st.session_state: st.session_state[k_ss] = False

def search_yahoo_tickers(searchterm: str):
    if not searchterm or len(searchterm.strip()) < 1:
        return []
    try:
        search = yf.Search(searchterm.strip(), max_results=8)
        rezultate = []
        for q in search.quotes:
            sym = q.get("symbol", "")
            name = q.get("shortname") or q.get("longname") or sym
            exch = q.get("exchDisp") or q.get("exchange") or ""
            if sym:
                rezultate.append((f"{sym} — {name} ({exch})", sym))
        return rezultate
    except Exception:
        return []

@st.cache_data(ttl=3600, show_spinner=False)
def check_ticker_live(tk):
    try:
        hist = yf.Ticker(tk).history(period="5d")
        if hist is None or hist.empty:
            return False, "", "", ""
        comp, sec, curr = get_meta(tk)
        return True, comp, sec, curr
    except Exception:
        return False, "", "", ""

@st.cache_data(ttl=3600, show_spinner=False)
def get_52w_fallback(tickers):
    lo_fb, hi_fb = {}, {}
    if not tickers:
        return lo_fb, hi_fb
    try:
        data = yf.download(tickers, period="1y", interval="1d", group_by="ticker", progress=False)
        for tk in tickers:
            sub = data[tk] if len(tickers) > 1 else data
            if not sub.empty and "Low" in sub and "High" in sub:
                lo_val = sub["Low"].dropna()
                hi_val = sub["High"].dropna()
                if not lo_val.empty: lo_fb[tk] = float(lo_val.min())
                if not hi_val.empty: hi_fb[tk] = float(hi_val.max())
    except Exception:
        pass
    return lo_fb, hi_fb
n1, n2, n3, n4, n5 = st.columns(5)
if n1.button("⬅️ Meniu Principal", use_container_width=True): st.switch_page("app.py")
if n2.button("📈 Portofoliu XTB", use_container_width=True): st.switch_page("pages/1_Portofoliu_XTB.py")
if n3.button("🪙 Portofoliu Kraken", use_container_width=True): st.switch_page("pages/2_Portofoliu_Kraken.py")
if n4.button("📊 XTB   Kraken", use_container_width=True): st.switch_page("pages/4_XTB_Kraken.py")
if n5.button("🔍 Analiză", use_container_width=True): st.switch_page("pages/5_Analiza.py")

if st.sidebar.button("🔄 Actualizează prețurile live"): st.cache_data.clear(); st.rerun()

if "w_msg" in st.session_state and st.session_state.w_msg:
    m_type, m_txt = st.session_state.pop("w_msg")
    if m_type == "ok": st.success(m_txt)
    else: st.error(m_txt)
df = pd.read_csv(CSV_PATH).fillna("") if CSV_PATH.exists() else pd.DataFrame(columns=["Ticker", "Company", "Sector", "Avg Price", "Currency"])
t_col = "Avg Price" if "Avg Price" in df.columns else "Target Price"
req = ["Ticker", "Company", "Sector", t_col, "Currency"]
for c in req:
    if c not in df.columns: df[c] = 0.0 if c == t_col else ""

xtb_avg = {}
if XTB_PATH.exists():
    try:
        for _, r in pd.read_csv(XTB_PATH).fillna("").iterrows():
            tk = str(r.get("Ticker", "")).strip().upper()
            bp = pd.to_numeric(r.get("Buy Price", 0.0), errors="coerce")
            if tk and pd.notna(bp) and bp > 0: xtb_avg[tk] = float(bp)
    except Exception: pass

h1, h2, h3 = st.columns((1.6, 4.8, 1.6))
if h1.button("➕ Adaugă tiker", use_container_width=True): st.session_state.w_add = not st.session_state.w_add; st.session_state.w_del = False
h2.markdown("<h1 style='text-align:center;margin:0;padding:0;'>👁️ Watchlist</h1>", unsafe_allow_html=True)
if h3.button("🗑️ Șterge tiker", use_container_width=True): st.session_state.w_del = not st.session_state.w_del; st.session_state.w_add = False

if st.session_state.w_add:
    with st.container(border=True):
        st.caption("🔍 Caută după nume sau simbol (ex: Nokia, Apple, VWCE.DE) și alege din listă:")
        selected_tk = st_searchbox(
            search_yahoo_tickers,
            placeholder="Începe să scrii numele companiei sau tikerul...",
            key="w_searchbox"
        )
        raw_tks = st.text_input("Sau scrie manual unul sau mai multe tikere separate prin virgulă:", key="w_in_tks")
        
        typed_list = []
        if selected_tk:
            typed_list.append(str(selected_tk).strip().upper())
        if raw_tks:
            typed_list.extend([x.strip().upper() for x in raw_tks.split(",") if x.strip()])
        typed_list = list(dict.fromkeys(typed_list))

        ex_set = set(df["Ticker"].astype(str).str.upper().tolist())
        if typed_list:
            for tk in typed_list:
                if tk in ex_set:
                    st.warning(f"⚠️ **{tk}** există deja în Watchlist.")
                else:
                    found, comp, sec, curr = check_ticker_live(tk)
                    if found:
                        st.success(f"✅ Recunoscut: **{tk}** — {comp} ({sec} • {curr})")
                    else:
                        st.error(f"❌ Nerecunscut pe bursă: **{tk}**")

        if st.button("Salvează tikerele", type="primary"):
            if not typed_list:
                st.error("❌ Selectează o companie din sugestii sau scrie un tiker mai sus.")
            else:
                added, errs = [], []
                for tk in typed_list:
                    if tk in ex_set:
                        errs.append(f"'{tk}' există deja în Watchlist")
                        continue
                    found, comp, sec, curr = check_ticker_live(tk)
                    if not found:
                        errs.append(f"'{tk}' nu a fost recunoscut pe bursă")
                        continue
                    added.append({"Ticker": tk, "Company": comp, "Sector": sec, t_col: xtb_avg.get(tk, 0.0), "Currency": curr})
                    ex_set.add(tk)
                if added:
                    ndf = pd.concat([df.reindex(columns=req), pd.DataFrame(added)], ignore_index=True)
                    ok = save_csv_permanent(ndf, CSV_PATH)
                    tks_str = ", ".join([x["Ticker"] for x in added])
                    if ok:
                        msg = f"✅ Adăugat în Watchlist (salvat pe GitHub): {tks_str}"
                        if errs: msg += f" | ⚠️ Ignorate: {'; '.join(errs)}"
                        st.session_state.w_msg = ("ok", msg)
                    else:
                        st.session_state.w_msg = ("err", f"❌ Eroare la salvarea pe GitHub pentru: {tks_str}")
                    st.session_state.w_add = False; st.cache_data.clear(); st.rerun()
                else:
                    st.error(f"❌ Nu s-a putut adăuga nimic — Motiv: {'; '.join(errs)}.")

if st.session_state.w_del:
    with st.container(border=True):
        tks_del = df["Ticker"].astype(str).tolist() if not df.empty else []
        if tks_del:
            c_d1, c_d2 = st.columns((3, 1))
            sel_d = c_d1.selectbox("Alege tikerul de șters:", tks_del, key="w_sel_del")
            if c_d2.button("Confirmă ștergerea", type="primary"):
                ndf = df[df["Ticker"].astype(str) != sel_d].reindex(columns=req)
                ok = save_csv_permanent(ndf, CSV_PATH)
                st.session_state.w_msg = ("ok" if ok else "err", f"✅ Tikerul {sel_d} a fost șters din Watchlist!" if ok else f"❌ Eroare la ștergerea tikerului {sel_d} pe GitHub!")
                st.session_state.w_del = False; st.cache_data.clear(); st.rerun()
        else:
            st.error("❌ Lista Watchlist este deja goală.")
df = df[df["Ticker"].astype(str).str.strip() != ""].copy()
tks = df["Ticker"].astype(str).unique().tolist()
acurr = sorted([x for x in df["Currency"].astype(str).unique().tolist() if x.strip()]) or ["EUR", "USD"]
prices, changes, rsim, smam, _ = fetch_data(tks, list(set(acurr + ["EUR", "USD", "GBP"])))
adiv = fetch_annual_dividends(tks)
pe_map, lo_map, hi_map = fetch_fundamentals(tks)
lo_fb, hi_fb = get_52w_fallback(tks)

df[t_col] = pd.to_numeric(df.get(t_col, 0.0), errors="coerce").fillna(0.0).astype(float)
df["XTB_P"] = df["Ticker"].astype(str).str.upper().map(xtb_avg)
df[t_col] = np.where(df["XTB_P"].notna(), df["XTB_P"], df[t_col]).astype(float)
df["Current Price"] = pd.to_numeric(df["Ticker"].map(prices), errors="coerce").astype(float)
df["Day_Pct"] = pd.to_numeric(df["Ticker"].map(changes), errors="coerce").astype(float)
df["RSI"] = pd.to_numeric(df["Ticker"].map(rsim), errors="coerce").astype(float)
df["SMA200"] = pd.to_numeric(df["Ticker"].map(smam), errors="coerce").astype(float)
df["SMA_Pct"] = np.where(df["SMA200"].notna() & (df["SMA200"] != 0), (df["Current Price"] - df["SMA200"]) / df["SMA200"] * 100, np.nan).astype(float)
df["vs_Target"] = np.where((df[t_col] > 0) & df["Current Price"].notna(), (df["Current Price"] - df[t_col]) / df[t_col] * 100, np.nan).astype(float)
df["Div_Sh"] = pd.to_numeric(df["Ticker"].map(adiv), errors="coerce").fillna(0.0).astype(float)
df["Div_Y"] = np.where((df["Current Price"] > 0) & (df["Div_Sh"] > 0), (df["Div_Sh"] / df["Current Price"]) * 100, np.nan).astype(float)
df["PE_Ratio"] = df["Ticker"].map(pe_map).fillna("")
df["Low_52W"] = pd.to_numeric(df["Ticker"].map(lo_map), errors="coerce").fillna(df["Ticker"].map(lo_fb))
df["High_52W"] = pd.to_numeric(df["Ticker"].map(hi_map), errors="coerce").fillna(df["Ticker"].map(hi_fb))

v = df.sort_values(by="Ticker", ascending=True).reset_index(drop=True)
fyoc = lambda x: "" if (pd.isna(x) or x == "" or float(x) <= 0) else f"{float(x):.2f}%"
f_avg = lambda x: "" if (pd.isna(x) or x == "" or float(x) <= 0) else f_price(x)

def zebra_rows(row):
    bg = "#1c212e" if row.name % 2 == 1 else "#131722"
    return [f"background-color: {bg}"] * len(row)

if not v.empty:
    cols = ["Ticker", "Company", "Currency", "Sector", "vs_Target", t_col, "Current Price", "Low_52W", "High_52W", "PE_Ratio", "Div_Sh", "Div_Y", "RSI", "SMA_Pct", "Day_Pct"]
    disp = v.reindex(columns=cols).copy()
    disp.columns = ["Tiker", "Companie", "Mon.", "Sector", "vs Preț\nmediu %", "Preț\nmediu", "Preț\ncurent", "Min 52\nsăpt.", "Max 52\nsăpt.", "P/E\nRatio", "Divid.\n/ Acț.", "Divid.\nAN %", "RSI\n(14)", "vs SMA\n200 %", "Var.\nazi %"]
    fmt = {"Preț\nmediu": f_avg, "Preț\ncurent": f_price, "Min 52\nsăpt.": f_price, "Max 52\nsăpt.": f_price, "Divid.\n/ Acț.": f_avg, "Divid.\nAN %": fyoc, "RSI\n(14)": f_rsi, "vs SMA\n200 %": f_sma, "vs Preț\nmediu %": f_pct, "Var.\nazi %": f_pct}
    
    styler = (
        clean_table(disp, fmt)
        .style
        .apply(zebra_rows, axis=1)
        .map(c_pnl, subset=["vs Preț\nmediu %", "vs SMA\n200 %", "Var.\nazi %"])
        .map(c_rsi, subset=["RSI\n(14)"])
    )
    
    col_cfg = compact_col_cfg(disp.columns)
    col_cfg["Tiker"] = st.column_config.TextColumn("Tiker", pinned=True)
    
    st.dataframe(styler, use_container_width=True, hide_index=True, height=465, column_config=col_cfg)
