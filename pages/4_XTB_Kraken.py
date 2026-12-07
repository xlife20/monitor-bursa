import streamlit as st
import pandas as pd
import numpy as np
import csv, io, hashlib
from pathlib import Path
from utils import save_csv_permanent, get_meta, fetch_data

st.set_page_config(page_title="XTB + Kraken", layout="wide")
BASE = Path(__file__).resolve().parent.parent
XTB_CSV = BASE / "portfolio.csv"
KRK_CSV = BASE / "portfolio_kraken.csv"
STATS_CSV = BASE / "summary_stats.csv"
IDS_CSV = BASE / "imported_ids.csv"
DIVS_CSV = BASE / "dividends_history.csv"
KRK_HIST_CSV = BASE / "kraken_history.csv"

st.markdown("<style>div[data-testid='stButton'] button p {font-size: 15px !important; font-weight: 700 !important;}</style>", unsafe_allow_html=True)

def gcol(r, i): return str(list(r)[i]).strip() if len(r) > i else ""
def clean_tk(t): return str(t).replace(".US", "").replace(".UK", ".L").replace(".ES", ".MC").replace(".IT", ".MI").strip()

def to_num(val):
    s = str(val).strip().replace(" ", "").replace("€", "").replace("$", "").replace("+", "")
    if "," in s and "." in s: s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s: s = s.replace(",", ".")
    try: return float(s)
    except ValueError: return None

def make_tx_id(prefix, r_list):
    raw = prefix + "|" + "|".join([str(x).strip() for x in r_list if str(x).strip() != ""])
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()

def load_seen_ids():
    if not IDS_CSV.exists(): return set()
    try:
        df = pd.read_csv(IDS_CSV).fillna("")
        return set(df["tx_id"].astype(str).tolist()) if "tx_id" in df.columns else set()
    except Exception:
        return set()

def save_seen_ids(ids_set):
    df_ids = pd.DataFrame({"tx_id": sorted(list(ids_set))})
    df_ids.to_csv(IDS_CSV, index=False)
    return save_csv_permanent(df_ids, IDS_CSV)

def load_divs_hist():
    cols = ["Year", "Date", "Ticker", "Company", "Gross", "Tax", "Net"]
    if DIVS_CSV.exists():
        try:
            df = pd.read_csv(DIVS_CSV).fillna("")
            for c in cols:
                if c not in df.columns: df[c] = ""
            return df[cols]
        except Exception: pass
    return pd.DataFrame(columns=cols)

def save_divs_hist(df_d):
    df_d.to_csv(DIVS_CSV, index=False)
    return save_csv_permanent(df_d, DIVS_CSV)

def load_stats():
    d = {"xtb_cash": 0.0, "xtb_closed_pnl": 0.0, "xtb_closed_divs": 0.0, "xtb_dep": 0.0, "xtb_with": 0.0, "xtb_inv_eur": 0.0, "xtb_base_mkt": 0.0, "krk_cash": 0.0, "krk_dep": 0.0, "krk_with": 0.0}
    if STATS_CSV.exists():
        try:
            for _, r in pd.read_csv(STATS_CSV).iterrows():
                if str(r.get("key", "")) in d: d[str(r.get("key"))] = float(r.get("val", 0.0))
        except Exception: pass
    if "_xtb_stats_mem" in st.session_state:
        d.update(st.session_state["_xtb_stats_mem"])
    return d

def save_stats(d):
    st.session_state["_xtb_stats_mem"] = dict(d)
    df_s = pd.DataFrame([{"key": k, "val": round(float(v), 4)} for k, v in d.items()])
    df_s.to_csv(STATS_CSV, index=False)
    return save_csv_permanent(df_s, STATS_CSV)

