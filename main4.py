import streamlit as st
import pandas as pd
from dotenv import load_dotenv
import os
import requests
from datetime import datetime

# =====================================================
# A. ENV + API CONFIG
# =====================================================
load_dotenv()
TOKEN = os.getenv("token")
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json",
    "Content-Type": "application/json"
}
SPOT_API_URL = "https://api.upstox.com/v3/market-quote/ltp"
OPTION_API_URL = "https://api.upstox.com/v3/market-quote/option-greek"
LOG_FILE = "trade_log.csv"
PORTFOLIO_FILE = "portfolio.csv"
INITIAL_CAPITAL = 1000000  # 10 lakhs

# =====================================================
# B. CUSTOM UI STYLING
# =====================================================
st.set_page_config(page_title="Pro Options Terminal", layout="wide")

st.markdown("""
    <style>
    .option-row {
        border: 1px solid #464b5d;
        border-radius: 10px;
        padding: 15px;
        margin-bottom: 10px;
        background-color: #0e1117;
        transition: transform 0.2s;
    }
    .option-row:hover {
        border-color: #31333f;
        background-color: #161a24;
    }
    .atm-row {
        border: 2px solid #f63366 !important;
        background-color: #1e1014 !important;
    }
    .price-text {
        font-size: 1.1rem;
        font-weight: bold;
        color: #ffffff;
    }
    .strike-text {
        font-size: 1.2rem;
        font-weight: 800;
        color: #fffd82;
        text-align: center;
    }
    .profit {
        color: #00ff00;
        font-weight: bold;
    }
    .loss {
        color: #ff4b4b;
        font-weight: bold;
    }
    .portfolio-card {
        background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
        border-radius: 15px;
        padding: 20px;
        margin: 10px 0;
        box-shadow: 0 4px 6px rgba(0,0,0,0.3);
    }
    </style>
    """, unsafe_allow_html=True)

# =====================================================
# C. HELPER FUNCTIONS
# =====================================================
@st.cache_data(ttl=2)
def get_spot_ltp(instrument_key: str):
    try:
        r = requests.get(SPOT_API_URL, params={"instrument_key": instrument_key}, headers=HEADERS, timeout=3)
        data = r.json()
        if data.get("status") == "success":
            return list(data["data"].values())[0]["last_price"]
    except Exception: return None

@st.cache_data(ttl=2)
def get_options_batch(instrument_keys: list[str]):
    if not instrument_keys: return {}
    try:
        r = requests.get(OPTION_API_URL, params={"instrument_key": ",".join(instrument_keys)}, headers=HEADERS, timeout=5)
        data = r.json()
        return data["data"] if data.get("status") == "success" else {}
    except Exception: return {}

@st.cache_data(ttl=2)
def get_single_option_price(instrument_key: str):
    """Get live price for a single option - with better error handling"""
    try:
        r = requests.get(OPTION_API_URL, params={"instrument_key": instrument_key}, headers=HEADERS, timeout=3)
        data = r.json()
        if data.get("status") == "success" and data.get("data"):
            option_data = list(data["data"].values())[0]
            return option_data.get("last_price", None)
    except Exception:
        pass
    return None

@st.cache_data
def load_instruments():
    return pd.read_csv("companies_only.csv") if os.path.exists("companies_only.csv") else pd.DataFrame()

def save_trade_to_csv(trade_data):
    df_new = pd.DataFrame([trade_data])
    df_new.to_csv(LOG_FILE, mode='a', header=not os.path.exists(LOG_FILE), index=False)

def load_portfolio():
    if os.path.exists(PORTFOLIO_FILE):
        return pd.read_csv(PORTFOLIO_FILE)
    return pd.DataFrame(columns=["symbol", "strike", "type", "quantity", "buy_price", "instrument_key", "buy_time"])

def save_portfolio(portfolio_df):
    portfolio_df.to_csv(PORTFOLIO_FILE, index=False)

