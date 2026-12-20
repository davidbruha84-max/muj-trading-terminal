import streamlit as st
import pandas as pd
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta, timezone
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

st.set_page_config(page_title="AI Trading Terminál", page_icon="📈", layout="wide")

st.markdown("""
<style>
    .stApp { background-color: #0e1117; color: #fafafa; }
    div[data-testid="stMetric"] {
        background-color: #161b22;
        border: 1px solid #30363d;
        padding: 15px 20px;
        border-radius: 12px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
    }
    div[data-testid="stMetricLabel"] { color: #8b949e; font-size: 0.9rem; }
    div[data-testid="stMetricValue"] { font-size: 1.8rem; font-weight: 700; }
    .stButton > button { border-radius: 8px; font-weight: 600; }
</style>
""", unsafe_allow_html=True)

API_KEY = st.secrets["API_KEY"]
SECRET_KEY = st.secrets["SECRET_KEY"]
SUPABASE_URL = "https://gqpwioakdqhyqicgbgmi.supabase.co"
SUPABASE_KEY = st.secrets["SUPABASE_KEY"].strip()

headers = {
    "apikey": SUPABASE_KEY,
    "Content-Type": "application/json",
    "Prefer": "return=representation"
}

def nacti_nastaveni():
    res = requests.get(f"{SUPABASE_URL}/rest/v1/nastaveni?id=eq.1", headers=headers)
    if res.status_code != 200:
        st.error(f"Chyba databáze (kód {res.status_code}): {res.text}")
        st.stop()
    data = res.json()
    if not data:
        st.error("Tabulka 'nastaveni' je prázdná. Spusťte v Supabase Krok 2 (INSERT).")
        st.stop()
    return data[0]

cfg = nacti_nastaveni()

TICKER = cfg["ticker"]

trading_client = TradingClient(API_KEY, SECRET_KEY, paper=True)
data_client = StockHistoricalDataClient(API_KEY, SECRET_KEY)

col_title, col_status, col_btn = st.columns([3, 2, 1])
with col_title:
    st.markdown("## ⚡ AI Trading Terminál")
with col_status:
    if cfg["aktivni"]:
        st.success("🟢 BOT JE AKTIVNÍ")
    else:
        st.error("🔴 BOT JE POZASTAVEN")
with col_btn:
    if st.button("🔄 Obnovit", use_container_width=True):
        st.rerun()

ucet = trading_client.get_account()
aktualni_hodnota = float(ucet.equity)
vcerejsi_hodnota = float(ucet.last_equity)
zmena_usd = aktualni_hodnota - vcerejsi_hodnota
zmena_pct = (zmena_usd / vcerejsi_hodnota) * 100

c1, c2, c3, c4 = st.columns(4)
c1.metric("💰 Hodnota portfolia", f"${aktualni_hodnota:,.2f}")
c2.metric("📊 Dnešní zisk / ztráta", f"${zmena_usd:,.2f}", f"{zmena_pct:+.2f} %")
c3.metric("💵 Dostupná hotovost", f"${float(ucet.cash):,.2f}")
c4.metric("⚡ Intradenní kupní síla", f"${float(ucet.buying_power):,.2f}")

st.markdown("<br>", unsafe_allow_html=True)

tab_graf, tab_nastaveni, tab_historie = st.tabs([
    f"📈 Živý graf & Pozice ({TICKER})", 
    "🎛️ Ovládání & Strategie", 
    "🧠 Historie & Data AI"
])

