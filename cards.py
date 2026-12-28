import gzip
import json
import re
import tempfile
import time
from urllib.parse import quote, quote_plus, unquote


import requests

import db
import tcgcsv

HEADERS = {
    "User-Agent": "Foilbeat/0.3 (Discord bot; github.com/ByteSeale/Foilbeat)",
    "Accept": "application/json",
}

SCRYFALL_URL = "https://api.scryfall.com"

SEARCH_CACHE_SECONDS = 600
MAX_RESULTS = 100  # the most cards one search can return
_search_cache = {}
_card_cache = {}


def _to_float(value):
    """Turn a price from an API (text, number or missing) into a float or None."""
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _tcgplayer_search(game_slug, text):
    """A TCGplayer search link, for cards whose API has no direct listing link."""
    return f"https://www.tcgplayer.com/search/{game_slug}/product?q={quote_plus(text)}"


# ----- Magic: The Gathering (Scryfall) -----
MTG_CATEGORY = 1 
MTG_FINISHES = {
    "nonfoil": ("Non-foil", "usd"),
    "foil": ("Foil", "usd_foil"),
    "etched": ("Etched foil", "usd_etched"),
}


def _mtg_image(card):
    """Most cards have one image; double-faced cards keep theirs on each face."""
    image = card.get("image_uris", {}).get("normal")
    if not image and card.get("card_faces"):
        image = card["card_faces"][0].get("image_uris", {}).get("normal")
    return image


def _mtg_version(card, finish):
    """One finish of one Magic printing, in Foilbeat's standard format."""
    label, price_key = MTG_FINISHES[finish] 
    listing_url = card.get("purchase_uris", {}).get("tcgplayer")
    if finish == "etched" and card.get("tcgplayer_etched_id"):
        listing_url = f"https://www.tcgplayer.com/product/{card['tcgplayer_etched_id']}" 
    product = card.get("tcgplayer_etched_id" if finish == "etched" else "tcgplayer_id")
    printing = "Normal" if finish == "nonfoil" else "Foil"
    return {
        "card_id": f"{card['id']}|{finish}",
        "name": card["name"],
        "game": "mtg",
        "number": card.get("collector_number"),
        "set_name": card.get("set_name"),
        "version": label,
        "price_usd": _to_float(card.get("prices", {}).get(price_key)),
        "low_price": None,
        "_price_key": f"{product}|{printing}",
        "image_url": _mtg_image(card),
        "listing_url": listing_url,
    }


def _add_low_prices(versions):
    """Fill in the cheapest listing for many Magic versions with one lookup,
    then remove the price keys so they aren't saved or shown anywhere."""
    keys = [version.pop("_price_key") for version in versions]
    prices = tcgcsv.low_prices("mtg", keys)
    for version, key in zip(versions, keys):
        version["low_price"] = prices.get(key)
    return versions


def _mtg_versions(card):
    """Every finish a Magic printing was made in."""
    finishes = card.get("finishes") or ["nonfoil"]
    return [_mtg_version(card, f) for f in finishes if f in MTG_FINISHES]


def get_mtg_card(card_id):
    """One Magic card version. Old IDs with no finish count as non-foil."""
    scryfall_id, _, finish = card_id.partition("|")
    response = requests.get(
        f"{SCRYFALL_URL}/cards/{quote(scryfall_id, safe='')}", headers=HEADERS, timeout=15
    )
    if response.status_code != 200:
        return None
    card = _mtg_version(response.json(), finish if finish in MTG_FINISHES else "nonfoil")
    card["card_id"] = card_id
    return _add_low_prices([card])[0]


def search_mtg(query):
    """Magic printings matching a name, one result per finish."""
    response = requests.get(
        f"{SCRYFALL_URL}/cards/search",
        params={"q": query, "unique": "prints", "order": "released"},
        headers=HEADERS,
        timeout=15,
    )
    if response.status_code == 404:
        return []
    response.raise_for_status()
    name = query.strip().lower()
    printings = response.json().get("data", [])
    printings.sort(key=lambda card: card["name"].lower() != name)
    versions = [version for card in printings for version in _mtg_versions(card)]
    return _add_low_prices(versions[:MAX_RESULTS])