def add_to_portfolio(symbol, strike, opt_type, price, instrument_key, lot_size):
    """Add position to portfolio - lot_size is the actual quantity"""
    portfolio_df = load_portfolio()
    new_position = pd.DataFrame([{
        "symbol": symbol,
        "strike": strike,
        "type": opt_type,
        "quantity": lot_size,  # This is the actual number of contracts
        "buy_price": price,
        "instrument_key": instrument_key,
        "buy_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }])
    portfolio_df = pd.concat([portfolio_df, new_position], ignore_index=True)
    save_portfolio(portfolio_df)

def remove_from_portfolio(index):
    portfolio_df = load_portfolio()
    portfolio_df = portfolio_df.drop(index).reset_index(drop=True)
    save_portfolio(portfolio_df)

# =====================================================
# D. DATA PROCESSING
# =====================================================
df = load_instruments()
if df.empty:
    st.error("Instrument CSV not found.")
    st.stop()

df["name"] = df["name"].astype(str).str.strip()
companies = sorted(df["name"].unique())

# =====================================================
# SIDEBAR NAVIGATION
# =====================================================
st.sidebar.title("🎯 Navigation")
page = st.sidebar.radio("Go to", ["📊 Trading Terminal", "💼 Portfolio"])

# Manual refresh button in sidebar
st.sidebar.divider()
if st.sidebar.button("🔄 Refresh Data", key="manual_refresh", width="stretch"):
    st.cache_data.clear()  # Clear cache to force fresh data
    st.rerun()

# =====================================================
# PAGE 1: TRADING TERMINAL
# =====================================================
if page == "📊 Trading Terminal":
    col1, col2 = st.columns([4, 1])
    with col1:
        st.title("🚀 Pro Options Terminal")
    with col2:
        st.markdown("&nbsp;")
        if st.button("🔄 Refresh", key="refresh_terminal", width="stretch"):
            st.cache_data.clear()
            st.rerun()
    
    selected_company = st.selectbox("Select Asset", companies)
    company_df = df[df["name"] == selected_company]
    expiry = st.selectbox("Expiry Date", sorted(company_df["expiry"].unique()))
    company_df = company_df[company_df["expiry"] == expiry]

    underlying_key = company_df["underlying_key"].dropna().unique()[0]
    spot_price = get_spot_ltp(underlying_key)

    if spot_price is None:
        st.warning("⚠️ Spot price not available yet. Waiting for data...")
        st.stop()

    st.metric(label=f"{selected_company} LIVE", value=f"₹ {spot_price:.2f}")

    # =====================================================
    # E. RENDER OPTION CHAIN
    # =====================================================
    st.subheader("Option Chain")

    option_chain = company_df[["strike_price", "ce_instrument_key", "pe_instrument_key"]].sort_values("strike_price")
    strikes = option_chain["strike_price"].tolist()
    atm_strike = min(strikes, key=lambda x: abs(x - spot_price))
    atm_index = strikes.index(atm_strike)

    filtered_chain = option_chain.iloc[max(atm_index-5, 0) : min(atm_index+6, len(strikes))]

    keys = []
    for _, row in filtered_chain.iterrows():
        if pd.notna(row["ce_instrument_key"]): keys.append(row["ce_instrument_key"])
        if pd.notna(row["pe_instrument_key"]): keys.append(row["pe_instrument_key"])
    option_data = {v["instrument_token"]: v for v in get_options_batch(keys).values()}

    lot_size = int(company_df["lot_size"].iloc[0])

    h1, h2, h3 = st.columns([4, 2, 4])
    h1.markdown("<h4 style='text-align: center; color: #00ffcc;'>CALLS (CE)</h4>", unsafe_allow_html=True)
    h2.markdown("<h4 style='text-align: center;'>STRIKE</h4>", unsafe_allow_html=True)
    h3.markdown("<h4 style='text-align: center; color: #ff4b4b;'>PUTS (PE)</h4>", unsafe_allow_html=True)

    for _, row in filtered_chain.iterrows():
        strike = row["strike_price"]
        is_atm = (strike == atm_strike)
        row_class = "option-row atm-row" if is_atm else "option-row"
        
        with st.container():
            st.markdown(f'<div class="{row_class}">', unsafe_allow_html=True)
            col1, col2, col3 = st.columns([4, 2, 4])
            
            ce_data = option_data.get(row["ce_instrument_key"])
            pe_data = option_data.get(row["pe_instrument_key"])

            with col1:
                if ce_data:
                    c1, c2 = st.columns([1, 1])
                    c1.markdown(f"<span class='price-text'>₹{ce_data['last_price']:.2f}</span>", unsafe_allow_html=True)
                    if c2.button("BUY", key=f"ce_{strike}", width="stretch"):
                        price = ce_data['last_price']
                        total_cost = price * lot_size
                        
                        save_trade_to_csv({
                            "time": datetime.now(),
                            "symbol": selected_company,
                            "strike": strike,
                            "type": "CE",
                            "price": price,
                            "quantity": lot_size,
                            "total_cost": total_cost
                        })
                        add_to_portfolio(selected_company, strike, "CE", price, row["ce_instrument_key"], lot_size)
                        st.toast(f"✅ Bought {lot_size}x {strike} CE @ ₹{price:.2f} = ₹{total_cost:.2f}")
                        st.rerun()

            with col2:
                st.markdown(f"<div class='strike-text'>{int(strike)}</div>", unsafe_allow_html=True)
                if is_atm: st.markdown("<div style='text-align:center; font-size:0.7rem;'>ATM</div>", unsafe_allow_html=True)

            with col3:
                if pe_data:
                    c1, c2 = st.columns([1, 1])
                    if c1.button("BUY", key=f"pe_{strike}", width="stretch"):
                        price = pe_data['last_price']
                        total_cost = price * lot_size
                        
                        save_trade_to_csv({
                            "time": datetime.now(),
                            "symbol": selected_company,
                            "strike": strike,
                            "type": "PE",
                            "price": price,
                            "quantity": lot_size,
                            "total_cost": total_cost
                        })
                        add_to_portfolio(selected_company, strike, "PE", price, row["pe_instrument_key"], lot_size)
                        st.toast(f"✅ Bought {lot_size}x {strike} PE @ ₹{price:.2f} = ₹{total_cost:.2f}")
                        st.rerun()
                    c2.markdown(f"<div style='text-align:right'><span class='price-text'>₹{pe_data['last_price']:.2f}</span></div>", unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)

    # Trade History
    st.divider()
    st.subheader("📜 Recent Trade History")
    if os.path.exists(LOG_FILE):
        st.dataframe(pd.read_csv(LOG_FILE).tail(10), width="stretch")

# =====================================================
# PAGE 2: PORTFOLIO (LIKE ZERODHA/ROBINHOOD)
# =====================================================
elif page == "💼 Portfolio":
    col1, col2 = st.columns([4, 1])
    with col1:
        st.title("💼 My Portfolio")
    with col2:
        st.markdown("&nbsp;")
        if st.button("🔄 Refresh", key="refresh_portfolio", width="stretch"):
            st.cache_data.clear()
            st.rerun()
    
    portfolio_df = load_portfolio()
    
    if portfolio_df.empty:
        st.info("📭 Your portfolio is empty. Start trading to build your portfolio!")
        st.stop()
    
    # Calculate portfolio metrics
    total_invested = 0
    current_value = 0
    positions_data = []
    
    # OPTIMIZED: Fetch all portfolio prices in ONE batch call instead of 20 separate calls
    all_instrument_keys = portfolio_df["instrument_key"].tolist()
    all_prices_data = get_options_batch(all_instrument_keys)  # 1 API call for all positions!
    
    # Process each position
    for idx, position in portfolio_df.iterrows():
        buy_price = float(position["buy_price"])
        quantity = int(position["quantity"])
        invested = buy_price * quantity
        
        # Get current price from batch data
        price_data = all_prices_data.get(position["instrument_key"])
        if price_data and "last_price" in price_data:
            current_price = price_data["last_price"]
            has_live_data = True
        else:
            # Fallback: use buy price if no live data
            current_price = buy_price
            has_live_data = False
        
        current_val = current_price * quantity
        pnl = current_val - invested
        pnl_pct = (pnl / invested * 100) if invested > 0 else 0
        
        total_invested += invested
        current_value += current_val
        
        positions_data.append({
            'idx': idx,
            'symbol': position['symbol'],
            'strike': position['strike'],
            'type': position['type'],
            'quantity': quantity,
            'buy_price': buy_price,
            'current_price': current_price,
            'invested': invested,
            'current_value': current_val,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'has_live_data': has_live_data,
            'buy_time': position.get('buy_time', 'N/A'),
            'instrument_key': position['instrument_key']
        })
    
    total_pnl = current_value - total_invested
    pnl_pct = (total_pnl / total_invested * 100) if total_invested > 0 else 0
    available_cash = INITIAL_CAPITAL - total_invested
    
    # Portfolio Summary Cards
    st.markdown('<div class="portfolio-card">', unsafe_allow_html=True)
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("💰 Total Capital", f"₹ {INITIAL_CAPITAL:,.0f}")
    with col2:
        st.metric("💵 Available Cash", f"₹ {available_cash:,.0f}")
    with col3:
        st.metric("📈 Invested", f"₹ {total_invested:,.2f}")
    with col4:
        pnl_color = "normal" if total_pnl >= 0 else "inverse"
        st.metric("📊 Total P&L", f"₹ {total_pnl:,.2f}", f"{pnl_pct:+.2f}%", delta_color=pnl_color)
    
    st.markdown('</div>', unsafe_allow_html=True)
    
    st.divider()
    
    # Summary stats
    col1, col2 = st.columns([3, 1])
    with col1:
        st.subheader("📋 Active Positions")
    with col2:
        live_count = sum(1 for p in positions_data if p['has_live_data'])
        st.caption(f"🟢 {live_count}/{len(positions_data)} with live prices")
    
    # Display each position (like Zerodha holdings)
    for pos in positions_data:
        pnl_class = "profit" if pos['pnl'] >= 0 else "loss"
        pnl_symbol = "📈" if pos['pnl'] >= 0 else "📉"
        price_indicator = "🟢" if pos['has_live_data'] else "🔴"
        
        with st.container():
            st.markdown('<div class="option-row">', unsafe_allow_html=True)
            
            c1, c2, c3, c4, c5, c6 = st.columns([2.5, 1.5, 1.5, 1.5, 1.5, 1])
            
            with c1:
                st.markdown(f"**{pos['symbol']}**")
                st.markdown(f"{pos['strike']} {pos['type']} • Qty: **{pos['quantity']}**")
                st.caption(f"Bought @ ₹{pos['buy_price']:.2f} • {pos['buy_time']}")
            
            with c2:
                st.markdown("**Current Price**")
                st.markdown(f"{price_indicator} ₹{pos['current_price']:.2f}")
                if not pos['has_live_data']:
                    st.caption("⚠️ Using last price")
            
            with c3:
                st.markdown("**Invested**")
                st.markdown(f"₹{pos['invested']:,.2f}")
                st.caption(f"{pos['quantity']} × ₹{pos['buy_price']:.2f}")
            
            with c4:
                st.markdown("**Current Value**")
                st.markdown(f"₹{pos['current_value']:,.2f}")
                st.caption(f"{pos['quantity']} × ₹{pos['current_price']:.2f}")
            
            with c5:
                st.markdown("**P&L**")
                st.markdown(f"<span class='{pnl_class}'>{pnl_symbol} ₹{pos['pnl']:,.2f}</span>", unsafe_allow_html=True)
                st.markdown(f"<span class='{pnl_class}'>({pos['pnl_pct']:+.2f}%)</span>", unsafe_allow_html=True)
            
            with c6:
                st.markdown("&nbsp;")
                if st.button("🔴 SELL", key=f"sell_{pos['idx']}", width="stretch"):
                    # Log the sell
                    save_trade_to_csv({
                        "time": datetime.now(),
                        "symbol": pos['symbol'],
                        "strike": pos['strike'],
                        "type": f"{pos['type']} SELL",
                        "price": pos['current_price'],
                        "quantity": pos['quantity'],
                        "pnl": pos['pnl']
                    })
                    remove_from_portfolio(pos['idx'])
                    st.toast(f"✅ Sold {pos['quantity']}x {pos['strike']} {pos['type']} @ ₹{pos['current_price']:.2f}")
                    st.rerun()
            
            st.markdown('</div>', unsafe_allow_html=True)
    
    # Portfolio analytics
    st.divider()
    st.subheader("📊 Portfolio Analytics")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        winners = sum(1 for p in positions_data if p['pnl'] > 0)
        losers = sum(1 for p in positions_data if p['pnl'] < 0)
        st.metric("🎯 Winning Positions", f"{winners}/{len(positions_data)}")
        
    with col2:
        ce_count = sum(1 for p in positions_data if p['type'] == 'CE')
        pe_count = sum(1 for p in positions_data if p['type'] == 'PE')
        st.write("**Position Type**")
        st.write(f"Calls (CE): {ce_count}")
        st.write(f"Puts (PE): {pe_count}")
    
    with col3:
        unique_symbols = len(set(p['symbol'] for p in positions_data))
        st.metric("🏢 Unique Stocks", unique_symbols)