def parse_xtb_files(files_list, old_df, seen_ids=None):
    if seen_ids is None: seen_ids = set()
    divs, open_rows, sold_qty, new_div_rows = {}, [], {}, []
    tot_cpnl, tot_ff, has_ff, tot_dep, tot_with = 0.0, 0.0, False, 0.0, 0.0
    ov_mkt, ov_unr, has_ov = 0.0, 0.0, False
    new_count, skip_count = 0, 0

    old_divs_map = {}
    if not old_df.empty and "Ticker" in old_df.columns:
        for _, r in old_df.iterrows():
            tk_o = str(r.get("Ticker", "")).strip()
            if tk_o:
                old_divs_map[tk_o] = float(pd.to_numeric(r.get("Dividends EUR", 0.0), errors="coerce") or 0.0)

    for up_f in files_list:
        rows = []
        if up_f.name.lower().endswith(".xlsx"):
            xl = pd.ExcelFile(up_f)
            for sh in xl.sheet_names:
                for _, r in xl.parse(sh, header=None).fillna("").iterrows():
                    rows.append([str(x).strip() for x in r.tolist()])
        else:
            for r in csv.reader(io.StringIO(up_f.getvalue().decode("utf-8", errors="ignore"))):
                rows.append([str(x).strip() for x in r])

        mode = ""
        pidx, tidx, vidx, cidx, oidx, aidx, yidx, iidx, dtidx = 10, 1, 4, 7, 8, 5, 0, 1, 4

        for r in rows:
            if not r or all(x == "" for x in r): continue
            low, c0 = [x.lower() for x in r], gcol(r, 0).lower()

            for i, c in enumerate(low):
                if any(k in c for k in ("free funds", "fondos libres", "saldo libre", "margen libre")):
                    for nxt in r[i + 1:]:
                        v = to_num(nxt)
                        if v is not None: tot_ff += v; has_ff = True; break
            if len(r) > 2 and "open position value" in low:
                v = to_num(gcol(r, 2))
                if v is not None: ov_mkt += v; has_ov = True
            if len(r) > 2 and "open position profit" in low:
                v = to_num(gcol(r, 2))
                if v is not None: ov_unr += v; has_ov = True

            if "instrument" in low and "profit/loss" in low and "close time (utc)" in low:
                mode = "closed"
                for i, cn in enumerate(low):
                    if cn == "profit/loss": pidx = i
                    elif cn == "ticker": tidx = i
                    elif cn == "volume": vidx = i
                continue
            if "type" in low and "amount" in low and "comment" in low:
                mode = "cash"
                for i, cn in enumerate(low):
                    if cn == "type": yidx = i
                    elif cn == "instrument": iidx = i
                    elif cn == "ticker": tidx = i
                    elif cn == "time": dtidx = i
                    elif cn == "amount": aidx = i
                continue
            if "product" in low and "open price" in low and "volume" in low:
                mode = "open"
                for i, cn in enumerate(low):
                    if cn == "ticker": tidx = i
                    elif cn == "volume": vidx = i
                    elif cn == "current price": cidx = i
                    elif cn == "open price": oidx = i
                continue

            if mode == "closed":
                if c0.startswith("profit/loss") or c0.startswith("total"):
                    mode = ""
                    continue
                if c0 not in ("", "instrument"):
                    v = to_num(gcol(r, pidx))
                    if v is not None:
                        tx_id = make_tx_id("XTB_CLOSED", r)
                        if tx_id in seen_ids:
                            skip_count += 1
                        else:
                            seen_ids.add(tx_id)
                            new_count += 1
                            tot_cpnl += v
                            stk = clean_tk(gcol(r, tidx))
                            svol = to_num(gcol(r, vidx))
                            if stk and svol is not None and svol > 0:
                                sold_qty[stk] = sold_qty.get(stk, 0.0) + svol

            elif mode == "cash":
                if c0 == "total":
                    v = to_num(gcol(r, aidx))
                    if v is not None and v > 0: tot_ff += v; has_ff = True
                    mode = ""
                    continue
                ot, amt, tk = gcol(r, yidx).lower(), to_num(gcol(r, aidx)), clean_tk(gcol(r, tidx))
                if amt is None: continue
                is_dep = ot in ("deposit", "depósito", "deposito") and amt > 0
                is_wth = ot in ("withdrawal", "retirada", "retragere")
                is_div = bool(tk and any(k in ot for k in ("dividend", "withholding")))
                if is_dep or is_wth or is_div:
                    tx_id = make_tx_id("XTB_CASH", r)
                    if tx_id in seen_ids:
                        skip_count += 1
                        continue
                    seen_ids.add(tx_id)
                    new_count += 1
                    if is_dep: tot_dep += amt
                    elif is_wth: tot_with += abs(amt)
                    elif is_div:
                        divs[tk] = divs.get(tk, 0.0) + amt
                        dt_str = gcol(r, dtidx)[:10]
                        yr_str = dt_str[:4] if len(dt_str) >= 4 else "Altele"
                        comp_str = gcol(r, iidx) or tk
                        g_amt = amt if amt > 0 else 0.0
                        t_amt = abs(amt) if amt < 0 else 0.0
                        new_div_rows.append({"Year": yr_str, "Date": dt_str, "Ticker": tk, "Company": comp_str, "Gross": round(g_amt, 4), "Tax": round(t_amt, 4), "Net": round(amt, 4)})

            elif mode == "open":
                if c0 in ("account number", "total", "note"): mode = ""; continue
                if gcol(r, 0) in ("My Trades", "Investment Plan", "Investment Plans") and gcol(r, 4).upper() == "BUY":
                    rtk = gcol(r, tidx); tk = clean_tk(rtk)
                    if not tk or "CVR" in tk or "US931" in tk: continue
                    vol, bp = to_num(gcol(r, vidx)), to_num(gcol(r, oidx))
                    cp = to_num(gcol(r, cidx)) or bp
                    if vol is None or bp is None or vol <= 0: continue
                    m = old_df[old_df["Ticker"].astype(str) == tk] if not old_df.empty else pd.DataFrame()
                    if not m.empty: comp, sec, curr = str(next(iter(m["Company"]))), str(next(iter(m["Sector"]))), str(next(iter(m["Currency"])))
                    else:
                        comp, sec, curr = get_meta(tk)
                        if rtk.endswith(".UK"): curr = "USD" if any(x in tk for x in ("ISLN", "EGLN", "SGLD", "COPX")) else "GBP"
                    open_rows.append(dict(Ticker=tk, Company=comp, Sector=sec, Shares=vol, Buy=bp, Cur=cp, Currency=curr))

    if open_rows:
        odf = pd.DataFrame(open_rows)
        agg_list = []
        for tk, g in odf.groupby("Ticker", as_index=False):
            tot_v = float(g["Shares"].sum())
            rem_v = max(tot_v - sold_qty.get(tk, 0.0), 0.0)
            if rem_v > 1e-6:
                avg_b = float((g["Shares"] * g["Buy"]).sum() / tot_v)
                cur_p = float(g["Cur"].iloc[-1])
                tot_d = round(old_divs_map.get(tk, 0.0) + divs.get(tk, 0.0), 4)
                agg_list.append(dict(Ticker=tk, Company=g["Company"].iloc[0], Sector=g["Sector"].iloc[0], Shares=round(rem_v, 6), **{"Buy Price": round(avg_b, 4), "Current Price": round(cur_p, 4), "Currency": g["Currency"].iloc[0], "Dividends EUR": tot_d}))
        res_df = pd.DataFrame(agg_list)
    else:
        res_df = old_df.copy()
        if not res_df.empty and divs:
            res_df["Dividends EUR"] = res_df.apply(lambda r: round(float(pd.to_numeric(r.get("Dividends EUR", 0.0), errors="coerce") or 0.0) + divs.get(str(r["Ticker"]).strip(), 0.0), 4), axis=1)

    inve_out = round(ov_mkt - ov_unr, 2) if has_ov else None
    bmkt_out = round(ov_mkt, 2) if has_ov else None
    return res_df, (round(tot_ff, 2) if has_ff else None), tot_cpnl, sum(divs.values()), tot_dep, tot_with, inve_out, bmkt_out, new_count, skip_count, new_div_rows

