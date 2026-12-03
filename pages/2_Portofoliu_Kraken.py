import streamlit as st
import pandas as pd
import numpy as np
from pathlib import Path
from utils import save_csv_permanent, fetch_data, c_pnl, c_rsi, f_price, f_shares, f_num2, f_rsi, f_sma, f_pct, clean_table, compact_col_cfg, quick_del

st.set_page_config(page_title="Portofoliu Kraken", layout="wide")
BASE = Path(__file__).resolve().parent.parent
CSV_PATH = BASE / "portfolio_kraken.csv"
KRK_HIST_CSV = BASE / "kraken_history.csv"

st.markdown("<style>div[data-testid='stButton'] button p {font-size: 15px !important; font-weight: 700 !important;}</style>", unsafe_allow_html=True)

n1, n2, n3, n4, n5 = st.columns(5)
if n1.button("⬅️ Meniu Principal", use_container_width=True): st.switch_page("app.py")
if n2.button("📈 Portofoliu XTB", use_container_width=True): st.switch_page("pages/1_Portofoliu_XTB.py")
if n3.button("👁️ Watchlist", use_container_width=True): st.switch_page("pages/3_Urmareste.py")
if n4.button("📊 XTB   Kraken", use_container_width=True): st.switch_page("pages/4_XTB_Kraken.py")
if n5.button("🔍 Analiză", use_container_width=True): st.switch_page("pages/5_Analiza.py")

if st.sidebar.button("🔄 Actualizează prețurile live"): st.cache_data.clear(); st.rerun()

req = ["Ticker", "Company", "Sector", "Shares", "Buy Price", "Current Price", "Currency", "Dividends EUR"]
df = pd.read_csv(CSV_PATH).fillna("") if CSV_PATH.exists() else pd.DataFrame(columns=req)
for c in req:
    if c not in df.columns: df[c] = 0.0 if c in ("Shares", "Buy Price", "Current Price", "Dividends EUR") else ""
st.title("🪙 Portofoliu Kraken")
df = df[df["Ticker"].astype(str).str.strip() != ""].copy()
tks = df["Ticker"].astype(str).unique().tolist()
acurr = sorted([x for x in df["Currency"].astype(str).unique().tolist() if x.strip()]) or ["EUR", "USD"]
prices, _, rsim, smam, fx = fetch_data(tks, list(set(acurr + ["EUR", "USD", "GBP"])))

for c in ("Shares", "Buy Price", "Current Price", "Dividends EUR"):
    df[c] = pd.to_numeric(df.get(c, 0.0), errors="coerce").fillna(0.0).astype(float)

df["Current Price"] = np.where(df["Ticker"].map(prices).notna(), df["Ticker"].map(prices), df["Current Price"]).astype(float)
df["RSI"] = pd.to_numeric(df["Ticker"].map(rsim), errors="coerce").astype(float)
df["SMA200"] = pd.to_numeric(df["Ticker"].map(smam), errors="coerce").astype(float)
df["SMA_Pct"] = np.where(df["SMA200"].notna() & (df["SMA200"] != 0), (df["Current Price"] - df["SMA200"]) / df["SMA200"] * 100, np.nan).astype(float)

tc = st.sidebar.selectbox("Monedă raportare", ("EUR", "USD", "GBP"))
cf = st.sidebar.selectbox("Filtrare monedă", ["Toate (Consolidat)"] + acurr)
sb = st.sidebar.selectbox("Ordonează după", ("Valoare piață", "Profit Total", "Recompense Earn", "Randament %", "RSI", "vs SMA 200 %", "Tiker"))

tr, er = fx.get(tc, 1.0), fx.get("EUR", 1.08) / fx.get(tc, 1.0)
mult = pd.to_numeric(df["Currency"].map(fx), errors="coerce").fillna(1.0).astype(float) / tr
df["Inv"] = df["Shares"] * df["Buy Price"] * mult
df["Mkt"] = df["Shares"] * df["Current Price"] * mult
df["Div"] = df["Dividends EUR"] * er
df["PnL"] = (df["Mkt"] - df["Inv"]) + df["Div"]
df["Ret"] = np.where(df["Inv"] != 0, df["PnL"] / df["Inv"] * 100, 0.0).astype(float)

v = df.copy() if cf == "Toate (Consolidat)" else df[df["Currency"] == cf].copy()
tmkt = v["Mkt"].sum()
v["Wgt"] = np.where(tmkt != 0, v["Mkt"] / tmkt * 100, 0.0).astype(float)

smap = {"Valoare piață": ("Mkt", False), "Profit Total": ("PnL", False), "Recompense Earn": ("Div", False), "Randament %": ("Ret", False), "RSI": ("RSI", True), "vs SMA 200 %": ("SMA_Pct", True), "Tiker": ("Ticker", True)}
cs, ascs = smap.get(sb)
v = v.sort_values(by=cs, ascending=ascs, na_position="last")

invs, mkts, divs = float(v["Inv"].sum()), float(v["Mkt"].sum()), float(v["Div"].sum())
net_pnl = (mkts - invs) + divs
net_ret = (net_pnl / invs * 100) if invs > 0 else 0.0
gp, gl = float(v[v["PnL"] > 0]["PnL"].sum()), float(v[v["PnL"] < 0]["PnL"].sum())

