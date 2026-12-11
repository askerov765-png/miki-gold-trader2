
import os
import requests
import pandas as pd
import numpy as np
from flask import Flask, request

# ==========================================
# MIKI OTC ANALYST
# READ ONLY - NO REAL TRADES
# ==========================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OTC_KEY = os.environ["OTCHARTS_API_KEY"]

TG_API = f"https://api.telegram.org/bot{TOKEN}"
OTC_API = "https://otcharts.com"

app = Flask(__name__)

PAIRS = {
    "EUR/USD OTC": "EURUSD_otc",
    "GBP/USD OTC": "GBPUSD_otc",
    "USD/JPY OTC": "USDJPY_otc",
    "EUR/JPY OTC": "EURJPY_otc",
    "AUD/USD OTC": "AUDUSD_otc"
}

TIMEFRAMES = {
    "10": ("10 saniyə", "10s"),
    "30": ("30 saniyə", "30s"),
    "60": ("1 dəqiqə", "1m"),
    "600": ("10 dəqiqə", "10m")
}

USERS = {}


def telegram(method, data):
    response = requests.post(
        f"{TG_API}/{method}",
        json=data,
        timeout=20
    )
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram API error")

    return result


def send(chat_id, message, keyboard=None):
    data = {"chat_id": chat_id, "text": message}

    if keyboard:
        data["reply_markup"] = {
            "inline_keyboard": keyboard
        }

    telegram("sendMessage", data)


def show_menu(chat_id):
    settings = USERS.setdefault(
        chat_id,
        {"pair": list(PAIRS.keys())[0], "time": "60"}
    )

    names = list(PAIRS.keys())
    keyboard = []

    for i in range(0, len(names), 2):
        row = [
            {"text": names[i], "callback_data": f"P:{i}"}
        ]

        if i + 1 < len(names):
            row.append({
                "text": names[i + 1],
                "callback_data": f"P:{i+1}"
            })

        keyboard.append(row)

    keyboard.append([
        {"text": "10 SAN", "callback_data": "T:10"},
        {"text": "30 SAN", "callback_data": "T:30"}
    ])

    keyboard.append([
        {"text": "1 DƏQ", "callback_data": "T:60"},
        {"text": "10 DƏQ", "callback_data": "T:600"}
    ])

    keyboard.append([
        {"text": "🔍 ANALİZ ET", "callback_data": "ANALYZE"}
    ])

    send(
        chat_id,
        "🤖 MIKI OTC ANALYST\n\n"
        f"📊 Aktiv: {settings['pair']}\n"
        f"⏱ Zaman: {TIMEFRAMES[settings['time']][0]}\n\n"
        "Aktivi və zamanı seç, sonra ANALİZ ET düyməsinə bas.",
        keyboard
    )


# ==========================================
# MARKET DATA
# ==========================================