def parse_krk_all(up_f):
    kdf = pd.read_csv(up_f)
    kdf.columns = kdf.columns.str.lower().str.strip()
    if not {"asset", "amount", "type"}.issubset(set(kdf.columns)):
        return pd.DataFrame(), None, 0.0, 0.0, pd.DataFrame()
    kdf["amount"] = pd.to_numeric(kdf["amount"], errors="coerce").fillna(0.0)
    kdf["fee"] = pd.to_numeric(kdf.get("fee", 0.0), errors="coerce").fillna(0.0)
    kdf["amountusd"] = pd.to_numeric(kdf.get("amountusd", 0.0), errors="coerce").fillna(0.0)
    kdf["type"] = kdf["type"].astype(str).str.lower().str.strip()
    m = {"XXBT": "BTC", "XBT": "BTC", "XETH": "ETH", "XXRP": "XRP", "XLTC": "LTC", "XXLM": "XLM", "XDOGE": "DOGE", "ZEUR": "EUR", "ZUSD": "USD", "ZGBP": "GBP"}
    kdf["norm"] = kdf["asset"].apply(lambda a: m.get(str(next(iter(str(a).strip().upper().split(".")))), str(next(iter(str(a).strip().upper().split("."))))))

    hold, cost, rew, kdep, kwth, buy_txs = {}, {}, {}, 0.0, 0.0, []
    ref = "refid" if "refid" in kdf.columns else ("txid" if "txid" in kdf.columns else None)

    for _, r in kdf.iterrows():
        a, t, amt, fee, uv = r["norm"], r["type"], float(r["amount"]), float(r["fee"]), abs(float(r["amountusd"]))
        dt_s = str(r.get("time", ""))[:16]
        if a == "EUR" and t == "deposit" and amt > 0:
            kdep += amt
        if a == "EUR" and t == "withdrawal":
            kwth += abs(amt)
        if a in {"EUR", "USD", "GBP"} or t in {"transfer", "rollover", "margin", "settle", "hybridearnwithdrawal", "hybridearndeposit"}:
            continue
        net = amt - fee
        hold[a] = hold.get(a, 0.0) + net
        if t == "deposit" and amt > 0 and uv > 0:
            c_eur = uv / 1.12
            cost[a] = cost.get(a, 0.0) + c_eur
            kdep += c_eur
            buy_txs.append({"Ticker": f"{a}-EUR", "Date": dt_s, "Shares": round(net, 8), "Price": round(c_eur / net, 4), "Fee_EUR": 0.0, "Cost_EUR": round(c_eur, 2)})
        if t in ("reward", "staking", "earn", "airdrop", "dividend") and net > 0:
            rew[a] = rew.get(a, 0.0) + (uv / 1.12 if uv > 0 else 0.0)

    if ref:
        for _, g in kdf.groupby(ref):
            cr = g[~g["norm"].isin({"EUR", "USD", "GBP"}) & g["type"].isin(("trade", "spend", "receive"))]
            fr = g[g["norm"].isin({"EUR", "USD", "GBP"}) & g["type"].isin(("trade", "spend", "receive"))]
            if not cr.empty and not fr.empty and float(cr["amount"].sum()) > 0:
                ca = str(next(iter(cr["norm"])))
                sh_gross = float(cr["amount"].sum())
                sh_b = float((cr["amount"] - cr["fee"]).sum())
                fiat_spent = abs(float(fr["amount"].sum()))
                fiat_fee = float(fr["fee"].sum())
                c_eur = fiat_spent + fiat_fee
                cost[ca] = cost.get(ca, 0.0) + c_eur
                dt_s = str(next(iter(cr["time"])))[:16] if "time" in cr.columns else ""
                if sh_b > 0:
                    exec_price = fiat_spent / sh_gross if sh_gross > 0 else (c_eur / sh_b)
                    fee_eur_val = fiat_fee if fiat_fee > 0 else (float(cr["fee"].sum()) * exec_price)
                    buy_txs.append({"Ticker": f"{ca}-EUR", "Date": dt_s, "Shares": round(sh_b, 8), "Price": round(exec_price, 4), "Fee_EUR": round(fee_eur_val, 4), "Cost_EUR": round(c_eur, 2)})

    tks_new = [f"{a}-EUR" for a, sh in hold.items() if sh > 1e-7]
    live_prices, _, _, _, _ = fetch_data(tks_new, ["EUR", "USD"]) if tks_new else ({}, {}, {}, {}, {})

    rows = []
    for a, sh in hold.items():
        if sh > 1e-7:
            tk_eur = f"{a}-EUR"
            avg_p = (cost.get(a, 0.0) / sh) if cost.get(a, 0.0) > 0 else 0.0
            cur_p = float(live_prices.get(tk_eur)) if live_prices.get(tk_eur) is not None else avg_p
            rows.append({
                "Ticker": tk_eur,
                "Company": get_meta(tk_eur)[0],
                "Sector": "Crypto",
                "Shares": round(sh, 8),
                "Buy Price": round(avg_p, 4),
                "Current Price": round(cur_p, 4),
                "Currency": "EUR",
                "Dividends EUR": round(rew.get(a, 0.0), 4)
            })

    er = kdf[kdf["norm"] == "EUR"]
    df_txs = pd.DataFrame(buy_txs) if buy_txs else pd.DataFrame(columns=["Ticker", "Date", "Shares", "Price", "Fee_EUR", "Cost_EUR"])
    return pd.DataFrame(rows), (round(float((er["amount"] - er["fee"]).sum()), 2) if not er.empty else None), round(kdep, 2), round(kwth, 2), df_txs

