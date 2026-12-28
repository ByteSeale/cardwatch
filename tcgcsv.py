import re
import threading
import time

import requests

import db

TCGCSV_URL = "https://tcgcsv.com/tcgplayer"
LAST_UPDATED_URL = "https://tcgcsv.com/last-updated.txt"
HEADERS = {
    "User-Agent": "Foilbeat/0.3 (Discord bot; github.com/ByteSeale/Foilbeat)",
    "Accept": "application/json",
}
REQUEST_GAP = 0.1  # seconds to wait before each request, as TCGCSV asks
MAX_FAILED_SETS = 10  # give up on a download after this many sets fail
PRICES_ONLY = {"mtg"}  # games whose cards come from another site, so we only need prices 

_games = {}  # each game's (updated, cards)
_low_prices = {}
_lock = threading.Lock()  # only one game loads at a time


def _get_results(path):
    """Download one TCGCSV list, like "68/groups". Not saved: only finished cards are kept."""
    time.sleep(REQUEST_GAP)
    response = requests.get(f"{TCGCSV_URL}/{path}", headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json().get("results", [])


def _card_number(product):
    """The card's number, like "OP01-003", or None for sealed products like booster boxes."""
    for item in product.get("extendedData",[]):
        if item.get("name") == "Number":
            return item.get("value")


def _extended(product, field):
    """One of TCGplayer's extra card details, like "Rarity", or None if the card doesn't have it."""
    for item in product.get("extendedData", []):
        if item.get("name") == field:
            return item.get("value")
    return None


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
        # Some names repeat the card's number, and TCGplayer writes a missing rarity as "None".
        extras = [extra for extra in _name_extras(product["name"]) if extra != number]
        rarity = _extended(product, "Rarity")
        if rarity == "None":
            rarity = None
        for price in prices_by_product.get(product["productId"]) or [{}]:
            printing = price.get("subTypeName") or "Normal"
            cards.append({
                "card_id": f"{product['productId']}|{printing}",
                "name": name,
                "game": game,
                "number": number,
                "set_name": group["name"],
                "version": " · ".join(dict.fromkeys(part for part in extras + [rarity, printing] if part)),
                "price_usd": price.get("marketPrice"),
                "low_price": price.get("lowPrice"),
                "image_url": product.get("imageUrl"),
                "listing_url": product.get("url"),
            })

    return cards


def get_set_prices(category_id, game, group):
    """The cheapest listing for every printing in one set. Prices only, for games
    whose cards come from somewhere else, like Magic."""
    prices = _get_results(f"{category_id}/{group['groupId']}/prices")
    return [
        {
            "card_id": f"{price['productId']}|{price.get('subTypeName') or 'Normal'}",
            "set_name": group["name"],
            "low_price": price["lowPrice"],
        }
        for price in prices
        if price.get("lowPrice")
    ]


def _last_updated():
    """When TCGCSV last published new prices. It does this once a day, around 20:00 UTC."""
    response = requests.get(LAST_UPDATED_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.text.strip()


def _download_game(category_id, game):
    """Download every card in one game. A set that fails keeps the cards it had before."""
    cards = []
    failed = 0
    get_cards = get_set_prices if game in PRICES_ONLY else get_set_cards
    for group in _get_results(f"{category_id}/groups"):
        try:
            cards += get_cards(category_id, game, group)
        except requests.RequestException as err:
            failed += 1
            if failed > MAX_FAILED_SETS:
                raise RuntimeError("too many sets failed, keeping the saved cards") from err
            cards += [c for c in loaded_cards(game) if c["set_name"] == group["name"]]

    if not cards:
        raise RuntimeError("TCGCSV sent no cards, keeping the saved ones")
    return cards


def refresh_game(category_id, game, download=False):
    """Bring one game's cards up to date from the database. With download=True, also
    download them from TCGCSV, but only if it has published something new."""
    with _lock:
        saved_updated = db.get_saved_game_updated(game)
        loaded_updated = _games[game][0] if game in _games else None
        # The database has newer prices than what we have loaded, so we replace the cards.
        if saved_updated and saved_updated != loaded_updated:
            _games[game] = db.load_saved_game(game)

        # Only the bot downloads. If the website did too, we could exceed TCGCSV's request limit.
        if not download:
            return

        # Check the date first, so we don't use 1,800 requests when nothing has changed.
        newest = _last_updated()
        if newest != saved_updated:
            cards = _download_game(category_id, game)
            db.save_game(game, newest, cards)
            _games[game] = (newest, cards)
            print(f"TCGCSV: downloaded {len(cards)} {game} cards, published {newest}")


def get_all_cards(category_id, game):
    """Every single card in one game. Waits for the first load if it isn't finished yet."""
    if game not in _games:
        refresh_game(category_id, game, download=True)
    return loaded_cards(game)


def loaded_cards(game):
    """The cards already loaded for a game, without waiting. Empty while the first load runs."""
    saved = _games.get(game)
    return saved[1] if saved else []


def low_prices(game, card_ids):
    """The cheapest listing for many card printings, as {card_id: price}.
    The bot has every card in memory. The website asks the database for just these."""
    if game not in _games:
        return db.get_low_prices(game, card_ids)
    updated, cards = _games[game]
    if game not in _low_prices or _low_prices[game][0] != updated:
        _low_prices[game] = (updated, {c["card_id"]: c["low_price"] for c in cards})
    prices = _low_prices[game][1]
    return {card_id: prices[card_id] for card_id in card_ids if prices.get(card_id) is not None}


def low_price(game, card_id):
    """The cheapest listing for one card printing, or None if we don't know it."""
    return low_prices(game, [card_id]).get(card_id)


def keep_loaded(category_id, game, download=False):
    """Load a game's cards now, in the background, then check for newer ones every 30 minutes,
    so nobody ever waits for TCGplayer."""
    def check_forever():
        while True:
            try:
                refresh_game(category_id, game, download)
            except Exception as err:
                print(f"TCGCSV load failed for {game}: {err}")

            # The website checks every minute until the bot has saved the first cards.
            waiting_for_bot = not download and game not in _games
            time.sleep(60 if waiting_for_bot else 30 * 60)

    threading.Thread(target=check_forever, daemon=True).start()
