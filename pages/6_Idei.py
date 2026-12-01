import streamlit as st
import pandas as pd
import numpy as np
from utils import fetch_data, fetch_annual_dividends, fetch_fundamentals, get_meta, c_pnl, c_rsi, f_price, f_rsi, f_sma, f_pct, clean_table, compact_col_cfg

st.set_page_config(page_title="Idei & Screener", layout="wide")
st.markdown("<style>div[data-testid='stButton'] button p {font-size: 15px !important; font-weight: 700 !important;}</style>", unsafe_allow_html=True)

if st.button("⬅️ Meniu Principal"):
    st.switch_page("app.py")

st.markdown("<h1 style='text-align:center;margin-top:6px;'>💡 Idei & Screener Automat (XTB)</h1>", unsafe_allow_html=True)
st.caption("Filtrare automată pe acțiuni și ETF-uri UCITS disponibile pe XTB (strict informativă).")

if st.sidebar.button("🔄 Actualizează datele live"):
    st.cache_data.clear()
    st.rerun()

# Listă curățată: doar acțiuni mari & ETF-uri UCITS disponibile pe XTB Europa/Spania
UNIVERS_ACTIUNI = [
    "MO", "TGT", "KMB", "FRT", "KO", "PG", "JNJ", "TROW", "CVX", "VZ",
    "XOM", "ABBV", "PEP", "MCD", "O", "ADM", "BMY", "PFE", "UPS", "TXN",
    "BATS.L", "ULVR.L", "SHEL.L", "RIO.L",
    "ALV.DE", "DTE.DE", "FUSD.DE",
    "SAN.MC", "IBE.MC", "ITX.MC", "BBVA.MC", "REP.MC"
]

f1, f2, f3 = st.columns(3)
rsi_prag = f1.slider("Prag maxim RSI (și Preț < SMA 200)", 20, 55, 40)
div_prag = f2.slider("Prag minim Dividend AN %", 1.0, 8.0, 4.0, step=0.5)
pe_prag = f3.slider("Prag maxim P/E Ratio", 5, 25, 15)
with st.spinner("Se analizează piața live..."):
    prices, changes, rsim, smam, _ = fetch_data(UNIVERS_ACTIUNI, ["EUR", "USD", "GBP"])
    adiv = fetch_annual_dividends(UNIVERS_ACTIUNI)
    pe_map, lo_map, hi_map = fetch_fundamentals(UNIVERS_ACTIUNI)

    rows = []
    for tk in UNIVERS_ACTIUNI:
        p = prices.get(tk)
        if p is None or pd.isna(p):
            continue
        comp, sec, curr = get_meta(tk)
        rsi_v = rsim.get(tk, np.nan)
        sma_v = smam.get(tk, np.nan)
        sma_pct = ((p - sma_v) / sma_v * 100) if (pd.notna(sma_v) and sma_v != 0) else np.nan
        div_sh = adiv.get(tk, 0.0)
        div_y = (div_sh / p * 100) if (p > 0 and div_sh > 0) else 0.0
        pe_str = pe_map.get(tk, "")
        try:
            pe_num = float(pe_str) if pe_str else np.nan
        except ValueError:
            pe_num = np.nan

        rows.append({
            "Tiker": tk,
            "Companie": comp,
            "Mon.": curr,
            "Sector": sec,
            "Preț\ncurent": p,
            "Min 52\nsăpt.": lo_map.get(tk, np.nan),
            "Max 52\nsăpt.": hi_map.get(tk, np.nan),
            "P/E\nRatio": pe_str,
            "PE_num": pe_num,
            "Divid.\n/ Acț.": div_sh,
            "Divid.\nAN %": div_y,
            "RSI\n(14)": rsi_v,
            "vs SMA\n200 %": sma_pct,
            "Var.\nazi %": changes.get(tk, np.nan)
        })

    df_all = pd.DataFrame(rows)

fyoc = lambda x: "" if (pd.isna(x) or x == "" or float(x) <= 0) else f"{float(x):.2f}%"
f_avg = lambda x: "" if (pd.isna(x) or x == "" or float(x) <= 0) else f_price(x)

def zebra_rows(row):
    bg = "#1c212e" if row.name % 2 == 1 else "#131722"
    return [f"background-color: {bg}"] * len(row)

def afiseaza_tabel_screener(sub_df):
    if sub_df.empty:
        st.info("Nicio acțiune din listă nu îndeplinește acest criteriu în acest moment.")
        return
    cols_show = ["Tiker", "Companie", "Mon.", "Sector", "Preț\ncurent", "Min 52\nsăpt.", "Max 52\nsăpt.", "P/E\nRatio", "Divid.\n/ Acț.", "Divid.\nAN %", "RSI\n(14)", "vs SMA\n200 %", "Var.\nazi %"]
    disp = sub_df.reindex(columns=cols_show).reset_index(drop=True)
    fmt = {"Preț\ncurent": f_price, "Min 52\nsăpt.": f_price, "Max 52\nsăpt.": f_price, "Divid.\n/ Acț.": f_avg, "Divid.\nAN %": fyoc, "RSI\n(14)": f_rsi, "vs SMA\n200 %": f_sma, "Var.\nazi %": f_pct}
    styler = (
        clean_table(disp, fmt)
        .style
        .apply(zebra_rows, axis=1)
        .map(c_pnl, subset=["vs SMA\n200 %", "Var.\nazi %"])
        .map(c_rsi, subset=["RSI\n(14)"])
    )
    st.dataframe(styler, use_container_width=True, hide_index=True, column_config=compact_col_cfg(disp.columns))

if not df_all.empty:
    st.subheader(f"📉 1. Supravândute Tehnic (RSI ≤ {rsi_prag} & Preț sub SMA 200)")
    df_rsi = df_all[(df_all["RSI\n(14)"] <= rsi_prag) & (df_all["vs SMA\n200 %"] < 0)].sort_values(by="RSI\n(14)", ascending=True)
    afiseaza_tabel_screener(df_rsi)

    st.divider()
    st.subheader(f"💰 2. Dividende Ridicate (Randament AN ≥ {div_prag:.1f}%)")
    df_div = df_all[df_all["Divid.\nAN %"] >= div_prag].sort_values(by="Divid.\nAN %", ascending=False)
    afiseaza_tabel_screener(df_div)

    st.divider()
    st.subheader(f"⚖️ 3. Evaluare Scăzută (P/E Ratio ≤ {pe_prag})")
    df_pe = df_all[(df_all["PE_num"] > 0) & (df_all["PE_num"] <= pe_prag)].sort_values(by="PE_num", ascending=True)
    afiseaza_tabel_screener(df_pe)