for k_ss in ("imp_x4", "imp_k4"):
    if k_ss not in st.session_state: st.session_state[k_ss] = False

n1, n2, n3, n4, n5 = st.columns(5)
if n1.button("⬅️ Meniu Principal", use_container_width=True): st.switch_page("app.py")
if n2.button("📈 Portofoliu XTB", use_container_width=True): st.switch_page("pages/1_Portofoliu_XTB.py")
if n3.button("🪙 Portofoliu Kraken", use_container_width=True): st.switch_page("pages/2_Portofoliu_Kraken.py")
if n4.button("👁️ Watchlist", use_container_width=True): st.switch_page("pages/3_Urmareste.py")
if n5.button("🔍 Analiză", use_container_width=True): st.switch_page("pages/5_Analiza.py")

if st.sidebar.button("🔄 Actualizează prețurile live"): st.cache_data.clear(); st.rerun()
st.markdown("<h1 style='text-align:center;margin-top:6px;margin-bottom:14px;'>XTB &nbsp;&nbsp; Kraken</h1>", unsafe_allow_html=True)

if "imp_msg" in st.session_state and st.session_state.imp_msg:
    st.info(st.session_state["imp_msg"])

tc, stats = st.sidebar.selectbox("Monedă raportare", ("EUR", "USD", "GBP")), load_stats()
req = ["Ticker", "Company", "Sector", "Shares", "Buy Price", "Current Price", "Currency", "Dividends EUR"]