def fetch_all_mtg_prices(min_price=1.0):
    """Every Magic card version worth at least min_price, from Scryfall's daily bulk file."""
    info = requests.get(f"{SCRYFALL_URL}/bulk-data/default_cards", headers=HEADERS, timeout=15)
    info.raise_for_status()
    download_uri = info.json()["jsonl_download_uri"]

    versions = []
    with tempfile.TemporaryFile() as file:
        with requests.get(download_uri, headers=HEADERS, stream=True, timeout=60) as response:
            response.raise_for_status()
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                file.write(chunk)

        file.seek(0)
        with gzip.open(file, "rt", encoding="utf-8") as lines:
            for line in lines:
                if not line.strip():
                    continue
                card = json.loads(line)
                for version in _mtg_versions(card):
                    if version["price_usd"] is not None and version["price_usd"] >= min_price:
                        versions.append(version)

    return _add_low_prices(versions)

# ----- Any game from TCGplayer, through TCGCSV -----


def get_tcgcsv_card(game, card_id):
    """One card printing from a TCGCSV game, by its Foilbeat ID, like "454515|Normal".
    The bot looks in memory. The website asks the database for just this card."""
    cards = tcgcsv.loaded_cards(game)
    if not cards:
        return db.get_tcgcsv_card(game, card_id)
    for card in cards:
        if card["card_id"] == card_id:
            return card
    return None


# ----- One Piece (TCGplayer data, through TCGCSV) -----

ONEPIECE_CATEGORY = 68


def _search_key(text):
    """Text squashed for searching: "Monkey.D.Luffy" -> "monkeydluffy"."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def get_onepiece_card(card_id):
    """One One Piece card printing, by its Foilbeat ID, like "454515|Normal"."""
    return get_tcgcsv_card("onepiece", card_id)


def search_tcgcsv(game, query):
    """Cards from a TCGCSV game whose name or number matches, one result per printing.
    The bot searches memory. The website asks the database for just the matches."""
    key = _search_key(query)
    if not key:
        return []
    cards = tcgcsv.loaded_cards(game)
    if not cards:
        return db.search_tcgcsv_cards(game, key, MAX_RESULTS)
    matches = [
        card for card in cards
        if key in _search_key(card["name"]) or key in _search_key(card["number"])
    ]
    matches.sort(key=lambda card: _search_key(card["name"]) != key)
    return matches[:MAX_RESULTS]


def fetch_all_tcgcsv_prices(game, min_price=1.0):
    """Every printing in a TCGCSV game worth at least min_price. Waits for the full
    download if it isn't loaded yet, which is fine for the bot's once-a-day job."""
    cards = tcgcsv.get_all_cards(TCGCSV_GAMES[game], game)
    return [
        card for card in cards
        if card["price_usd"] is not None and card["price_usd"] >= min_price
    ]


def search_onepiece(query):
    """One Piece cards whose name or number matches, one result per printing."""
    return search_tcgcsv("onepiece", query)


def fetch_all_onepiece_prices(min_price=1.0):
    """Every One Piece card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("onepiece", min_price)


# ----- Yu-Gi-Oh! (TCGplayer data, through TCGCSV) -----

YUGIOH_CATEGORY = 2


def get_yugioh_card(card_id):
    """One Yu-Gi-Oh! card printing, by its Foilbeat ID, like "486040|1st Edition"."""
    return get_tcgcsv_card("yugioh", card_id)


def search_yugioh(query):
    """Yu-Gi-Oh! cards whose name or set code matches, one result per printing."""
    return search_tcgcsv("yugioh", query)


def fetch_all_yugioh_prices(min_price=1.0):
    """Every Yu-Gi-Oh! card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("yugioh", min_price)


# ----- Pokémon (TCGplayer data, through TCGCSV) -----

POKEMON_CATEGORY = 3


def get_pokemon_card(card_id):
    """One Pokémon card printing, by its Foilbeat ID, like "42382|Holofoil"."""
    return get_tcgcsv_card("pokemon", card_id)


def search_pokemon(query):
    """Pokémon cards whose name or number matches, one result per printing."""
    return search_tcgcsv("pokemon", query)


def fetch_all_pokemon_prices(min_price=1.0):
    """Every Pokémon card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("pokemon", min_price)


# ----- Riftbound (TCGplayer data, through TCGCSV) -----

RIFTBOUND_CATEGORY = 89


def get_riftbound_card(card_id):
    """One Riftbound card printing, by its Foilbeat ID, like "652771|Foil"."""
    return get_tcgcsv_card("riftbound", card_id)


def search_riftbound(query):
    """Riftbound cards whose name or number matches, one result per printing."""
    return search_tcgcsv("riftbound", query)


