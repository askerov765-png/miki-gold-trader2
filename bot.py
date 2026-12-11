
import os
import requests
import pandas as pd
import numpy as np
from flask import Flask, request

# ==========================================
# MIKI OTC ANALYST
# READ-ONLY - NO REAL TRADES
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
    "AUD/USD OTC": "AUDUSD_otc",
    "AUD/CAD OTC": "AUDCAD_otc",
    "EUR/CHF OTC": "EURCHF_otc",
    "EUR/NZD OTC": "EURNZD_otc",
    "USD/CHF OTC": "USDCHF_otc",
    "GBP/JPY OTC": "GBPJPY_otc"
}

TIMEFRAMES = {
    "5": ("5 saniyə", 5),
    "1": ("1 dəqiqə", 60),
    "15": ("15 dəqiqə", 900)
}

USERS = {}


# ==========================================
# TELEGRAM
# ==========================================

def telegram(method, data):
    r = requests.post(
        f"{TG_API}/{method}",
        json=data,
        timeout=20
    )
    r.raise_for_status()
    result = r.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram API error")

    return result


def send(chat_id, message, keyboard=None):
    data = {
        "chat_id": chat_id,
        "text": message
    }

    if keyboard:
        data["reply_markup"] = {
            "inline_keyboard": keyboard
        }

    return telegram("sendMessage", data)