def get_candles(pair, timeframe):
    response = requests.get(
        f"{OTC_API}/v1/candles",
        headers={"Authorization": f"Bearer {OTC_KEY}"},
        params={
            "venue": "otc",
            "symbol": PAIRS[pair],
            "tf": timeframe,
            "limit": 150
        },
        timeout=25
    )

    if not response.ok:
    print("OTCHARTS ERROR:", response.status_code, response.text[:500])
    response.raise_for_status()
    result = response.json()
    candles = result.get("candles", [])

    if not candles:
        raise ValueError("Məlumat mənbəyi şam qaytarmadı.")

    df = pd.DataFrame(candles)
    required = ["open", "high", "low", "close", "time"]

    if not all(column in df.columns for column in required):
        raise ValueError("API məlumat formatı uyğun deyil.")

    for column in ["open", "high", "low", "close"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df = df.dropna(subset=required)
    df = df.sort_values("time").reset_index(drop=True)

    if len(df) < 60:
        raise ValueError("Analiz üçün kifayət qədər şam yoxdur.")

    gaps = result.get("gaps", {})
    if gaps.get("missingBars", 0):
        raise ValueError("Məlumatda boş şamlar var.")

    return df


# ==========================================
# 8 INDICATORS
# ==========================================

def calculate_indicators(df):
    close = df["close"]
    high = df["high"]
    low = df["low"]
    previous = close.shift(1)

    # 1. EMA 9
    df["ema9"] = close.ewm(span=9, adjust=False).mean()

    # 2. EMA 21
    df["ema21"] = close.ewm(span=21, adjust=False).mean()

    # 3. EMA 50
    df["ema50"] = close.ewm(span=50, adjust=False).mean()

    # 4. RSI
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    # 5. MACD
    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()

    df["macd"] = fast - slow
    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()

    # 6. Bollinger Bands
    middle = close.rolling(20).mean()
    deviation = close.rolling(20).std()

    df["bb_middle"] = middle
    df["bb_upper"] = middle + 2 * deviation
    df["bb_lower"] = middle - 2 * deviation

    # 7. Stochastic
    lowest = low.rolling(14).min()
    highest = high.rolling(14).max()
    denominator = (highest - lowest).replace(0, np.nan)

    df["stoch_k"] = (close - lowest) / denominator * 100
    df["stoch_d"] = df["stoch_k"].rolling(3).mean()

    # 8. ADX
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = up_move.where(
        (up_move > down_move) & (up_move > 0), 0
    )

    minus_dm = down_move.where(
        (down_move > up_move) & (down_move > 0), 0
    )

    tr = pd.concat([
        high - low,
        (high - previous).abs(),
        (low - previous).abs()
    ], axis=1).max(axis=1)

    atr = tr.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    plus_di = 100 * plus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / atr.replace(0, np.nan)

    minus_di = 100 * minus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / atr.replace(0, np.nan)

    dx = 100 * (plus_di - minus_di).abs() / (
        plus_di + minus_di
    ).replace(0, np.nan)

    df["adx"] = dx.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    return df


def analyze(df):
    df = calculate_indicators(df)
    row = df.iloc[-1]

    required = [
        "ema9", "ema21", "ema50", "rsi",
        "macd", "macd_signal", "bb_middle",
        "stoch_k", "stoch_d", "adx"
    ]

    if not np.isfinite(row[required].to_numpy(dtype=float)).all():
        raise ValueError("İndikator məlumatları natamamdır.")

    buy = 0
    sell = 0

    if row["ema9"] > row["ema21"]:
        buy += 1
    elif row["ema9"] < row["ema21"]:
        sell += 1

    if row["ema21"] > row["ema50"]:
        buy += 1
    elif row["ema21"] < row["ema50"]:
        sell += 1

    if row["macd"] > row["macd_signal"]:
        buy += 1
    elif row["macd"] < row["macd_signal"]:
        sell += 1

    if 50 < row["rsi"] < 70:
        buy += 1
    elif 30 < row["rsi"] < 50:
        sell += 1

    if row["stoch_k"] > row["stoch_d"] and row["stoch_k"] < 80:
        buy += 1
    elif row["stoch_k"] < row["stoch_d"] and row["stoch_k"] > 20:
        sell += 1

    if row["close"] > row["bb_middle"]:
        buy += 1
    elif row["close"] < row["bb_middle"]:
        sell += 1

    if row["adx"] >= 18:
        if row["ema9"] > row["ema21"]:
            buy += 1
        elif row["ema9"] < row["ema21"]:
            sell += 1

    if buy >= 5 and buy > sell:
        signal = "🟢 BUY"
    elif sell >= 5 and sell > buy:
        signal = "🔴 SELL"
    else:
        signal = "🟡 WAIT"

    return signal


def run_analysis(chat_id, settings):
    pair = settings["pair"]
    label, timeframe = TIMEFRAMES[settings["time"]]

    send(chat_id, "⏳ MIKI analiz edir...")

    try:
        df = get_candles(pair, timeframe)
        signal = analyze(df)

        send(
            chat_id,
            "🤖 MIKI OTC ANALYST\n"
            "━━━━━━━━━━━━━━\n"
            f"📊 {pair}\n"
            f"⏱ {label}\n\n"
            f"📍 NƏTİCƏ: {signal}\n\n"
            "⚠️ Bu, avtomatik texniki analizdir. "
            "Qazanc zəmanəti yoxdur.\n"
            "Real əməliyyat açılmır."
        )

    except requests.Timeout:
        send(chat_id, "⏱ Məlumat mənbəyi gecikir. Yenidən yoxla.")

    except requests.RequestException:
        send(chat_id, "❌ Məlumat mənbəyinə qoşulmaq mümkün olmadı.")

    except ValueError as error:
        send(chat_id, f"⚠️ Siqnal verilmədi: {error}")

    except Exception as error:
        print("ANALYSIS ERROR:", type(error).__name__)
        send(chat_id, "❌ Texniki xəta baş verdi.")


# ==========================================
# WEBHOOK
# ==========================================

@app.route("/", methods=["GET"])
def home():
    return "MIKI OTC ANALYST ONLINE", 200


@app.route("/health", methods=["GET"])
def health():
    return {"status": "ok"}, 200


@app.route("/webhook/<secret>", methods=["POST"])
def webhook(secret):
    if secret != TOKEN:
        return "Forbidden", 403

    update = request.get_json(silent=True) or {}

    if "message" in update:
        message = update["message"]
        chat_id = message["chat"]["id"]

        if message.get("text", "").startswith("/start"):
            show_menu(chat_id)

    if "callback_query" in update:
        query = update["callback_query"]
        chat_id = query["message"]["chat"]["id"]
        data = query["data"]

        telegram("answerCallbackQuery", {
            "callback_query_id": query["id"]
        })

        settings = USERS.setdefault(
            chat_id,
            {"pair": list(PAIRS.keys())[0], "time": "60"}
        )

        if data.startswith("P:"):
            index = int(data.split(":")[1])
            names = list(PAIRS.keys())

            if 0 <= index < len(names):
                settings["pair"] = names[index]

            show_menu(chat_id)

        elif data.startswith("T:"):
            selected = data.split(":")[1]

            if selected in TIMEFRAMES:
                settings["time"] = selected

            show_menu(chat_id)

        elif data == "ANALYZE":
            run_analysis(chat_id, settings)
            show_menu(chat_id)

    return "OK", 200


# ==========================================
# RAILWAY WEBHOOK SETUP
# ==========================================

def register_webhook():
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")

    if not domain:
        domain = "miki-gold-trader2-production.up.railway.app"

    if not domain.startswith("http"):
        domain = "https://" + domain

    webhook_url = f"{domain.rstrip('/')}/webhook/{TOKEN}"

    try:
        result = telegram("setWebhook", {"url": webhook_url})
        print("WEBHOOK SETUP:", result.get("description", "Request sent"))
    except Exception as error:
        print("WEBHOOK SETUP ERROR:", type(error).__name__)


register_webhook()