def fetch_all_riftbound_prices(min_price=1.0):
    """Every Riftbound card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("riftbound", min_price)


# ----- Lorcana (TCGplayer data, through TCGCSV) -----

LORCANA_CATEGORY = 71


def get_lorcana_card(card_id):
    """One Lorcana card printing, by its Foilbeat ID, like "485360|Cold Foil"."""
    return get_tcgcsv_card("lorcana", card_id)


def search_lorcana(query):
    """Lorcana cards whose name or number matches, one result per printing."""
    return search_tcgcsv("lorcana", query)


def fetch_all_lorcana_prices(min_price=1.0):
    """Every Lorcana card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("lorcana", min_price)


# ----- Gundam (TCGplayer data, through TCGCSV) -----

GUNDAM_CATEGORY = 86


def get_gundam_card(card_id):
    """One Gundam card printing, by its Foilbeat ID, like "643150|Normal"."""
    return get_tcgcsv_card("gundam", card_id)


def search_gundam(query):
    """Gundam cards whose name or number matches, one result per printing."""
    return search_tcgcsv("gundam", query)


def fetch_all_gundam_prices(min_price=1.0):
    """Every Gundam card printing worth at least min_price."""
    return fetch_all_tcgcsv_prices("gundam", min_price)


# Games whose cards come from TCGplayer through TCGCSV: game -> TCGplayer category
TCGCSV_GAMES = {
    "onepiece": ONEPIECE_CATEGORY,
    "yugioh": YUGIOH_CATEGORY,
    "pokemon": POKEMON_CATEGORY,
    "riftbound": RIFTBOUND_CATEGORY,
    "lorcana": LORCANA_CATEGORY,
    "gundam": GUNDAM_CATEGORY,
}


def start_background_loading(download=False):
    """Load every TCGCSV game's cards in the background, and keep them fresh.
    Only the bot uses this. The website looks up just the cards it needs in the database."""
    for game, category_id in TCGCSV_GAMES.items():
        tcgcsv.keep_loaded(category_id, game, download)
    tcgcsv.keep_loaded(MTG_CATEGORY, "mtg", download)

# ----- One entry point for every game -----


def price_note(game):
    """A short note about how often a game's prices update, or None if it needs none."""
    if game == "mtg" or game in TCGCSV_GAMES:
        return "Prices for this game update once a day."
    return None

def cheapest_listing(game, card_id, listing_url=None):                     
    """The lowest price anyone is asking for a card on TCGplayer, in any condition.
    None if we don't know it."""                                      
    if game == "mtg":
        number = re.search(r"/product/(\d+)", unquote(listing_url or ""))
        if not number:
            return None
        printing = "Foil" if card_id.endswith(("|foil", "|etched")) else "Normal"
        return tcgcsv.low_price("mtg", f"{number[1]}|{printing}")
    if game not in TCGCSV_GAMES:
        return None
    card = get_tcgcsv_card(game, card_id)
    return card.get("low_price") if card else None

GET_CARD = {
    "mtg": get_mtg_card,
    "pokemon": get_pokemon_card,
    "yugioh": get_yugioh_card,
    "onepiece": get_onepiece_card,
    "riftbound": get_riftbound_card,
    "lorcana": get_lorcana_card,
    "gundam": get_gundam_card,
}

SEARCH = {
    "mtg": search_mtg,
    "pokemon": search_pokemon,
    "yugioh": search_yugioh,
    "onepiece": search_onepiece,
    "riftbound": search_riftbound,
    "lorcana": search_lorcana,
    "gundam": search_gundam,
}


def get_card_by_id(game, card_id):
    """Fetch one exact card version by its Foilbeat ID."""
    getter = GET_CARD.get(game)
    return getter(card_id) if getter else None


def search_printings(game, query):
    """Search one game by name. Every result is one version you can track.
    Results are remembered for a few minutes, so repeat searches are instant."""
    searcher = SEARCH.get(game)
    if not searcher or not query:
        return []

    key = (game, query.strip().lower())
    saved = _search_cache.get(key)
    if saved and time.time() - saved[0] < SEARCH_CACHE_SECONDS:
        return saved[1]

    results = searcher(query)
    if len(_search_cache) > 500:
        _search_cache.clear()
        _card_cache.clear()

    now = time.time()
    _search_cache[key] = (now, results)
    for card in results:
        _card_cache[(game, card["card_id"])] = (now, card)
    return results


def get_cached_card(game, card_id):
    """A card from a recent search, or None if it isn't saved (or is too old)."""
    saved = _card_cache.get((game, card_id))
    if saved and time.time() - saved[0] < SEARCH_CACHE_SECONDS:
        return saved[1]
    return None


def search_card(game, name):
    """The first search match for a name, for the bot's /price command."""
    results = search_printings(game, name)
    return results[0] if results else None

