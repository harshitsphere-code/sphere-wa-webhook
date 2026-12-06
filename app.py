import os
import re
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

VERIFY_TOKEN = os.environ["WEBHOOK_VERIFY_TOKEN"]
WHATSAPP_ACCESS_TOKEN = os.environ["WHATSAPP_ACCESS_TOKEN"]
WHATSAPP_PHONE_NUMBER_ID = os.environ["WHATSAPP_PHONE_NUMBER_ID"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

SPHERE_LINK = "https://syahi.online"
conversations = {}


def generate_ai_reply(user_phone, incoming_text):
    history = conversations.setdefault(user_phone, [])
    history.append({"role": "user", "parts": [{"text": incoming_text}]})
    history[:] = history[-8:]

    system_instruction = (
        f"You are Sphere's friendly, helpful assistant on WhatsApp. "
        f"Sphere ({SPHERE_LINK}) connects creators and businesses directly with verified Indian video editors "
        f"with 0% middleman commission. "
        f"Keep replies short (under 90 words), natural, conversational Hinglish matching the user's vibe. "
        f"Ask what kind of videos they make (Reels/Shorts, YouTube long-form, podcasts, ads) and their editing budget/timeline if not shared yet. "
        f"Share {SPHERE_LINK} when helpful so they can browse/post requirements directly. "
        f"Do not make up fake pricing or fake editor names; speak honestly and concisely."
    )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": history,
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 220},
    }

    r = requests.post(url, json=payload, timeout=25)
    data = r.json()
    if r.status_code >= 400 or "candidates" not in data:
        raise RuntimeError(f"Gemini error ({r.status_code}): {data}")

    reply_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    history.append({"role": "model", "parts": [{"text": reply_text}]})
    return reply_text


def send_whatsapp_message(to_phone, text):
    clean_to = re.sub(r"\D", "", str(to_phone))
    url = f"https://graph.facebook.com/v25.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": clean_to,
        "type": "text",
        "text": {"preview_url": True, "body": text},
    }
    r = requests.post(url, headers=headers, json=payload, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"WhatsApp send error ({r.status_code}): {r.text}")


@app.route("/", methods=["GET"])
def home():
    return "Sphere WhatsApp AI Webhook is running.", 200


@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")
        if mode == "subscribe" and token == VERIFY_TOKEN:
            return challenge, 200
        return "Verification failed", 403

    data = request.get_json(silent=True) or {}
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                if msg.get("type") != "text":
                    continue
                sender_phone = msg.get("from")
                incoming_text = (msg.get("text") or {}).get("body", "").strip()
                if not sender_phone or not incoming_text:
                    continue
                try:
                    ai_reply = generate_ai_reply(sender_phone, incoming_text)
                    send_whatsapp_message(sender_phone, ai_reply)
                except Exception as e:
                    print(f"Error handling message from {sender_phone}: {e}")

    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