def read_port(csv_p, is_xtb=False):
    if not csv_p.exists(): return 0.0, 0.0, 0.0, 0.0, {"EUR": 1.08, "USD": 1.0, "GBP": 1.27}
    df = pd.read_csv(csv_p).fillna("")
    df = df[df["Ticker"].astype(str).str.strip() != ""].copy()
    if df.empty: return 0.0, 0.0, 0.0, 0.0, {"EUR": 1.08, "USD": 1.0, "GBP": 1.27}
    is_wknd = pd.Timestamp.now(tz="Europe/Madrid").weekday() >= 5
    tks_live = [] if (is_xtb and is_wknd) else df["Ticker"].astype(str).unique().tolist()
    prices, _, _, _, fx = fetch_data(tks_live, list(set(df["Currency"].astype(str).unique().tolist() + ["EUR", "USD", "GBP"])))
    for c in ("Shares", "Buy Price", "Current Price", "Dividends EUR"): df[c] = pd.to_numeric(df.get(c, 0.0), errors="coerce").fillna(0.0).astype(float)
    df["Live_P"] = np.where(df["Ticker"].map(prices).notna(), df["Ticker"].map(prices), df["Current Price"]).astype(float)
    tr = fx.get(tc, 1.0); mult = pd.to_numeric(df["Currency"].map(fx), errors="coerce").fillna(1.0).astype(float) / tr
    return float((df["Shares"] * df["Buy Price"] * mult).sum()), float((df["Shares"] * df["Current Price"] * mult).sum()), float((df["Shares"] * df["Live_P"] * mult).sum()), float((df["Dividends EUR"] * (fx.get("EUR", 1.08) / tr)).sum()), fx

_, x_csv_base, x_csv_live, x_odivs, fx = read_port(XTB_CSV, is_xtb=True)
k_inv, _, k_mkt, k_earn, _ = read_port(KRK_CSV, is_xtb=False)
er = fx.get("EUR", 1.08) / fx.get(tc, 1.0)
ratio = (x_csv_live / x_csv_base) if x_csv_base > 0 else 1.0
x_inv, x_mkt = stats["xtb_inv_eur"] * er, (stats["xtb_base_mkt"] * er) * ratio
x_unr = x_mkt - x_inv
x_cash = stats["xtb_cash"] * er
x_cpnl, x_tdivs = stats["xtb_closed_pnl"] * er, x_odivs + stats["xtb_closed_divs"] * er
x_dep, x_with = stats["xtb_dep"] * er, stats["xtb_with"] * er
x_net_dep = x_dep - x_with
x_reinv = max(x_inv - x_net_dep, 0.0)
x_val_cont = x_mkt + x_cash

k_cash = stats["krk_cash"] * er
k_unr = k_mkt - k_inv
k_val_cont = k_mkt + k_cash
k_dep = max(stats["krk_dep"] * er, k_inv + k_cash)
k_with = stats["krk_with"] * er
k_net_dep = k_dep - k_with

