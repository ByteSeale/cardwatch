import re
import threading
import time

import requests

TCGCSV_URL = "https://tcgcsv.com/tcgplayer"
HEADERS = {
    "User-Agent": "Foilbeat/0.3 (Discord bot; github.com/ByteSeale/Foilbeat)",
    "Accept": "application/json",
}
CACHE_SECONDS = 24 * 60 * 60

_cache = {}


def _get_results(path):
    """Download one TCGCSV list, like "68/groups", and remember it for a day."""
    saved = _cache.get(path)
    if saved and time.time() - saved[0] < CACHE_SECONDS:
        return saved[1]

    response = requests.get(f"{TCGCSV_URL}/{path}", headers=HEADERS, timeout=30)
    response.raise_for_status()
    results = response.json().get("results", [])

    _cache[path] = (time.time(), results)
    return results


def _card_number(product):
    """The card's number, like "OP01-003", or None for sealed products like booster boxes."""
    for item in product.get("extendedData",[]):
        if item.get("name") == "Number":
            return item.get("value")


def _name_extras(name):
    """The bracketed parts of a name, minus plain numbers:
    "Monkey.D.Luffy (003) (Parallel)" -> ["Parallel"]."""
    parts = re.findall(r"\(([^)]*)\)", name)
    return [part.strip() for part in parts if not part.strip().isdigit()]


def get_set_cards(category_id, game, group):
    """Every single card in one TCGplayer set, one Foilbeat card per printing."""
    group_id = group["groupId"]
    products = _get_results(f"{category_id}/{group_id}/products")
    prices = _get_results(f"{category_id}/{group_id}/prices")

    prices_by_product = {}
    for price in prices:
        prices_by_product.setdefault(price["productId"], []).append(price)

    cards = []
    for product in products:
        number = _card_number(product)
        if not number:
            continue

        name = product["name"].split(" (")[0]
        extras = _name_extras(product["name"])
        for price in prices_by_product.get(product["productId"]) or [{}]:
            printing = price.get("subTypeName") or "Normal"
            cards.append({
                "card_id": f"{product['productId']}|{printing}",
                "name": name,
                "game": game,
                "number": number,
                "set_name": group["name"],
                "version": " · ".join(extras + [printing]),
                "price_usd": price.get("marketPrice") or price.get("midPrice"),
                "image_url": product.get("imageUrl"),
                "listing_url": product.get("url"),
            })

    return cards

def get_all_cards(category_id, game):
    """Every single card in one TCGplayer game, across all of its sets."""
    cards = []
    for group in _get_results(f"{category_id}/groups"):
        try:
            cards += get_set_cards(category_id, game, group)
        except requests.RequestException:
            continue
    return cards


def keep_loaded(category_id, game):
    """Load a game's cards now, in the background, and reload them every 23 hours,
    so nobody ever waits for TCGplayer."""
    def reload_forever():
        while True:
            try:
                get_all_cards(category_id, game)
            except Exception as err:
                print(f"TCGCSV load failed for {game}: {err}")
            time.sleep(23 * 60 * 60)

    threading.Thread(target=reload_forever, daemon=True).start()