c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
c1.metric("Monede", f"{len(v)}")
c2.metric("Capital investit", f"{invs:,.2f} {tc}")
c3.metric("Valoare piață", f"{mkts:,.2f} {tc}")
c4.metric("Randament Net Total", f"{net_pnl:+,.2f} {tc}", f"{net_ret:+.2f}%")
c5.metric("Recompense Earn", f"{divs:,.4f} {tc}")
c6.metric("Profit Total (Poz.)", f"+{gp:,.2f} {tc}", f"{len(v[v['PnL'] > 0])} pe plus", delta_color="normal")
c7.metric("Pierdere Totală (Neg.)", f"{gl:,.2f} {tc}", f"-{len(v[v['PnL'] < 0])} pe minus", delta_color="normal")

f_earn = lambda x: "" if (pd.isna(x) or x == "") else f"{float(x):,.4f}"

if not v.empty:
    cols = ["Ticker", "Company", "Sector", "Shares", "Buy Price", "RSI", "SMA_Pct", "Current Price", "Currency", "Inv", "Mkt", "Div", "PnL", "Ret", "Wgt"]
    disp = v.reindex(columns=cols).copy()
    disp.columns = ["Tiker", "Monedă / Activ", "Categ.", "Cantit.", "Preț\nmediu", "RSI\n(14)", "vs SMA\n200 %", "Preț\ncurent", "Mon.", "Valoare\ninvestită", "Valoare\npiață", "Recomp.\nEarn", "Profit /\nPierdere", "Rand.\n%", "Pond.\n%"]
    fmt = {"Cantit.": f_shares, "Preț\nmediu": f_price, "RSI\n(14)": f_rsi, "vs SMA\n200 %": f_sma, "Preț\ncurent": f_price, "Valoare\ninvestită": f_num2, "Valoare\npiață": f_num2, "Recomp.\nEarn": f_earn, "Profit /\nPierdere": f_num2, "Rand.\n%": f_pct, "Pond.\n%": f_pct}
    styler = clean_table(disp, fmt).style.map(c_pnl, subset=["Profit /\nPierdere", "Rand.\n%", "vs SMA\n200 %"]).map(c_rsi, subset=["RSI\n(14)"])
    st.dataframe(styler, use_container_width=True, hide_index=True, height=400, column_config=compact_col_cfg(disp.columns))
    quick_del(df, req, CSV_PATH, "krk")

st.divider()
st.subheader("📜 Istoric Achiziții și Preț Mediu pe Monedă (BTC, ETH, XRP)")
if not KRK_HIST_CSV.exists():
    st.info("Încarcă raportul Kraken Ledgers (.csv) în pagina **📊 XTB   Kraken** -> **📥 Importă Kraken** pentru a popula istoricul achizițiilor pe date și calculul prețului mediu.")
else:
    kh_df = pd.read_csv(KRK_HIST_CSV).fillna("")
    if kh_df.empty:
        st.info("Nu există încă tranzacții de cumpărare înregistrate.")
    else:
        for col_k in ("Shares", "Price", "Cost_EUR"):
            kh_df[col_k] = pd.to_numeric(kh_df[col_k], errors="coerce").fillna(0.0)
        coins = sorted(kh_df["Ticker"].astype(str).unique().tolist())
        sel_coin = st.selectbox("Filtrează moneda:", ["Toate monedele"] + coins, key="sel_krk_coin")
        show_coins = coins if sel_coin == "Toate monedele" else [sel_coin]

        for tk_c in show_coins:
            sub_c = kh_df[kh_df["Ticker"] == tk_c].sort_values(by="Date", ascending=True).copy()
            tot_sh = float(sub_c["Shares"].sum())
            tot_cost = float(sub_c["Cost_EUR"].sum())
            avg_p = (tot_cost / tot_sh) if tot_sh > 0 else 0.0
            sh_fmt = f"{tot_sh:.8f}".rstrip("0").rstrip(".")

            st.markdown(f"#### 🪙 {tk_c} &nbsp;|&nbsp; Cantitate totală: **`{sh_fmt}`** &nbsp;|&nbsp; Preț mediu achiziție: **`{avg_p * er:,.2f} {tc}`** &nbsp;|&nbsp; Total investit: **`{tot_cost * er:,.2f} {tc}`**")
            disp_c = sub_c[["Date", "Shares", "Price", "Cost_EUR"]].copy()
            disp_c["Date"] = disp_c["Date"].astype(str)
            disp_c["Shares"] = disp_c["Shares"].apply(lambda x: f"{x:.8f}".rstrip("0").rstrip("."))
            disp_c["Price"] = disp_c["Price"].apply(lambda x: f"{x * er:,.2f} {tc}")
            disp_c["Cost_EUR"] = disp_c["Cost_EUR"].apply(lambda x: f"{x * er:,.2f} {tc}")
            disp_c.columns = ["Data cumpărării", "Cantitate cumpărată", f"Preț achiziție ({tc})", f"Sumă investită ({tc})"]
            st.dataframe(disp_c, use_container_width=True, hide_index=True)

st.subheader("Editare poziții (portfolio_kraken.csv)")
ed = st.data_editor(v.reindex(columns=req), num_rows="dynamic", use_container_width=True, key="ed_krk")
if st.button("Salvează modificările în portfolio_kraken.csv"):
    up = ed if cf == "Toate (Consolidat)" else pd.concat([df[df["Currency"] != cf].reindex(columns=req), ed], ignore_index=True)
    if not up.empty:
        ok = save_csv_permanent(up, CSV_PATH)
        st.cache_data.clear()
        st.success("Salvat permanent pe GitHub!" if ok else "Salvat local!")