def render_html_tbl(cols_list):
    ths = "".join([f"<th title='{tip}' style='border:1px solid #333;padding:8px 3px;text-align:center;font-weight:bold;background:#1e222d;color:#fff;font-size:14px;line-height:1.25;cursor:help;'>{lbl}</th>" for lbl, _, tip in cols_list])
    tds = "".join([f"<td title='{tip}' style='border:1px solid #333;padding:10px 3px;text-align:center;font-weight:bold;font-size:16px;color:{('#00e676' if str(val).startswith('+') else ('#ff5252' if str(val).startswith('-') else '#e0e0e0'))};'>{val}</td>" for _, val, tip in cols_list])
    st.markdown(f"<table style='width:100%;border-collapse:collapse;table-layout:fixed;margin-bottom:12px;'><thead><tr>{ths}</tr></thead><tbody><tr>{tds}</tr></tbody></table>", unsafe_allow_html=True)

hx1, hx2 = st.columns((6.8, 1.2))
hx1.subheader("📈 Portofoliu XTB")
if hx2.button("📥 Importă XTB", use_container_width=True): st.session_state.imp_x4 = not st.session_state.imp_x4; st.session_state.imp_k4 = False

if st.session_state.imp_x4:
    with st.container(border=True):
        f_xtb = st.file_uploader("Încarcă rapoarte XTB (.xlsx sau .csv):", type=["xlsx", "csv"], accept_multiple_files=True, key="s_xtb")
        if f_xtb and st.button("Procesează și Actualizează XTB", type="primary"):
            try:
                old_x = pd.read_csv(XTB_CSV).fillna("") if XTB_CSV.exists() else pd.DataFrame(columns=req)
                seen = load_seen_ids()
                ndf, ff, cpnl, cdiv, dep, wth, inve, bmkt, n_new, n_skip, new_divs = parse_xtb_files(f_xtb, old_x, seen)
                if not ndf.empty:
                    ndf.reindex(columns=req).to_csv(XTB_CSV, index=False)
                    save_csv_permanent(ndf.reindex(columns=req), XTB_CSV)
                save_seen_ids(seen)
                if new_divs:
                    old_dh = load_divs_hist()
                    comb_dh = pd.concat([old_dh, pd.DataFrame(new_divs)], ignore_index=True)
                    save_divs_hist(comb_dh)
                if ff is not None: stats["xtb_cash"] = ff
                if inve is not None: stats["xtb_inv_eur"] = inve
                if bmkt is not None: stats["xtb_base_mkt"] = bmkt
                stats["xtb_closed_pnl"] = round(stats.get("xtb_closed_pnl", 0.0) + cpnl, 2)
                stats["xtb_closed_divs"] = round(stats.get("xtb_closed_divs", 0.0) + cdiv, 2)
                stats["xtb_dep"] = round(stats.get("xtb_dep", 0.0) + dep, 2)
                stats["xtb_with"] = round(stats.get("xtb_with", 0.0) + wth, 2)
                save_stats(stats)
                st.session_state.imp_msg = f"✅ Import XTB finalizat: {n_new} tranzacții noi adăugate | {n_skip} tranzacții duplicate ignorate."
                st.session_state.imp_x4 = False; st.cache_data.clear(); st.rerun()
            except Exception as err:
                st.error(f"Eroare la procesare XTB: {type(err).__name__}: {err}")

        with st.expander("⚠️ Opțiuni avansate: Resetare istoric XTB la 0", expanded=False):
            confirm_rst = st.checkbox("Confirm că vreau să resetez DOAR totalurile XTB la 0.00 (Kraken rămâne neatins)", key="chk_rst_xtb")
            if st.button("🗑️ Confirmă Resetarea XTB la 0", disabled=not confirm_rst, key="btn_rst_xtb"):
                new_stats = {k: (0.0 if k.startswith("xtb_") else v) for k, v in stats.items()}
                save_stats(new_stats)
                save_seen_ids(set())
                save_divs_hist(pd.DataFrame(columns=["Year", "Date", "Ticker", "Company", "Gross", "Tax", "Net"]))
                if XTB_CSV.exists():
                    df_x_rst = pd.read_csv(XTB_CSV).fillna("")
                    df_x_rst["Dividends EUR"] = 0.0
                    df_x_rst.to_csv(XTB_CSV, index=False)
                    save_csv_permanent(df_x_rst, XTB_CSV)
                st.session_state.imp_msg = "🗑️ Istoricul XTB a fost resetat complet la 0.00 (Kraken a rămas intact). Acum poți încărca raportul complet XTB!"
                st.session_state.imp_x4 = False; st.cache_data.clear(); st.rerun()