def show_menu(chat_id):
    settings = USERS.setdefault(
        chat_id,
        {"pair": list(PAIRS.keys())[0], "time": "1"}
    )

    names = list(PAIRS.keys())
    keyboard = []

    for i in range(0, len(names), 2):
        keyboard.append([
            {"text": names[i], "callback_data": f"P:{i}"},
            {"text": names[i+1], "callback_data": f"P:{i+1}"}
        ])

    keyboard.append([
        {"text": "5 SAN", "callback_data": "T:5"},
        {"text": "1 DƏQ", "callback_data": "T:1"},
        {"text": "15 DƏQ", "callback_data": "T:15"}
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
# OTCHARTS DATA
# ==========================================

def get_candles(pair, timeframe):
    symbol = PAIRS[pair]

    response = requests.get(
        f"{OTC_API}/v1/candles",
        headers={
            "Authorization": f"Bearer {OTC_KEY}"
        },
        params={
            "venue": "otc",
            "symbol": symbol,
            "tf": timeframe,
            "limit": 120
        },
        timeout=25
    )

    if response.status_code == 401:
        raise ValueError("API açarı qəbul edilmədi.")

    if response.status_code == 403:
        raise ValueError(
            "Bu aktiv pulsuz paketdə açıq deyil və ya limitə düşür."
        )

    if response.status_code == 429:
        raise ValueError("API sorğu limiti dolub. Sonra yenidən yoxla.")

    response.raise_for_status()

    result = response.json()
    candles = result.get("candles", [])

    if len(candles) < 60:
        raise ValueError(
            f"Kifayət qədər şam yoxdur: {len(candles)}"
        )

    df = pd.DataFrame(candles)

    required = ["open", "high", "low", "close", "time"]

    if not all(col in df.columns for col in required):
        raise ValueError("API məlumat formatı gözləniləndən fərqlidir.")

    for col in ["open", "high", "low", "close"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=required)
    df = df.sort_values("time").reset_index(drop=True)

    if len(df) < 60:
        raise ValueError("Etibarlı şam sayı kifayət etmir.")

    gaps = result.get("gaps", {})
    missing = gaps.get("missingBars", 0)

    if missing:
        raise ValueError(
            f"Məlumatda {missing} boş şam var. Siqnal verilməyəcək."
        )

    return df


# ==========================================
# INDICATORS
# ==========================================

def calculate_indicators(df):
    close = df["close"]
    high = df["high"]
    low = df["low"]
    previous = close.shift(1)

    # EMA
    df["ema9"] = close.ewm(
        span=9, adjust=False
    ).mean()

    df["ema21"] = close.ewm(
        span=21, adjust=False
    ).mean()

    df["ema50"] = close.ewm(
        span=50, adjust=False
    ).mean()

    # RSI 14
    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14,
        adjust=False,
        min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14,
        adjust=False,
        min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    df["rsi"] = 100 - (100 / (1 + rs))

    # MACD
    fast = close.ewm(
        span=12, adjust=False
    ).mean()

    slow = close.ewm(
        span=26, adjust=False
    ).mean()

    df["macd"] = fast - slow

    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()

    # Bollinger Bands
    middle = close.rolling(20).mean()
    deviation = close.rolling(20).std()

    df["bb_middle"] = middle
    df["bb_upper"] = middle + 2 * deviation
    df["bb_lower"] = middle - 2 * deviation

    # Stochastic
    lowest = low.rolling(14).min()
    highest = high.rolling(14).max()

    denominator = (highest - lowest).replace(0, np.nan)

    df["stoch_k"] = (
        (close - lowest) / denominator
    ) * 100

    df["stoch_d"] = df["stoch_k"].rolling(3).mean()

    # ATR
    tr = pd.concat([
        high - low,
        (high - previous).abs(),
        (low - previous).abs()
    ], axis=1).max(axis=1)

    df["atr"] = tr.ewm(
        alpha=1/14,
        adjust=False,
        min_periods=14
    ).mean()

    # ADX
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = up_move.where(
        (up_move > down_move) & (up_move > 0), 0
    )

    minus_dm = down_move.where(
        (down_move > up_move) & (down_move > 0), 0
    )

    atr = df["atr"].replace(0, np.nan)

    plus_di = 100 * plus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / atr

    minus_di = 100 * minus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / atr

    dx = (
        100 * (plus_di - minus_di).abs()
        / (plus_di + minus_di).replace(0, np.nan)
    )

    df["plus_di"] = plus_di
    df["minus_di"] = minus_di

    df["adx"] = dx.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    return df


# ==========================================
# SIGNAL ANALYSIS
# ==========================================

def analyze(df):
    df = calculate_indicators(df)
    row = df.iloc[-1]

    values = [
        row["ema9"],
        row["ema21"],
        row["ema50"],
        row["rsi"],
        row["macd"],
        row["macd_signal"],
        row["bb_middle"],
        row["stoch_k"],
        row["stoch_d"],
        row["atr"],
        row["adx"],
        row["plus_di"],
        row["minus_di"]
    ]

    if not np.isfinite(values).all():
        raise ValueError("İndikatorlar üçün məlumat kifayət etmir.")

    price = float(row["close"])

    buy = 0
    sell = 0

    if row["ema9"] > row["ema21"]:
        buy += 1
    elif row["ema9"] < row["ema21"]:
        sell += 1

    if price > row["ema50"]:
        buy += 1
    elif price < row["ema50"]:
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

    if price > row["bb_middle"]:
        buy += 1
    elif price < row["bb_middle"]:
        sell += 1

    if row["adx"] >= 18:
        if row["plus_di"] > row["minus_di"]:
            buy += 1
        elif row["minus_di"] > row["plus_di"]:
            sell += 1

    if buy >= 5 and buy > sell:
        signal = "🟢 BUY"
    elif sell >= 5 and sell > buy:
        signal = "🔴 SELL"
    else:
        signal = "🟡 WAIT"

    return {
        "signal": signal,
        "price": price,
        "rsi": row["rsi"],
        "macd": row["macd"],
        "ema9": row["ema9"],
        "ema21": row["ema21"],
        "ema50": row["ema50"],
        "bb_upper": row["bb_upper"],
        "bb_lower": row["bb_lower"],
        "stoch": row["stoch_k"],
        "adx": row["adx"],
        "atr": row["atr"],
        "buy": buy,
        "sell": sell
    }


# ==========================================
# ANALYSIS MESSAGE
# ==========================================

def run_analysis(chat_id, settings):
    pair = settings["pair"]
    label, tf = TIMEFRAMES[settings["time"]]

    send(
        chat_id,
        "⏳ MIKI məlumatları yoxlayır...\n"
        "Real əməliyyat açılmır."
    )

    try:
        df = get_candles(pair, tf)
        result = analyze(df)

        message = (
            "🤖 MIKI OTC ANALYST\n"
            "━━━━━━━━━━━━━━━━\n"
            f"📊 Aktiv: {pair}\n"
            f"⏱ Zaman: {label}\n"
            f"💰 Qiymət: {result['price']:.6f}\n\n"
            f"📈 RSI: {result['rsi']:.2f}\n"
            f"📉 MACD: {result['macd']:.6f}\n"
            f"EMA 9: {result['ema9']:.6f}\n"
            f"EMA 21: {result['ema21']:.6f}\n"
            f"EMA 50: {result['ema50']:.6f}\n"
            f"Stochastic: {result['stoch']:.2f}\n"
            f"ADX: {result['adx']:.2f}\n"
            f"ATR: {result['atr']:.6f}\n"
            f"BB Upper: {result['bb_upper']:.6f}\n"
            f"BB Lower: {result['bb_lower']:.6f}\n\n"
            f"🟢 BUY xalı: {result['buy']}/7\n"
            f"🔴 SELL xalı: {result['sell']}/7\n\n"
            f"📍 NƏTİCƏ: {result['signal']}\n"
            "━━━━━━━━━━━━━━━━\n"
            "⚠️ Bu, indikator əsaslı analizdir, "
            "qazanc zəmanəti deyil.\n"
            "Real əməliyyat açılmır."
        )

        send(chat_id, message)

    except requests.Timeout:
        send(chat_id, "⏱ API cavabı gecikir. Bir az sonra yenidən yoxla.")

    except requests.RequestException:
        send(chat_id, "❌ Məlumat mənbəyinə qoşulmaq mümkün olmadı.")

    except ValueError as error:
        send(chat_id, f"⚠️ Məlumat yoxlaması: {error}")

    except Exception as error:
        print("ANALYSIS ERROR:", type(error).__name__)
        send(chat_id, "❌ Analiz zamanı texniki xəta baş verdi.")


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
            {"pair": list(PAIRS.keys())[0], "time": "1"}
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
# REGISTER TELEGRAM WEBHOOK
# ==========================================

def register_webhook():
    base_url = os.environ.get("RENDER_EXTERNAL_URL")

    if not base_url:
        print("WEBHOOK: Render URL not found")
        return

    webhook_url = (
        f"{base_url.rstrip('/')}/webhook/{TOKEN}"
    )

    try:
        result = telegram("setWebhook", {
            "url": webhook_url
        })
        print("WEBHOOK:", result.get("description", "Request sent"))

    except Exception as error:
        print("WEBHOOK SETUP ERROR:", type(error).__name__)


register_webhook()
