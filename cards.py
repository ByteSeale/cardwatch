from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import tempfile
import time
from urllib.parse import quote, quote_plus

import requests

HEADERS = {
    "User-Agent": "Foilbeat/0.3 (Discord bot; github.com/ByteSeale/Foilbeat)",
    "Accept": "application/json",
}

SCRYFALL_URL = "https://api.scryfall.com"
TCGDEX_URL = "https://api.tcgdex.net/v2/en/cards"
TCGDEX_SETS_URL = "https://api.tcgdex.net/v2/en/sets"
YGO_URL = "https://db.ygoprodeck.com/api/v7/cardinfo.php"

SEARCH_CACHE_SECONDS = 600
_search_cache = {}
_card_cache = {}
OPTCG_URL = "https://optcgapi.com/api/sets"
OPTCG_ALL_URL = "https://optcgapi.com/api/allSetCards/"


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
    return {
        "card_id": f"{card['id']}|{finish}",
        "name": card["name"],
        "game": "mtg",
        "set_name": card.get("set_name"),
        "version": label,
        "price_usd": _to_float(card.get("prices", {}).get(price_key)),
        "image_url": _mtg_image(card),
        "listing_url": card.get("purchase_uris", {}).get("tcgplayer"),
    }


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
    return card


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
    printings = response.json().get("data", [])[:25]
    return [version for card in printings for version in _mtg_versions(card)]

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

    return versions

# ----- Pokémon (TCGdex) -----

def _pokemon_label(key):
    """Turn a TCGdex version name like "reverse-holofoil" into "Reverse Holofoil"."""
    return " ".join(word.capitalize() for word in key.split("-"))


def _pokemon_versions(card):
    """Every TCGplayer price version of one Pokémon card."""
    image = card.get("image")
    base = {
        "card_id": card["id"],
        "name": card["name"],
        "game": "pokemon",
        "set_name": card.get("set", {}).get("name"),
        "version": None,
        "price_usd": None,
        "image_url": f"{image}/high.webp" if image else None,
        "listing_url": None,
    }

    tcgplayer = (card.get("pricing") or {}).get("tcgplayer") or {}
    versions = []
    for key, prices in tcgplayer.items():
        if not isinstance(prices, dict):
            continue
        product_id = prices.get("productId")
        versions.append({
            **base,
            "card_id": f"{card['id']}|{key}",
            "version": _pokemon_label(key),
            "price_usd": prices.get("marketPrice") or prices.get("midPrice"),
            "listing_url": f"https://www.tcgplayer.com/product/{product_id}" if product_id else None,
        })
    return versions or [base]


def _fetch_pokemon(tcgdex_id):
    """The full TCGdex record for one card, or None."""
    response = requests.get(f"{TCGDEX_URL}/{quote(tcgdex_id, safe='')}", headers=HEADERS, timeout=15)
    return response.json() if response.status_code == 200 else None

def _fetch_pokemon_quietly(tcgdex_id):
    """Like _fetch_pokemon, but returns None instead of crashing if one request fails."""
    try:
        return _fetch_pokemon(tcgdex_id)
    except requests.RequestException:
        return None

def get_pokemon_card(card_id):
    """One Pokémon card version. Old IDs with no version use the first price found."""
    card = _fetch_pokemon(card_id.split("|")[0])
    if not card:
        return None
    versions = _pokemon_versions(card)
    match = next((v for v in versions if v["card_id"] == card_id), versions[0])
    return {**match, "card_id": card_id}


def search_pokemon(query, limit=24):
    """Pokémon cards matching a name, one result per version."""
    response = requests.get(
        TCGDEX_URL,
        params={"name": query, "pagination:itemsPerPage": limit},
        headers=HEADERS,
        timeout=15,
    )
    response.raise_for_status()
    ids = [c["id"] for c in response.json()]

    with ThreadPoolExecutor(max_workers=8) as pool:
        cards = pool.map(_fetch_pokemon, ids)
    return [version for card in cards if card for version in _pokemon_versions(card)]

def fetch_all_pokemon_prices(min_price=1.0, newest_sets=10):
    """Every Pokémon card version worth at least min_price, from TCGdex's newest sets."""
    sets_response = requests.get(TCGDEX_SETS_URL, headers=HEADERS, timeout=30)
    sets_response.raise_for_status()
    newest = sets_response.json()[-newest_sets:]

    card_ids = []
    for card_set in newest:
        response = requests.get(
            f"{TCGDEX_SETS_URL}/{quote(card_set['id'], safe='')}", headers=HEADERS, timeout=30
        )
        if response.status_code != 200:
            continue
        card_ids += [c["id"] for c in response.json().get("cards", [])]

    with ThreadPoolExecutor(max_workers=4) as pool:
        full_cards = list(pool.map(_fetch_pokemon_quietly, card_ids))

    versions = []
    for card in full_cards:
        if not card:
            continue
        for version in _pokemon_versions(card):
            if version["price_usd"] is not None and version["price_usd"] >= min_price:
                versions.append(version)

    return versions

