import json
import os
import requests

BASE_URL = "https://ilblascomerchandisingstore.com/products.json"
STATE_FILE = "stato.json"
TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def send_telegram(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    resp = requests.post(
        url,
        json={"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": False},
        timeout=15,
    )
    print(f"Telegram status: {resp.status_code} | body: {resp.text}")
    resp.raise_for_status()


def fetch_products():
    current = {}
    page = 1

    while True:
        resp = requests.get(
            BASE_URL,
            params={"limit": 250, "page": page},
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        products = data.get("products", [])

        if not products:
            break

        for p in products:
            pid = str(p["id"])
            variants = {}
            for v in p.get("variants", []):
                vid = str(v["id"])
                variants[vid] = {
                    "title": v.get("title", "Default"),
                    "available": bool(v.get("available", False)),
                    "price": v.get("price", ""),
                }
            current[pid] = {
                "title": p["title"],
                "handle": p["handle"],
                "variants": variants,
            }

        page += 1

    return current


def main():
    current = fetch_products()
    print(f"Prodotti scaricati dallo store: {len(current)}")

    if not os.path.exists(STATE_FILE):
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2, ensure_ascii=False)
        send_telegram(f"Bot attivo! Monitorati {len(current)} prodotti nello store.")
        return

    with open(STATE_FILE, "r", encoding="utf-8") as f:
        previous = json.load(f)

    alerts = []

    for pid, prod in current.items():
        link = f"https://ilblascomerchandisingstore.com/products/{prod['handle']}"

        # 1. Nuovo prodotto aggiunto
        if pid not in previous:
            avail_vars = [
                v["title"] for v in prod["variants"].values() if v["available"]
            ]
            stato = (
                f"Disponibile ({', '.join(avail_vars)})"
                if avail_vars
                else "Non ancora disponibile"
            )
            alerts.append(f"🆕 NUOVO ARTICOLO:\n{prod['title']}\nStato: {stato}\n{link}")
            continue

        # 2. Controllo restock sulle varianti (esaurito -> disponibile)
        prev_variants = previous[pid].get("variants", {})
        for vid, v in prod["variants"].items():
            was_available = prev_variants.get(vid, {}).get("available", False)
            if v["available"] and not was_available:
                alerts.append(
                    f"✅ TORNATO DISPONIBILE:\n{prod['title']} - {v['title']} (€{v['price']})\n{link}"
                )

    print(f"Nuovi avvisi generati: {len(alerts)}")

    if alerts:
        # Invia messaggi in blocchi per non superare il limite di 4096 caratteri di Telegram
        chunk = ""
        for msg in alerts:
            if len(chunk) + len(msg) + 2 > 3800:
                send_telegram(chunk)
                chunk = msg
            else:
                chunk = f"{chunk}\n\n{msg}".strip()
        if chunk:
            send_telegram(chunk)

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