with tab_graf:
    try:
        pozice = trading_client.get_open_position(TICKER)
        nerealizovany_zisk = float(pozice.unrealized_pl)
        p_col1, p_col2 = st.columns([3, 1])
        p_col1.info(f"📌 **Otevřená pozice:** {pozice.qty} ks **{TICKER}** | Aktuální zisk: **${nerealizovany_zisk:+.2f}**")
        if p_col2.button("🚨 Nouzově prodat vše", type="primary", use_container_width=True):
            trading_client.close_position(TICKER)
            st.success("Pozice uzavřena!")
            st.rerun()
    except Exception:
        st.caption(f"💤 Momentálně bez otevřené pozice. Bot čeká na pokles RSI pod {cfg['rsi_nakup']} a cenu pod VWAP.")

    start_cas = datetime.now(timezone.utc) - timedelta(minutes=150)
    bars = data_client.get_stock_bars(StockBarsRequest(symbol_or_symbols=[TICKER], timeframe=TimeFrame.Minute, start=start_cas)).df

    if not bars.empty:
        df = bars.reset_index()
        df['vwap'] = (df['volume'] * (df['high'] + df['low'] + df['close']) / 3).cumsum() / df['volume'].cumsum()
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        df['rsi'] = 100 - (100 / (1 + (gain / loss)))

        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.72, 0.28])
        fig.add_trace(go.Candlestick(
            x=df['timestamp'], open=df['open'], high=df['high'], low=df['low'], close=df['close'],
            name=TICKER, increasing_line_color='#00e676', decreasing_line_color='#ff5252'
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=df['timestamp'], y=df['vwap'], mode='lines', name='VWAP',
            line=dict(color='#ffab00', width=2, dash='dot')
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=df['timestamp'], y=df['rsi'], mode='lines', name='RSI (14)',
            line=dict(color='#40c4ff', width=2)
        ), row=2, col=1)

        fig.add_hline(y=cfg['rsi_nakup'], line_dash="dash", line_color="#00e676", row=2, col=1)
        fig.add_hline(y=70, line_dash="dot", line_color="#ff5252", row=2, col=1)

        fig.update_layout(
            template="plotly_dark", paper_bgcolor="#0e1117", plot_bgcolor="#161b22",
            xaxis_rangeslider_visible=False, height=520,
            margin=dict(l=10, r=10, t=20, b=10),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        st.plotly_chart(fig, use_container_width=True, theme=None)
    else:
        st.warning("Americká burza má nyní zavřeno. Graf se vykreslí po otevření trhu (15:30 SEČ).")

with tab_nastaveni:
    with st.form("nastaveni_form"):
        st.markdown("### 🔌 Hlavní spínače")
        sw1, sw2 = st.columns(2)
        aktivni = sw1.toggle("🟢 Povolit automatické obchodování", value=bool(cfg["aktivni"]))
        ai_filtr = sw2.toggle("🧠 AI Filtr signálů (Random Forest)", value=bool(cfg.get("ai_filtr", False)))
        
        st.divider()
        st.markdown("### 🎯 Parametry trhu a kapitálu")
        p1, p2 = st.columns(2)
        novy_ticker = p1.text_input("Obchodovaný titul (např. SPY, QQQ, NVDA)", value=cfg["ticker"]).upper().strip()
        nova_castka = p2.number_input("Velikost jedné pozice ($)", min_value=10.0, max_value=100000.0, value=float(cfg["castka_usd"]), step=100.0)
        
        st.divider()
        st.markdown("### 📐 Pravidla vstupu a výstupu")
        nove_rsi = st.slider("Nákupní hranice RSI (koupí, když 1min RSI spadne pod)", min_value=10, max_value=50, value=int(cfg["rsi_nakup"]))
        
        r1, r2 = st.columns(2)
        novy_tp = r1.number_input("Take-Profit – cílový zisk (%)", min_value=0.05, max_value=10.0, value=float(cfg["take_profit"]), step=0.05)
        novy_sl = r2.number_input("Stop-Loss – ochrana proti ztrátě (%)", min_value=0.05, max_value=10.0, value=float(cfg["stop_loss"]), step=0.05)
        
        st.markdown("<br>", unsafe_allow_html=True)
        if st.form_submit_button("💾 Uložit a okamžitě aplikovat nastavení", type="primary", use_container_width=True):
            nova_data = {
                "aktivni": aktivni, "ai_filtr": ai_filtr, "ticker": novy_ticker,
                "castka_usd": nova_castka, "rsi_nakup": nove_rsi,
                "take_profit": novy_tp, "stop_loss": novy_sl
            }
            requests.patch(f"{SUPABASE_URL}/rest/v1/nastaveni?id=eq.1", json=nova_data, headers=headers)
            st.success("✅ Nastavení uloženo! Bot ho převezme během 60 vteřin.")
            st.rerun()

with tab_historie:
    st.markdown("### 📋 Dokončené příkazy na burze (Alpaca)")
    orders = trading_client.get_orders(filter=GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=20))
    if orders:
        seznam = [{
            "Čas": o.filled_at.strftime("%d.%m. %H:%M") if o.filled_at else "-",
            "Akce": "🟢 NÁKUP" if o.side.value == "buy" else "🔴 PRODEJ",
            "Titul": o.symbol,
            "Cena ($)": round(float(o.filled_avg_price), 2) if o.filled_avg_price else 0,
            "Množství": o.filled_qty
        } for o in orders]
        st.dataframe(pd.DataFrame(seznam), use_container_width=True, hide_index=True)
    else:
        st.info("Zatím nebyly dokončeny žádné obchody.")

    st.divider()
    st.markdown("### 🧠 Deník zkušeností pro učení AI (Supabase)")
    ai_res = requests.get(f"{SUPABASE_URL}/rest/v1/obchody_ai?order=id.desc&limit=20", headers=headers)
    if ai_res.status_code == 200 and ai_res.json():
        st.dataframe(pd.DataFrame(ai_res.json()), use_container_width=True, hide_index=True)
    else:
        st.caption("Zatím prázdné – data se začnou automaticky plnit při pondělním obchodování.")
