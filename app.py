import streamlit as st
import pandas as pd
import requests

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest, MarketOrderRequest
from alpaca.trading.enums import QueryOrderStatus, OrderSide, TimeInForce

st.set_page_config(page_title="Trading Dashboard", layout="wide")

# =========================================================
# ALPACA CONNECTION
# =========================================================
api_key = st.secrets["ALPACA_API_KEY"]
secret_key = st.secrets["ALPACA_SECRET_KEY"]
paper = bool(st.secrets.get("ALPACA_PAPER", True))

client = TradingClient(api_key, secret_key, paper=paper)

# =========================================================
# NEWS API
# =========================================================
NEWS_API_KEY = st.secrets.get("NEWS_API_KEY", None)

# =========================================================
# FUNCTIONS
# =========================================================
def load_csv(filename):
    try:
        return pd.read_csv(filename, encoding="utf-8")
    except Exception as e:
        return e


def get_market_news():
    if not NEWS_API_KEY:
        return pd.DataFrame([{
            "Title": "No NEWS_API_KEY found",
            "Source": "Add NEWS_API_KEY to .streamlit/secrets.toml",
            "Date": "",
            "URL": ""
        }])

    url = "https://newsapi.org/v2/everything"
    params = {
        "q": '(AI OR "artificial intelligence" OR semiconductor OR cybersecurity OR defense OR oil OR shipping OR "data center")',
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": 10,
        "apiKey": NEWS_API_KEY
    }

    try:
        response = requests.get(url, params=params, timeout=20)
        data = response.json()

        if response.status_code != 200:
            return pd.DataFrame([{
                "Title": "News API error",
                "Source": str(data),
                "Date": "",
                "URL": ""
            }])

        articles = data.get("articles", [])
        rows = []

        for article in articles:
            rows.append({
                "Title": article.get("title"),
                "Source": article.get("source", {}).get("name"),
                "Date": article.get("publishedAt"),
                "URL": article.get("url")
            })

        return pd.DataFrame(rows)

    except Exception as e:
        return pd.DataFrame([{
            "Title": "Request failed",
            "Source": str(e),
            "Date": "",
            "URL": ""
        }])


def simple_theme_scan(news_df):
    themes = {
        "AI Infrastructure": ["ai", "artificial intelligence", "gpu", "data center", "semiconductor", "nvidia", "amd"],
        "Cybersecurity": ["cyber", "cybersecurity", "breach", "hack", "ransomware"],
        "Defense": ["defense", "military", "missile", "drone", "pentagon"],
        "Oil and Gas": ["oil", "gas", "opec", "lng", "crude"],
        "Shipping": ["shipping", "tanker", "freight", "hormuz"],
    }

    if news_df.empty or "Title" not in news_df.columns:
        return pd.DataFrame()

    rows = []

    for theme, words in themes.items():
        score = 0
        for _, row in news_df.iterrows():
            text = str(row["Title"]).lower()
            if any(word in text for word in words):
                score += 1

        rows.append({
            "Theme": theme,
            "Score": score
        })

    return pd.DataFrame(rows).sort_values("Score", ascending=False)


def generate_trade_ideas(theme_df):
    theme_map = {
        "AI Infrastructure": ["NVDA", "AMD", "SMCI", "AVGO"],
        "Cybersecurity": ["CRWD", "PANW", "ZS"],
        "Defense": ["LMT", "RTX", "NOC"],
        "Oil and Gas": ["XOM", "CVX", "OXY"],
        "Shipping": ["FRO", "TNK", "ZIM"]
    }

    if theme_df.empty:
        return pd.DataFrame()

    ideas = []

    for _, row in theme_df.iterrows():
        if row["Score"] > 2:
            stocks = theme_map.get(row["Theme"], [])
            for stock in stocks:
                ideas.append({
                    "Theme": row["Theme"],
                    "Stock": stock,
                    "Signal": "BUY",
                    "Strength": row["Score"]
                })

    return pd.DataFrame(ideas)