# ----- Yu-Gi-Oh! (YGOPRODeck) -----

def _yugioh_versions(card):
    """Every set printing and rarity of one Yu-Gi-Oh! card."""
    image = card["card_images"][0]["image_url"] if card.get("card_images") else None
    return [
        {
            "card_id": f"{card['id']}|{printing['set_code']}|{printing['set_rarity']}",
            "name": card["name"],
            "game": "yugioh",
            "set_name": printing.get("set_name"),
            "version": printing.get("set_rarity"),
            "price_usd": _to_float(printing.get("set_price")) or None,
            "image_url": image,
            "listing_url": card.get("ygoprodeck_url"),
        }
        for printing in card.get("card_sets", [])
    ]


def get_yugioh_card(card_id):
    """One Yu-Gi-Oh! printing. Old IDs with no rarity use the first match for that set."""
    response = requests.get(
        YGO_URL, params={"id": card_id.split("|")[0]}, headers=HEADERS, timeout=15
    )
    if response.status_code != 200:
        return None
    data = response.json().get("data", [])
    if not data:
        return None

    versions = _yugioh_versions(data[0])
    match = next((v for v in versions if v["card_id"] == card_id), None)
    if match is None:
        match = next((v for v in versions if v["card_id"].startswith(card_id + "|")), None)
    return {**match, "card_id": card_id} if match else None


def search_yugioh(query):
    """Yu-Gi-Oh! printings matching a name, one result per set and rarity."""
    response = requests.get(YGO_URL, params={"fname": query}, headers=HEADERS, timeout=15)
    if response.status_code == 400:
        return []
    response.raise_for_status()
    cards = response.json().get("data", [])[:10]
    return [version for card in cards for version in _yugioh_versions(card)][:48]

def fetch_all_yugioh_prices(min_price=1.0):
    """Every Yu-Gi-Oh! printing worth at least min_price, from YGOPRODeck's full card list."""
    response = requests.get(YGO_URL, headers=HEADERS, timeout=60)
    response.raise_for_status()

    versions = []
    for card in response.json().get("data", []):
        for version in _yugioh_versions(card):
            if version["price_usd"] is not None and version["price_usd"] >= min_price:
                versions.append(version)

    return versions


# ----- One Piece (OPTCG API) -----

def _onepiece_version(card):
    """One art of a One Piece card. The image ID (like OP01-120_p1) tells the arts apart."""
    base_name, *extras = card["card_name"].split(" (")
    extras = [e.rstrip(")") for e in extras]
    extras = [e for e in extras if e != card.get("card_set_id")]
    return {
        "card_id": card["card_image_id"],
        "name": base_name,
        "game": "onepiece",
        "set_name": card.get("set_name"),
        "version": " · ".join(extras) or "Regular",
        "price_usd": _to_float(card.get("market_price")),
        "image_url": card.get("card_image"),
        "listing_url": _tcgplayer_search(
            "one-piece-card-game", f"{base_name} {card.get('card_set_id', '')}"
        ),
    }


def get_onepiece_card(card_id):
    """One One Piece card art, by its image ID."""
    card_set_id = card_id.split("_")[0]
    response = requests.get(
        f"{OPTCG_URL}/card/{quote(card_set_id, safe='')}/", headers=HEADERS, timeout=15
    )
    if response.status_code != 200:
        return None
    data = response.json()
    if not isinstance(data, list):
        return None
    for card in data:
        if card.get("card_image_id") == card_id:
            return _onepiece_version(card)
    return None


def search_onepiece(query):
    """One Piece cards matching a name, one result per art."""
    response = requests.get(
        f"{OPTCG_URL}/filtered/", params={"card_name": query}, headers=HEADERS, timeout=15
    )
    if response.status_code == 404:
        return []
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        return []
    return [_onepiece_version(card) for card in data[:48]]

def fetch_all_onepiece_prices(min_price=1.0):
    """Every One Piece card art worth at least min_price, from the OPTCG API's full set list."""
    response = requests.get(OPTCG_ALL_URL, headers=HEADERS, timeout=60)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        return []

    versions = []
    for card in data:
        version = _onepiece_version(card)
        if version["price_usd"] is not None and version["price_usd"] >= min_price:
            versions.append(version)

    return versions

# ----- One entry point for every game -----

GET_CARD = {
    "mtg": get_mtg_card,
    "pokemon": get_pokemon_card,
    "yugioh": get_yugioh_card,
    "onepiece": get_onepiece_card,
}

SEARCH = {
    "mtg": search_mtg,
    "pokemon": search_pokemon,
    "yugioh": search_yugioh,
    "onepiece": search_onepiece,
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