render_html_tbl([
    ("1. Total<br>Depus", f"{x_dep:,.2f}", "Toate depunerile efectuate în contul XTB"),
    ("2. Total<br>Retras", f"-{x_with:,.2f}", "Bani scoși deja din contul XTB în bancă"),
    ("3. Capital<br>Net", f"{x_net_dep:,.2f}", "Depuneri minus retrageri"),
    ("4. Profit<br>Vânzări", f"{x_cpnl:+,.2f}", "Profit sau pierdere din poziții închise"),
    ("5. Dividende<br>& Dobânzi", f"{x_tdivs:+,.2f}", "Dividende încasate net"),
    ("6. Profit<br>Reinvestit", f"{x_reinv:+,.2f}", "Profit reinvestit în poziții active"),
    ("7. Profit<br>Nerealizat", f"{x_unr:+,.2f}", "Profitul sau pierderea pozițiilor deschise"),
    ("8. Fonduri<br>Libere", f"{x_cash:,.2f}", "Numerar disponibil în cont"),
    ("9. Total<br>Investit", f"{x_inv:,.2f}", "Costul de achiziție al pozițiilor deschise"),
    ("10. Valoare<br>Portofoliu", f"{x_mkt:,.2f}", "Valoarea de piață a pozițiilor deschise"),
    ("11. Valoare<br>Cont", f"{x_val_cont:,.2f}", "Valoare portofoliu plus fonduri libere")
])

st.divider()
hk1, hk2 = st.columns((6.8, 1.2))
hk1.subheader("🪙 Portofoliu Kraken")
if hk2.button("📥 Importă Kraken", use_container_width=True): st.session_state.imp_k4 = not st.session_state.imp_k4; st.session_state.imp_x4 = False

if st.session_state.imp_k4:
    with st.container(border=True):
        f_krk = st.file_uploader("Încarcă raport Kraken Ledgers (.csv):", type=["csv"], key="s_krk")
        if f_krk and st.button("Procesează și Actualizează Kraken", type="primary"):
            kdf, kcash, kdep, kwth, df_ktx = parse_krk_all(f_krk)
            if not kdf.empty:
                kdf.reindex(columns=req).to_csv(KRK_CSV, index=False)
                save_csv_permanent(kdf.reindex(columns=req), KRK_CSV)
            if not df_ktx.empty:
                df_ktx.to_csv(KRK_HIST_CSV, index=False)
                save_csv_permanent(df_ktx, KRK_HIST_CSV)
            if kcash is not None: stats["krk_cash"] = kcash
            if kdep > 0: stats["krk_dep"] = kdep
            if kwth > 0: stats["krk_with"] = kwth
            save_stats(stats)
            st.session_state.imp_msg = "✅ Portofoliul Kraken a fost actualizat corect din raportul CSV!"
            st.session_state.imp_k4 = False; st.cache_data.clear(); st.rerun()

render_html_tbl([
    ("1. Total<br>Depus", f"{k_dep:,.2f}", "Total depuneri Kraken"),
    ("2. Total<br>Retras", f"-{k_with:,.2f}", "Total retrageri Kraken"),
    ("3. Capital<br>Net", f"{k_net_dep:,.2f}", "Depuneri minus retrageri"),
    ("4. Câștig<br>Staking/Earn", f"{k_earn:+,.2f}", "Recompense Earn / Staking"),
    ("5. Profit<br>Nerealizat", f"{k_unr:+,.2f}", "Profitul sau pierderea pozițiilor crypto"),
    ("6. Fonduri<br>Libere", f"{k_cash:,.2f}", "Numerar EUR disponibil în Kraken"),
    ("7. Total<br>Investit", f"{k_inv:,.2f}", "Costul de achiziție crypto"),
    ("8. Valoare<br>Portofoliu", f"{k_mkt:,.2f}", "Valoarea de piață crypto"),
    ("9. Valoare<br>Cont", f"{k_val_cont:,.2f}", "Valoare portofoliu plus cash")
])

st.divider()
st.subheader("💰 Dividende Încasate pe Ani și Companii (XTB)")
dh_df = load_divs_hist()
if dh_df.empty:
    st.info("Nu există încă dividende salvate în istoric. Apasă pe **📥 Importă XTB** și încarcă raportul XTB pentru a popula tabelul.")