def place_order(symbol):
    try:
        order = client.submit_order(
            order_data=MarketOrderRequest(
                symbol=symbol,
                qty=1,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.DAY
            )
        )
        return f"Order placed for {symbol}"
    except Exception as e:
        return str(e)


# =========================================================
# LIVE ALPACA DATA
# =========================================================
account = client.get_account()
positions = client.get_all_positions()
open_orders = client.get_orders(
    filter=GetOrdersRequest(status=QueryOrderStatus.OPEN)
)

# =========================================================
# PAGE HEADER
# =========================================================
st.title("Trading Dashboard")

col1, col2, col3, col4 = st.columns(4)
col1.metric("Equity", f"${float(account.equity):,.2f}")
col2.metric("Cash", f"${float(account.cash):,.2f}")
col3.metric("Buying Power", f"${float(account.buying_power):,.2f}")
col4.metric("Open Positions", len(positions))

# =========================================================
# LOCAL CSV DATA
# =========================================================
left, right = st.columns(2)

with left:
    st.subheader("Trade History")
    trades = load_csv("trades.csv")
    if isinstance(trades, pd.DataFrame):
        st.dataframe(trades, use_container_width=True)
    else:
        st.error(f"Could not load trades.csv: {trades}")

with right:
    st.subheader("Recent Signals")
    signals = load_csv("signals.csv")
    if isinstance(signals, pd.DataFrame):
        st.dataframe(signals, use_container_width=True)
    else:
        st.error(f"Could not load signals.csv: {signals}")

st.subheader("Trending Themes (Local CSV)")
themes_csv = load_csv("themes.csv")
if isinstance(themes_csv, pd.DataFrame):
    st.dataframe(themes_csv, use_container_width=True)
else:
    st.error(f"Could not load themes.csv: {themes_csv}")

# =========================================================
# LIVE ALPACA POSITIONS
# =========================================================
st.subheader("Live Alpaca Positions")

if positions:
    pos_rows = []
    for p in positions:
        pos_rows.append({
            "Symbol": p.symbol,
            "Qty": p.qty,
            "Market Value": p.market_value,
            "Avg Entry Price": p.avg_entry_price,
            "Current Price": p.current_price,
            "Unrealized P/L": p.unrealized_pl,
            "Side": p.side,
        })

    positions_df = pd.DataFrame(pos_rows)
    st.dataframe(positions_df, use_container_width=True)
else:
    st.info("No open positions in Alpaca.")

# =========================================================
# LIVE ALPACA OPEN ORDERS
# =========================================================
st.subheader("Live Alpaca Open Orders")

if open_orders:
    order_rows = []
    for o in open_orders:
        order_rows.append({
            "Symbol": o.symbol,
            "Side": o.side,
            "Qty": o.qty,
            "Type": o.order_type,
            "Status": o.status,
            "Submitted At": o.submitted_at,
        })

    orders_df = pd.DataFrame(order_rows)
    st.dataframe(orders_df, use_container_width=True)
else:
    st.info("No open orders in Alpaca.")

# =========================================================
# MARKET NEWS
# =========================================================
st.subheader("Market News")

news_df = get_market_news()
st.dataframe(news_df, use_container_width=True)

# =========================================================
# THEME SCAN
# =========================================================
st.subheader("Suggested Trending Markets")

theme_df = simple_theme_scan(news_df)

if not theme_df.empty:
    st.dataframe(theme_df, use_container_width=True)
else:
    st.info("No theme data available.")

# =========================================================
# TRADE IDEAS
# =========================================================
st.subheader("Trade Ideas")

trade_ideas = generate_trade_ideas(theme_df)

if not trade_ideas.empty:
    for i, row in trade_ideas.iterrows():
        col_a, col_b, col_c, col_d = st.columns([2, 2, 2, 2])

        col_a.write(row["Stock"])
        col_b.write(row["Theme"])
        col_c.write(f"Strength: {row['Strength']}")

        if col_d.button(f"Buy {row['Stock']}", key=f"buy_{i}"):
            result = place_order(row["Stock"])
            st.success(result)
else:
    st.info("No trade ideas right now.")
    