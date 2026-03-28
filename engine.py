import time
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import yfinance as yf

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus

# =========================================================
# SETTINGS
# =========================================================

# MODES:
# "alert" = generate signals only, no orders
# "paper" = generate signals and place paper trades
MODE = os.getenv("MODE", "paper")

# API KEYS
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY")
NEWS_API_KEY = os.getenv("NEWS_API_KEY")
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"

if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
    raise ValueError(
        "Missing Alpaca credentials. Set ALPACA_API_KEY and ALPACA_SECRET_KEY "
        "as environment variables."
    )

# BANKROLL + POSITION SIZING
BANKROLL = 200000
MAX_POSITION_PCT = 0.03   # 3% of bankroll
MAX_POSITION_VALUE = BANKROLL * MAX_POSITION_PCT  # = $6,000

# RISK RULES
STOP_LOSS_PCT = 0.05      # sell if down 5%
TAKE_PROFIT_PCT = 0.10    # sell if up 10%

# LOOP
SLEEP_SECONDS = 900       # 15 minutes

# TIMEZONES
US_MARKET_TZ = ZoneInfo("America/New_York")
LOCAL_TZ = datetime.now().astimezone().tzinfo or timezone.utc

# FILES
SIGNALS_FILE = "signals.csv"
ORDERS_LOG_FILE = "orders_log.csv"

# THEMES AND STOCKS
THEME_MAP = {
    "AI Infrastructure": ["NVDA", "AMD", "SMCI", "AVGO"],
    "Cybersecurity": ["CRWD", "PANW", "ZS"],
    "Defense": ["LMT", "RTX", "NOC", "PLTR"],
    "Oil and Gas": ["XOM", "CVX", "OXY"],
    "Shipping": ["FRO", "TNK", "ZIM"]
}

# =========================================================
# CLIENT
# =========================================================
client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=ALPACA_PAPER)

# =========================================================
# HELPERS
# =========================================================
def now_string():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def format_dt_in_tz(dt, tz):
    if dt is None:
        return "N/A"

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S %Z")


def seconds_until(dt):
    if dt is None:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    delta = (dt - datetime.now(timezone.utc)).total_seconds()
    return max(0, int(delta))


def save_orders_log(rows):
    if not rows:
        return

    df = pd.DataFrame(rows)

    try:
        old = pd.read_csv(ORDERS_LOG_FILE)
        df = pd.concat([old, df], ignore_index=True)
    except Exception:
        pass

    df.to_csv(ORDERS_LOG_FILE, index=False)
    print(f"[{now_string()}] Saved order log to {ORDERS_LOG_FILE}")


def save_signals(df):
    df.to_csv(SIGNALS_FILE, index=False)
    print(f"[{now_string()}] Saved signals to {SIGNALS_FILE}")


def get_market_news():
    if not NEWS_API_KEY:
        print(f"[{now_string()}] NEWS_API_KEY not set; skipping market news fetch")
        return pd.DataFrame()

    url = "https://newsapi.org/v2/everything"
    params = {
        "q": '(AI OR "artificial intelligence" OR semiconductor OR cybersecurity OR defense OR oil OR shipping OR "data center")',
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": 20,
        "apiKey": NEWS_API_KEY
    }

    try:
        response = requests.get(url, params=params, timeout=20)
        data = response.json()

        if response.status_code != 200:
            print(f"[{now_string()}] News API error: {data}")
            return pd.DataFrame()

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
        print(f"[{now_string()}] News request failed: {e}")
        return pd.DataFrame()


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


def get_price_confirmation(symbol):
    """
    Confirmation:
    - close above 20-day MA
    - positive 5-day return
    """
    try:
        df = yf.download(symbol, period="3mo", interval="1d", progress=False, auto_adjust=False)

        if df.empty or len(df) < 25:
            return {
                "symbol": symbol,
                "confirmed": False,
                "last_close": None,
                "ma20": None,
                "return_5d_pct": None
            }

        close = df["Close"].copy()

        last_close = float(close.iloc[-1])
        ma20 = float(close.rolling(20).mean().iloc[-1])
        ret_5d = float((close.iloc[-1] / close.iloc[-6] - 1) * 100)

        confirmed = (last_close > ma20) and (ret_5d > 0)

        return {
            "symbol": symbol,
            "confirmed": confirmed,
            "last_close": round(last_close, 2),
            "ma20": round(ma20, 2),
            "return_5d_pct": round(ret_5d, 2)
        }

    except Exception as e:
        print(f"[{now_string()}] Price check failed for {symbol}: {e}")
        return {
            "symbol": symbol,
            "confirmed": False,
            "last_close": None,
            "ma20": None,
            "return_5d_pct": None
        }


