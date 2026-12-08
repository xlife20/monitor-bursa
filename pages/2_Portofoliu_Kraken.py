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

kh_df = pd.read_csv(KRK_HIST_CSV).fillna("") if KRK_HIST_CSV.exists() else pd.DataFrame(columns=["Ticker", "Date", "Shares", "Price", "Fee_EUR", "Cost_EUR"])
for col_k in ("Shares", "Price", "Fee_EUR", "Cost_EUR"):
    kh_df[col_k] = pd.to_numeric(kh_df[col_k], errors="coerce").fillna(0.0) if col_k in kh_df.columns else 0.0

dyn_coins = []
for tk_item in (df["Ticker"].astype(str).tolist() + kh_df["Ticker"].astype(str).tolist()):
    tk_clean = tk_item.strip()
    if tk_clean and tk_clean not in dyn_coins:
        dyn_coins.append(tk_clean)
if not dyn_coins:
    dyn_coins = ["BTC-EUR", "ETH-EUR", "XRP-EUR"]

tks = list(set(df["Ticker"].astype(str).unique().tolist() + dyn_coins))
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

def c_activ_drop(row):
    ret_val = float(row.get("Ret", 0.0))
    if ret_val <= -15.0:
        return "color: #00e676; font-weight: bold;"
    if ret_val <= -10.0:
        return "color: #ffd700; font-weight: bold;"
    return ""

if not v.empty:
    cols = ["Ticker", "Company", "Shares", "RSI", "SMA_Pct", "Buy Price", "Current Price", "Inv", "Mkt", "Div", "PnL", "Ret", "Wgt"]
    disp = v.reindex(columns=cols).copy()
    disp.columns = ["Tiker", "Monedă / Activ", "Cantit.", "RSI\n(14)", "vs SMA\n200 %", "Preț\nmediu", "Preț\ncurent", "Valoare\ninvestită", "Valoare\npiață", "Recomp.\nEarn", "Profit /\nPierdere", "Rand.\n%", "Pond.\n%"]
    fmt = {"Cantit.": f_shares, "RSI\n(14)": f_rsi, "vs SMA\n200 %": f_sma, "Preț\nmediu": f_price, "Preț\ncurent": f_price, "Valoare\ninvestită": f_num2, "Valoare\npiață": f_num2, "Recomp.\nEarn": f_earn, "Profit /\nPierdere": f_num2, "Rand.\n%": f_pct, "Pond.\n%": f_pct}
    activ_styles = pd.Series([c_activ_drop(r) for _, r in v.iterrows()], index=disp.index)
    styler = (
        clean_table(disp, fmt)
        .style.map(c_pnl, subset=["Profit /\nPierdere", "Rand.\n%", "vs SMA\n200 %"])
        .map(c_rsi, subset=["RSI\n(14)"])
        .apply(lambda _: activ_styles, subset=["Monedă / Activ"])
    )
    h_main = min((len(disp) + 1) * 35 + 8, 380)
    st.dataframe(styler, use_container_width=True, hide_index=True, height=h_main, column_config=compact_col_cfg(disp.columns))
    quick_del(df, req, CSV_PATH, "krk")
st.divider()
st.subheader("📜 Istoric Achiziții și Preț Mediu pe Monedă")

if "sel_krk_btn" not in st.session_state or st.session_state.sel_krk_btn not in dyn_coins:
    st.session_state.sel_krk_btn = dyn_coins[0]

icon_map = {"BTC-EUR": "₿ ", "ETH-EUR": "Ξ ", "XRP-EUR": "✕ "}
btn_cols = st.columns(len(dyn_coins))
for idx_b, tk_b in enumerate(dyn_coins):
    lbl_b = f"{icon_map.get(tk_b, '🪙 ')}{tk_b}"
    if btn_cols[idx_b].button(lbl_b, use_container_width=True, type="primary" if st.session_state.sel_krk_btn == tk_b else "secondary", key=f"btn_coin_{tk_b}"):
        st.session_state.sel_krk_btn = tk_b
        st.rerun()

