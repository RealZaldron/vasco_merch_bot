import json
import os
import time
import requests

BASE_URL = "https://ilblascomerchandisingstore.com/products.json"
STATE_FILE = "stato.json"
TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
}


def request_with_retry(method, url, max_retries=3, **kwargs):
    last_exc = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.request(method, url, **kwargs)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                sleep_s = 2 ** attempt
                print(f"Tentativo {attempt} fallito ({exc}). Riprovo tra {sleep_s}s...")
                time.sleep(sleep_s)
    raise last_exc


def send_telegram(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    resp = request_with_retry(
        "POST",
        url,
        json={
            "chat_id": CHAT_ID,
            "text": text,
            "disable_web_page_preview": False,
        },
        timeout=15,
    )
    print(f"Telegram status: {resp.status_code}")


def send_alerts(alerts):
    if not alerts:
        return

    chunk = ""
    for msg in alerts:
        candidate = f"{chunk}\n\n{msg}".strip() if chunk else msg
        if len(candidate) > 3800:
            if chunk:
                send_telegram(chunk)
            chunk = msg
        else:
            chunk = candidate

    if chunk:
        send_telegram(chunk)


def fetch_products():
    current = {}
    page = 1

    while True:
        resp = request_with_retry(
            "GET",
            BASE_URL,
            params={"limit": 250, "page": page},
            headers=HEADERS,
            timeout=20,
        )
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
                    "price": str(v.get("price", "")).strip(),
                }
            current[pid] = {
                "title": p.get("title", "Senza titolo"),
                "handle": p.get("handle", ""),
                "variants": variants,
            }

        if len(products) < 250:
            break
        page += 1

    return current


def save_state(state):
    tmp_file = f"{STATE_FILE}.tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp_file, STATE_FILE)


def format_variant_label(title):
    return "" if title in ("Default", "Default Title") else f" - {title}"


def main():
    current = fetch_products()
    print(f"Prodotti scaricati dallo store: {len(current)}")

    if not os.path.exists(STATE_FILE):
        save_state(current)
        send_telegram(f"Bot attivo! Monitorati {len(current)} prodotti nello store.")
        return

    with open(STATE_FILE, "r", encoding="utf-8") as f:
        previous = json.load(f)

    alerts = []

    # 1. Prodotti nuovi o aggiornati
    for pid, prod in current.items():
        link = f"https://ilblascomerchandisingstore.com/products/{prod['handle']}"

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

        prev_variants = previous[pid].get("variants", {})
        curr_variants = prod.get("variants", {})

        # Controllo varianti presenti ora: restock, esaurimento e cambio prezzo
        for vid, v in curr_variants.items():
            is_available = bool(v.get("available", False))
            prev_var = prev_variants.get(vid, {})
            was_available = bool(prev_var.get("available", False))
            var_part = format_variant_label(v["title"])

            if is_available and not was_available:
                price_part = f" (€{v['price']})" if v["price"] else ""
                alerts.append(
                    f"✅ TORNATO DISPONIBILE:\n{prod['title']}{var_part}{price_part}\n{link}"
                )
            elif not is_available and was_available:
                alerts.append(
                    f"🚫 NON PIÙ DISPONIBILE:\n{prod['title']}{var_part}\n{link}"
                )

            curr_price = str(v.get("price", "")).strip()
            prev_price = str(prev_var.get("price", "")).strip()
            if prev_price and curr_price and curr_price != prev_price:
                alerts.append(
                    f"💶 CAMBIO PREZZO:\n{prod['title']}{var_part}\nDa €{prev_price} a €{curr_price}\n{link}"
                )

        # Controllo varianti sparite dal JSON (se erano disponibili)
        for vid, prev_var in prev_variants.items():
            if vid not in curr_variants and bool(prev_var.get("available", False)):
                var_part = format_variant_label(prev_var.get("title", "Default"))
                alerts.append(
                    f"🚫 NON PIÙ DISPONIBILE (variante rimossa):\n{prod['title']}{var_part}\n{link}"
                )

    # 2. Prodotti rimossi del tutto dallo store
    for pid, prev_prod in previous.items():
        if pid not in current:
            prev_link = (
                f"https://ilblascomerchandisingstore.com/products/{prev_prod['handle']}"
                if prev_prod.get("handle")
                else ""
            )
            link_line = f"\n{prev_link}" if prev_link else ""
            alerts.append(
                f"🗑️ PRODOTTO RIMOSSO DALLO STORE:\n{prev_prod.get('title', 'Senza titolo')}{link_line}"
            )

    print(f"Nuovi avvisi generati: {len(alerts)}")
    send_alerts(alerts)
    save_state(current)


if __name__ == "__main__":
    main()
