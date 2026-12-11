
import os
import requests
from flask import Flask, request

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"

app = Flask(__name__)

PAIRS = [
    "EUR/USD OTC",
    "GBP/USD OTC",
    "USD/JPY OTC",
    "EUR/JPY OTC",
    "AUD/USD OTC",
    "AUD/CAD OTC",
    "EUR/CHF OTC",
    "EUR/NZD OTC",
    "USD/CHF OTC",
    "GBP/JPY OTC"
]

USERS = {}

def telegram(method, data):
    response = requests.post(
        f"{API}/{method}",
        json=data,
        timeout=20
    )
    response.raise_for_status()
    return response.json()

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
        {"pair": PAIRS[0], "time": "1 dəqiqə"}
    )

    keyboard = []

    for i in range(0, len(PAIRS), 2):
        keyboard.append([
            {"text": PAIRS[i], "callback_data": f"P:{i}"},
            {"text": PAIRS[i+1], "callback_data": f"P:{i+1}"}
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
        f"⏱ Müddət: {settings['time']}\n\n"
        "Aktivi və müddəti seç, sonra ANALİZ ET düyməsinə bas.",
        keyboard
    )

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
            {"pair": PAIRS[0], "time": "1 dəqiqə"}
        )

        if data.startswith("P:"):
            index = int(data.split(":")[1])
            if 0 <= index < len(PAIRS):
                settings["pair"] = PAIRS[index]
            show_menu(chat_id)

        elif data.startswith("T:"):
            values = {
                "5": "5 saniyə",
                "1": "1 dəqiqə",
                "15": "15 dəqiqə"
            }
            selected = data.split(":")[1]
            if selected in values:
                settings["time"] = values[selected]
            show_menu(chat_id)

        elif data == "ANALYZE":
            send(
                chat_id,
                "🔎 ANALİZ SORĞUSU\n\n"
                f"📊 Aktiv: {settings['pair']}\n"
                f"⏱ Müddət: {settings['time']}\n\n"
                "⚠️ Canlı Pocket Option OTC məlumatı hələ qoşulmayıb.\n\n"
                "Məlumat mənbəyi yoxlanılıb qoşulduqdan sonra "
                "indikatorlarla analiz hazırlanacaq.\n\n"
                "Hazırda BUY / SELL siqnalı verilmir."
            )
            show_menu(chat_id)

    return "OK", 200

def register_webhook():
    base_url = os.environ.get("RENDER_EXTERNAL_URL")

    if not base_url:
        print("WEBHOOK: Render URL not found")
        return

    webhook_url = f"{base_url.rstrip('/')}/webhook/{TOKEN}"

    try:
        result = telegram("setWebhook", {
            "url": webhook_url
        })
        print("WEBHOOK:", result.get("description", "Request sent"))
    except Exception as error:
        print("WEBHOOK SETUP ERROR:", type(error).__name__)

register_webhook()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