sel_tk = st.session_state.sel_krk_btn
if not KRK_HIST_CSV.exists():
    st.info("Încarcă raportul Kraken Ledgers (.csv) în pagina **📊 XTB   Kraken** -> **📥 Importă Kraken** pentru a popula istoricul achizițiilor pe date.")
else:
    sub_c = kh_df[kh_df["Ticker"].astype(str).str.strip() == sel_tk].sort_values(by="Date", ascending=False).copy()
    if sub_c.empty:
        st.info(f"Nu există încă tranzacții de cumpărare înregistrate pentru **{sel_tk}**.")
    else:
        cur_p_eur = float(prices.get(sel_tk) or (df[df["Ticker"] == sel_tk]["Current Price"].iloc[0] if not df[df["Ticker"] == sel_tk].empty else 0.0))
        tot_sh = float(sub_c["Shares"].sum())
        tot_cost = float(sub_c["Cost_EUR"].sum())
        tot_fees = float(sub_c["Fee_EUR"].sum())
        avg_p = (tot_cost / tot_sh) if tot_sh > 0 else 0.0
        tot_val_now = tot_sh * cur_p_eur
        tot_pnl_coin = tot_val_now - tot_cost
        tot_ret_coin = (tot_pnl_coin / tot_cost * 100) if tot_cost > 0 else 0.0
        sh_fmt = f"{tot_sh:.8f}".rstrip("0").rstrip(".")

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric(f"Cantitate Totală {sel_tk}", sh_fmt)
        m2.metric("Preț Mediu Achiziție", f"{avg_p * er:,.4f} {tc}" if avg_p < 10 else f"{avg_p * er:,.2f} {tc}")
        m3.metric("Preț Curent Piață", f"{cur_p_eur * er:,.4f} {tc}" if cur_p_eur < 10 else f"{cur_p_eur * er:,.2f} {tc}")
        m4.metric("Total Comisioane", f"{tot_fees * er:,.2f} {tc}")
        m5.metric("Câștig / Pierdere Total", f"{tot_pnl_coin * er:+,.2f} {tc}", f"{tot_ret_coin:+.2f}%")

        sub_c["Valoare_Acum"] = sub_c["Shares"] * cur_p_eur
        sub_c["PnL_EUR"] = sub_c["Valoare_Acum"] - sub_c["Cost_EUR"]
        sub_c["Rand_Pct"] = np.where(sub_c["Cost_EUR"] > 0, (sub_c["PnL_EUR"] / sub_c["Cost_EUR"]) * 100, 0.0)

        disp_c = pd.DataFrame({
            "Data cumpărării": sub_c["Date"].astype(str),
            "Cantitate": sub_c["Shares"],
            f"Preț achiziție ({tc})": sub_c["Price"] * er,
            f"Comision ({tc})": sub_c["Fee_EUR"] * er,
            f"Sumă investită ({tc})": sub_c["Cost_EUR"] * er,
            f"Valoare actuală ({tc})": sub_c["Valoare_Acum"] * er,
            f"Câștig / Pierdere ({tc})": sub_c["PnL_EUR"] * er,
            "Randament %": sub_c["Rand_Pct"]
        })

        col_buy_p = f"Preț achiziție ({tc})"
        col_fee_v = f"Comision ({tc})"
        col_inv_v = f"Sumă investită ({tc})"
        col_cur_v = f"Valoare actuală ({tc})"
        col_pnl_v = f"Câștig / Pierdere ({tc})"

        fmt_c = {
            "Cantitate": f_shares,
            col_buy_p: f_price,
            col_fee_v: f_num2,
            col_inv_v: f_num2,
            col_cur_v: f_num2,
            col_pnl_v: lambda x: f"{float(x):+,.2f}",
            "Randament %": lambda x: f"{float(x):+.2f}%"
        }
        styler_c = clean_table(disp_c, fmt_c).style.map(c_pnl, subset=[col_pnl_v, "Randament %"])

        val_clr = "#00e676" if tot_val_now >= tot_cost else "#ff5252"
        sym_tc = "€" if tc == "EUR" else ("$" if tc == "USD" else "£")
        tot_cols = st.columns([1.25, 0.95, 1.25, 0.95, 1.2, 1.2, 1.2, 1.0])
        tot_cols[4].markdown(
            f"<div style='text-align:center;font-size:22px;font-weight:bold;color:#e0e0e0;margin-bottom:4px;'>{tot_cost * er:,.2f} {sym_tc}</div>",
            unsafe_allow_html=True
        )
        tot_cols[5].markdown(
            f"<div style='text-align:center;font-size:22px;font-weight:bold;color:{val_clr};margin-bottom:4px;'>{tot_val_now * er:,.2f} {sym_tc}</div>",
            unsafe_allow_html=True
        )

        h_sub = min((len(disp_c) + 1) * 35 + 8, 340)
        st.dataframe(styler_c, use_container_width=True, hide_index=True, height=h_sub)

        st.markdown(f"#### 🎯 Simulator Scădere Preț (-5% / -10%) & Optimizare Preț Mediu ({sel_tk})")
        avg_order_eur = float(sub_c["Cost_EUR"].mean())
        rec_sum_eur = round(min(max(avg_order_eur * 1.5, 25.0), 80.0), 0)

        sc_c1, sc_c2 = st.columns((2.5, 5.5))
        dca_amt_tc = sc_c1.number_input(f"Sumă ({tc}) [Recomandat: {rec_sum_eur * er:,.0f} {tc}]:", min_value=5.0, max_value=5000.0, value=float(round(rec_sum_eur * er, 0)), step=5.0, key=f"dca_amt_{sel_tk}")
        dca_amt_eur = dca_amt_tc / er
        sc_c2.markdown(f"<div style='padding-top:28px;font-size:15px;'>💡 <b>Recomandare:</b> Comanda ta medie este <b>{avg_order_eur * er:,.2f} {tc}</b>. Investind <b>{dca_amt_tc:,.2f} {tc}</b> (~1.5x comanda medie, inclusiv comision 0.40%), obții o scădere optimă a prețului mediu.</div>", unsafe_allow_html=True)

        sim_rows = []
        for drop_pct in (5, 10):
            target_p_eur = cur_p_eur * (1.0 - drop_pct / 100.0)
            net_fiat_eur = dca_amt_eur * (1.0 - 0.004)
            new_sh = (net_fiat_eur / target_p_eur) if target_p_eur > 0 else 0.0
            comb_sh = tot_sh + new_sh
            comb_cost = tot_cost + dca_amt_eur
            new_avg_eur = (comb_cost / comb_sh) if comb_sh > 0 else avg_p
            drop_avg_eur = new_avg_eur - avg_p
            drop_avg_pct = (drop_avg_eur / avg_p * 100.0) if avg_p > 0 else 0.0

            p_fmt = (lambda x: f"{x:,.4f}") if cur_p_eur < 10 else (lambda x: f"{x:,.2f}")
            sim_rows.append({
                "Scenariu Scădere": f"Scădere -{drop_pct}% față de prețul curent",
                f"Preț Țintă Cumpărare ({tc})": p_fmt(target_p_eur * er),
                f"Sumă Investită ({tc})": f"{dca_amt_tc:,.2f}",
                "Cantitate Nouă": f"{new_sh:.8f}".rstrip("0").rstrip("."),
                f"Preț Mediu Actual ({tc})": p_fmt(avg_p * er),
                f"Preț Mediu Nou ({tc})": p_fmt(new_avg_eur * er),
                f"Reducere Preț Mediu ({tc})": f"{drop_avg_eur * er:+,.2f} ({drop_avg_pct:+.2f}%)"
            })

        st.dataframe(pd.DataFrame(sim_rows), use_container_width=True, hide_index=True)

st.divider()
st.subheader("Editare poziții (portfolio_kraken.csv)")
ed = st.data_editor(v.reindex(columns=req), num_rows="dynamic", use_container_width=True, key="ed_krk")
if st.button("Salvează modificările în portfolio_kraken.csv"):
    up = ed if cf == "Toate (Consolidat)" else pd.concat([df[df["Currency"] != cf].reindex(columns=req), ed], ignore_index=True)
    if not up.empty:
        ok = save_csv_permanent(up, CSV_PATH)
        st.cache_data.clear()
        st.success("Salvat permanent pe GitHub!" if ok else "Salvat local!")
