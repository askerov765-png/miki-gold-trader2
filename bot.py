
import os
import requests
from flask import Flask, request

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
BASE = f"https://api.telegram.org/bot{TOKEN}"
WEBHOOK_BASE = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

app = Flask(__name__)

PAIRS = [
    "EUR/USD OTC", "GBP/USD OTC",
    "USD/JPY OTC", "EUR/JPY OTC",
    "AUD/USD OTC", "AUD/CAD OTC",
    "EUR/CHF OTC", "EUR/NZD OTC",
    "USD/CHF OTC", "GBP/JPY OTC"
]

TIMEFRAMES = ["5 saniyə", "1 dəqiqə", "15 dəqiqə"]
USER_SETTINGS = {}

def telegram(method, data):
    return requests.post(
        f"{BASE}/{method}",
        json=data,
        timeout=20
    ).json()

def menu(chat_id):
    settings = USER_SETTINGS.get(chat_id, {
        "pair": "EUR/USD OTC",
        "time": "1 dəqiqə"
    })
    USER_SETTINGS[chat_id] = settings

    keyboard = []

    for i in range(0, len(PAIRS), 2):
        keyboard.append([
            {"text": PAIRS[i], "callback_data": f"P|{PAIRS[i]}"},
            {"text": PAIRS[i+1], "callback_data": f"P|{PAIRS[i+1]}"}
        ])

    keyboard.append([
        {"text": "5 SAN", "callback_data": "T|5 saniyə"},
        {"text": "1 DƏQ", "callback_data": "T|1 dəqiqə"},
        {"text": "15 DƏQ", "callback_data": "T|15 dəqiqə"}
    ])

    keyboard.append([
        {"text": "🔍 ANALİZ ET", "callback_data": "ANALYZE"}
    ])

    text = (
        "🤖 MIKI OTC ANALYST\n\n"
        f"📊 Aktiv: {settings['pair']}\n"
        f"⏱ Müddət: {settings['time']}\n\n"
        "Aktiv və müddət seç, sonra ANALİZ ET bas."
    )

    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": {"inline_keyboard": keyboard}
    })

@app.route("/", methods=["GET"])
def home():
    return "MIKI OTC ANALYST ONLINE"

@app.route("/webhook/" + TOKEN, methods=["POST"])
def webhook():
    update = request.get_json(silent=True) or {}

    if "message" in update:
        message = update["message"]
        chat_id = message["chat"]["id"]
        command = message.get("text", "")

        if command == "/start":
            menu(chat_id)

    if "callback_query" in update:
        query = update["callback_query"]
        chat_id = query["message"]["chat"]["id"]
        data = query["data"]

        telegram("answerCallbackQuery", {
            "callback_query_id": query["id"]
        })

        settings = USER_SETTINGS.setdefault(
            chat_id,
            {"pair": "EUR/USD OTC", "time": "1 dəqiqə"}
        )

        if data.startswith("P|"):
            settings["pair"] = data[2:]
            menu(chat_id)

        elif data.startswith("T|"):
            settings["time"] = data[2:]
            menu(chat_id)

        elif data == "ANALYZE":
            telegram("sendMessage", {
                "chat_id": chat_id,
                "text": (
                    "🔎 ANALİZ TƏLƏBİ QƏBUL EDİLDİ\n\n"
                    f"📊 Aktiv: {settings['pair']}\n"
                    f"⏱ Müddət: {settings['time']}\n\n"
                    "⚠️ Canlı Pocket Option OTC məlumat bağlantısı "
                    "hələ qurulmayıb.\n"
                    "Buna görə BUY/SELL siqnalı verilmir.\n\n"
                    "Məlumat mənbəyi qoşulduqdan sonra 8 indikator "
                    "ilə analiz aparılacaq."
                )
            })
            menu(chat_id)

    return "OK", 200

if WEBHOOK_BASE:
    telegram("setWebhook", {
        "url": f"{WEBHOOK_BASE}/webhook/{TOKEN}"
    })

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