def generate_trade_ideas(theme_df):
    if theme_df.empty:
        return pd.DataFrame()

    ideas = []

    for _, row in theme_df.iterrows():
        theme = row["Theme"]
        score = row["Score"]

        if score <= 2:
            continue

        stocks = THEME_MAP.get(theme, [])

        for stock in stocks:
            price_check = get_price_confirmation(stock)

            if price_check["confirmed"]:
                ideas.append({
                    "Timestamp": now_string(),
                    "Theme": theme,
                    "Theme Score": score,
                    "Stock": stock,
                    "Signal": "BUY",
                    "Last Close": price_check["last_close"],
                    "MA20": price_check["ma20"],
                    "5D Return %": price_check["return_5d_pct"],
                    "Mode": MODE
                })

    if not ideas:
        return pd.DataFrame()

    ideas_df = pd.DataFrame(ideas)
    ideas_df = ideas_df.sort_values(["Theme Score", "5D Return %"], ascending=[False, False])

    return ideas_df


def get_existing_position_symbols():
    try:
        positions = client.get_all_positions()
        return {p.symbol for p in positions}
    except Exception:
        return set()


def get_open_order_symbols():
    try:
        open_orders = client.get_orders(
            filter=GetOrdersRequest(status=QueryOrderStatus.OPEN)
        )
        return {o.symbol for o in open_orders}
    except Exception:
        return set()


def calculate_qty(last_close):
    if last_close is None or last_close <= 0:
        return 0

    qty = int(MAX_POSITION_VALUE / last_close)
    return max(qty, 0)


def place_buy_order(symbol, last_close, theme, theme_score):
    qty = calculate_qty(last_close)

    if qty <= 0:
        return {
            "Timestamp": now_string(),
            "Mode": MODE,
            "Action": "BUY",
            "Stock": symbol,
            "Theme": theme,
            "Theme Score": theme_score,
            "Qty": 0,
            "Result": "error",
            "Message": "Calculated quantity was 0"
        }

    try:
        client.submit_order(
            order_data=MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.DAY
            )
        )

        return {
            "Timestamp": now_string(),
            "Mode": MODE,
            "Action": "BUY",
            "Stock": symbol,
            "Theme": theme,
            "Theme Score": theme_score,
            "Qty": qty,
            "Result": "success",
            "Message": f"Paper BUY order placed for {symbol}, qty={qty}"
        }

    except Exception as e:
        return {
            "Timestamp": now_string(),
            "Mode": MODE,
            "Action": "BUY",
            "Stock": symbol,
            "Theme": theme,
            "Theme Score": theme_score,
            "Qty": qty,
            "Result": "error",
            "Message": str(e)
        }


def place_sell_order(symbol, qty, reason, pl_pct):
    try:
        client.submit_order(
            order_data=MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.SELL,
                time_in_force=TimeInForce.DAY
            )
        )

        return {
            "Timestamp": now_string(),
            "Mode": MODE,
            "Action": "SELL",
            "Stock": symbol,
            "Theme": "",
            "Theme Score": "",
            "Qty": qty,
            "Result": "success",
            "Message": f"Paper SELL order placed for {symbol}, qty={qty}, reason={reason}, pnl={pl_pct:.2%}"
        }

    except Exception as e:
        return {
            "Timestamp": now_string(),
            "Mode": MODE,
            "Action": "SELL",
            "Stock": symbol,
            "Theme": "",
            "Theme Score": "",
            "Qty": qty,
            "Result": "error",
            "Message": str(e)
        }