else:
    dh_df["Year"] = dh_df["Year"].astype(str).str.strip()
    for col_n in ("Gross", "Tax", "Net"):
        dh_df[col_n] = pd.to_numeric(dh_df[col_n], errors="coerce").fillna(0.0)
    years_avail = sorted([y for y in dh_df["Year"].unique() if y and y != "nan"], reverse=True)
    c_yr1, c_yr2 = st.columns((2, 6))
    sel_yr = c_yr1.selectbox("Selectează Anul:", ["Toți anii"] + years_avail, key="sel_div_year")
    sub_dh = dh_df if sel_yr == "Toți anii" else dh_df[dh_df["Year"] == sel_yr]

    tot_gross = float(sub_dh["Gross"].sum()) * er
    tot_tax = float(sub_dh["Tax"].sum()) * er
    tot_net = float(sub_dh["Net"].sum()) * er
    c_yr2.markdown(f"<div style='padding-top:28px;font-size:17px;'><b>Total {sel_yr}:</b> &nbsp; Brut: <span style='color:#e0e0e0;'>{tot_gross:,.2f} {tc}</span> &nbsp;|&nbsp; Impozit reținut: <span style='color:#ff5252;'>-{tot_tax:,.2f} {tc}</span> &nbsp;|&nbsp; Net încasat: <span style='color:#00e676;font-weight:bold;'>+{tot_net:,.2f} {tc}</span></div>", unsafe_allow_html=True)

    grp = sub_dh.groupby(["Ticker", "Company"], as_index=False).agg(
        Plati=("Gross", lambda s: int((s > 0).sum())),
        Brut=("Gross", "sum"),
        Impozit=("Tax", "sum"),
        Net=("Net", "sum")
    )
    grp["Brut"] = (grp["Brut"] * er).round(2)
    grp["Impozit"] = (grp["Impozit"] * er).round(2)
    grp["Net"] = (grp["Net"] * er).round(2)
    grp = grp.sort_values(by="Net", ascending=False).reset_index(drop=True)
    grp.columns = ["Tiker", "Companie", "Nr. Plăți", f"Brut ({tc})", f"Impozit ({tc})", f"Net Încasat ({tc})"]
        st.caption("Apasă pe un rând din tabel pentru a vedea fiecare dată la care ai primit dividend, suma încasată și totalul.")
    ev_div = st.dataframe(
        grp,
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="tbl_divs_summary"
    )

    if ev_div.selection.rows:
        sel_idx = ev_div.selection.rows[0]
        sel_tk = grp.iloc[sel_idx]["Tiker"]
        sel_comp = grp.iloc[sel_idx]["Companie"]

        det_df = sub_dh[sub_dh["Ticker"] == sel_tk].copy()
        det_daily = det_df.groupby("Date", as_index=False).agg(
            Brut=("Gross", "sum"),
            Impozit=("Tax", "sum"),
            Net=("Net", "sum")
        )
        det_daily["Brut"] = (det_daily["Brut"] * er).round(2)
        det_daily["Impozit"] = (det_daily["Impozit"] * er).round(2)
        det_daily["Net"] = (det_daily["Net"] * er).round(2)
        det_daily = det_daily.sort_values(by="Date", ascending=False).reset_index(drop=True)

        t_brut = round(float(det_daily["Brut"].sum()), 2)
        t_imp = round(float(det_daily["Impozit"].sum()), 2)
        t_net = round(float(det_daily["Net"].sum()), 2)
        nr_plati = len(det_daily)
        medie_net = round(t_net / nr_plati, 2) if nr_plati > 0 else 0.0

        det_daily.columns = ["Data Plății", f"Brut ({tc})", f"Impozit ({tc})", f"Net Încasat ({tc})"]
        tot_row = pd.DataFrame([{
            "Data Plății": f"TOTAL ({nr_plati} plăți)",
            f"Brut ({tc})": t_brut,
            f"Impozit ({tc})": t_imp,
            f"Net Încasat ({tc})": t_net
        }])
        det_final = pd.concat([det_daily, tot_row], ignore_index=True)

        with st.container(border=True):
            st.markdown(f"#### 📅 Istoric plăți dividende: **{sel_tk}** — {sel_comp} ({sel_yr})")
            mc1, mc2, mc3, mc4, mc5 = st.columns(5)
            mc1.metric("Nr. Plăți", f"{nr_plati}")
            mc2.metric("Total Brut", f"{t_brut:,.2f} {tc}")
            mc3.metric("Total Impozit", f"-{t_imp:,.2f} {tc}")
            mc4.metric("Total Net Încasat", f"+{t_net:,.2f} {tc}")
            mc5.metric("Medie Net / Plată", f"{medie_net:,.2f} {tc}")
            st.dataframe(det_final, use_container_width=True, hide_index=True)