def manage_existing_positions():
    """
    Sell if:
    - profit >= TAKE_PROFIT_PCT
    - loss <= -STOP_LOSS_PCT
    """
    logs = []

    try:
        positions = client.get_all_positions()
    except Exception as e:
        print(f"[{now_string()}] Could not fetch positions: {e}")
        return logs

    for p in positions:
        try:
            symbol = p.symbol
            qty = int(float(p.qty))
            unrealized_plpc = float(p.unrealized_plpc)  # e.g. 0.10 = 10%

            if unrealized_plpc >= TAKE_PROFIT_PCT:
                msg = f"[{now_string()}] TAKE PROFIT trigger for {symbol}: {unrealized_plpc:.2%}"
                print(msg)

                if MODE == "paper":
                    logs.append(place_sell_order(symbol, qty, "take_profit", unrealized_plpc))
                else:
                    logs.append({
                        "Timestamp": now_string(),
                        "Mode": MODE,
                        "Action": "SELL_ALERT",
                        "Stock": symbol,
                        "Theme": "",
                        "Theme Score": "",
                        "Qty": qty,
                        "Result": "alert",
                        "Message": f"ALERT: Sell {symbol} for take profit at {unrealized_plpc:.2%}"
                    })

            elif unrealized_plpc <= -STOP_LOSS_PCT:
                msg = f"[{now_string()}] STOP LOSS trigger for {symbol}: {unrealized_plpc:.2%}"
                print(msg)

                if MODE == "paper":
                    logs.append(place_sell_order(symbol, qty, "stop_loss", unrealized_plpc))
                else:
                    logs.append({
                        "Timestamp": now_string(),
                        "Mode": MODE,
                        "Action": "SELL_ALERT",
                        "Stock": symbol,
                        "Theme": "",
                        "Theme Score": "",
                        "Qty": qty,
                        "Result": "alert",
                        "Message": f"ALERT: Sell {symbol} for stop loss at {unrealized_plpc:.2%}"
                    })

        except Exception as e:
            print(f"[{now_string()}] Could not process position {getattr(p, 'symbol', 'UNKNOWN')}: {e}")

    return logs


def run_engine_once():
    print(f"\n[{now_string()}] Running engine in {MODE.upper()} mode...")

    # 1. Manage existing positions first
    exit_logs = manage_existing_positions()
    if exit_logs:
        save_orders_log(exit_logs)

    # 2. Scan news and build new ideas
    news_df = get_market_news()
    if news_df.empty:
        print(f"[{now_string()}] No news found.")
        return

    theme_df = simple_theme_scan(news_df)
    if theme_df.empty:
        print(f"[{now_string()}] No themes found.")
        return

    trade_ideas = generate_trade_ideas(theme_df)
    if trade_ideas.empty:
        print(f"[{now_string()}] No valid trade ideas found.")
        pd.DataFrame(columns=[
            "Timestamp", "Theme", "Theme Score", "Stock",
            "Signal", "Last Close", "MA20", "5D Return %", "Mode"
        ]).to_csv(SIGNALS_FILE, index=False)
        return

    save_signals(trade_ideas)

    print(f"[{now_string()}] TRADE IDEAS:")
    print(trade_ideas[["Stock", "Theme", "Theme Score", "5D Return %", "Mode"]])

    # 3. Alert mode = stop here
    if MODE == "alert":
        print(f"[{now_string()}] ALERT MODE: no buy orders placed.")
        return

    # 4. Paper mode = buy top trade if not already in position/order
    if MODE == "paper":
        existing_positions = get_existing_position_symbols()
        open_order_symbols = get_open_order_symbols()

        order_logs = []

        for _, row in trade_ideas.iterrows():
            symbol = row["Stock"]

            if symbol in existing_positions:
                print(f"[{now_string()}] Skipping {symbol}: already in position")
                continue

            if symbol in open_order_symbols:
                print(f"[{now_string()}] Skipping {symbol}: already has open order")
                continue

            result = place_buy_order(
                symbol=symbol,
                last_close=row["Last Close"],
                theme=row["Theme"],
                theme_score=row["Theme Score"]
            )

            order_logs.append(result)
            print(f"[{now_string()}] {result['Message']}")

            # only place one new trade per cycle
            break

        if order_logs:
            save_orders_log(order_logs)


def run_forever():
    while True:
        sleep_seconds = SLEEP_SECONDS

        try:
            clock = client.get_clock()

            if clock.is_open:
                print(
                    f"[{now_string()}] Market OPEN. "
                    f"Next close: {format_dt_in_tz(clock.next_close, US_MARKET_TZ)} "
                    f"(US/Eastern) | {format_dt_in_tz(clock.next_close, LOCAL_TZ)} (local)"
                )
                run_engine_once()
            else:
                secs_to_open = seconds_until(clock.next_open)
                if secs_to_open is not None:
                    sleep_seconds = min(SLEEP_SECONDS, secs_to_open)

                print(
                    f"[{now_string()}] Market CLOSED. "
                    f"Next open: {format_dt_in_tz(clock.next_open, US_MARKET_TZ)} "
                    f"(US/Eastern) | {format_dt_in_tz(clock.next_open, LOCAL_TZ)} (local)"
                )

        except Exception as e:
            print(f"[{now_string()}] Engine error: {e}")

        sleep_seconds = max(30, sleep_seconds)
        print(f"[{now_string()}] Sleeping for {sleep_seconds} seconds...\n")
        time.sleep(sleep_seconds)


if __name__ == "__main__":
    run_forever()
