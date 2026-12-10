from concurrent.futures import ThreadPoolExecutor

import requests

SCRYFALL_SEARCH_URL = "https://api.scryfall.com/cards/named"
TCGDEX_URL = "https://api.tcgdex.net/v2/en/cards"

HEADERS = {
        "User-Agent": "CardWatch/0.2 (Discord bot; github.com/ByteSeale/cardwatch)",
        "Accept": "application/json",
}



def search_mtg_card(name):
    """Search Scryfall for an exact/fuzzy-matched MTG card by name."""
    response = requests.get(SCRYFALL_SEARCH_URL, params={"fuzzy": name}, headers=HEADERS)
    if response.status_code != 200:
        return None

    data = response.json()
    price = data.get("prices", {}).get("usd")

    return {
        "card_id": data["id"],
        "name": data["name"],
        "game": "mtg",
        "price_usd": float(price) if price else None,
        "image_url": data.get("image_uris", {}).get("normal"),
        "set_name": data.get("set_name"),
    }


def search_pokemon_card(name):
    """Search TCGdex for a Pokemon card by name, return the first match."""
    printings = get_pokemon_printings(name, limit=1)
    return printings[0] if printings else None


def search_card(game, name):
    """Dispatch to the right API based on game."""
    if game == "mtg":
        return search_mtg_card(name)
    elif game == "pokemon":
        return search_pokemon_card(name)
    elif game == "yugioh":
        return search_yugioh_card(name)
    elif game == "onepiece":
        return search_onepiece_card(name)
    return None


def get_mtg_printings(partial_name):
    """Return up to 25 MTG printings matching a partial name, for autocomplete."""
    if not partial_name:
        return []
    response = requests.get(
        "https://api.scryfall.com/cards/search",
        params={"q": partial_name, "unique": "prints", "order": "released"},
        headers=HEADERS,
    )
    if response.status_code != 200:
        return []
    return response.json().get("data", [])[:25]


def _tcgdex_price(card):
    """TCGplayer prices are split by version (holofoil, normal...). Use the first market price."""
    tcgplayer = (card.get("pricing") or {}).get("tcgplayer") or {}
    for version in tcgplayer.values():
        if isinstance(version, dict) and version.get("marketPrice"):
            return version["marketPrice"]
    return None


def get_pokemon_card(card_id):
    """Fetch one Pokemon card from TCGdex, in CardWatch's standard format."""
    response = requests.get(f"{TCGDEX_URL}/{card_id}", headers=HEADERS, timeout=15)
    if response.status_code != 200:
        return None

    card = response.json()
    image = card.get("image")
    return {
        "card_id": card["id"],
        "name": card["name"],
        "game": "pokemon",
        "price_usd": _tcgdex_price(card),
        "image_url": f"{image}/high.webp" if image else None,
        "set_name": card.get("set", {}).get("name"),
    }


def get_pokemon_printings(partial_name, limit=24):
    """Search TCGdex by name, then open every match at the same time to get its set and price."""
    if not partial_name:
        return []
    response = requests.get(
        TCGDEX_URL,
        params={"name": partial_name, "pagination:itemsPerPage": limit},
        headers=HEADERS,
        timeout=15,
    )
    response.raise_for_status()
    ids = [c["id"] for c in response.json()]

    with ThreadPoolExecutor(max_workers=8) as pool:
        cards = pool.map(get_pokemon_card, ids)
    return [c for c in cards if c]


def get_card_by_id(game, card_id):
    """Fetch one exact card printing by its API ID."""
    if game == "mtg":
        response = requests.get(f"https://api.scryfall.com/cards/{card_id}", headers=HEADERS)
        if response.status_code != 200:
            return None
        data = response.json()
        price = data.get("prices", {}).get("usd")
        return {
            "card_id": data["id"],
            "name": data["name"],
            "game": "mtg",
            "price_usd": float(price) if price else None,
            "image_url": data.get("image_uris", {}).get("normal"),
            "set_name": data.get("set_name"),
        }
    elif game == "pokemon":
        return get_pokemon_card(card_id)
    elif game == "yugioh":
        return get_yugioh_card_by_set_code(card_id)
    elif game == "onepiece":
        response = requests.get(f"{OPTCG_CARD_URL}/{card_id}/", headers=HEADERS)
        if response.status_code != 200:
            return None
        data = response.json()
        if not data:
            return None
        card = data[0]
        return {
            "card_id": card["card_set_id"],
            "name": card["card_name"],
            "game": "onepiece",
            "price_usd": card.get("market_price"),
            "image_url": card.get("card_image"),
            "set_name": card.get("set_name"),
        }
    return None


YGO_SEARCH_URL = "https://db.ygoprodeck.com/api/v7/cardinfo.php"
OPTCG_FILTERED_URL = "https://optcgapi.com/api/sets/filtered/"
OPTCG_CARD_URL = "https://optcgapi.com/api/sets/card"


def search_yugioh_card(name):
    """Search YGOPRODeck for a Yu-Gi-Oh! card by fuzzy name match."""
    response = requests.get(YGO_SEARCH_URL, params={"fname": name}, headers=HEADERS)
    if response.status_code != 200:
        return None

    data = response.json().get("data", [])
    if not data:
        return None

    card = data[0]
    price = None
    if card.get("card_prices"):
        p = card["card_prices"][0].get("tcgplayer_price")
        price = float(p) if p else None

    image = None
    if card.get("card_images"):
        image = card["card_images"][0].get("image_url")

    set_name = card["card_sets"][0]["set_name"] if card.get("card_sets") else "N/A"

    return {
        "card_id": str(card["id"]),
        "name": card["name"],
        "game": "yugioh",
        "price_usd": price,
        "image_url": image,
        "set_name": set_name,
    }


def search_onepiece_card(name):
    """Search OPTCG API for a One Piece card by name."""
    response = requests.get(OPTCG_FILTERED_URL, params={"card_name": name}, headers=HEADERS)
    if response.status_code != 200:
        return None

    data = response.json()
    if not data:
        return None

    card = data[0]
    return {
        "card_id": card["card_set_id"],
        "name": card["card_name"],
        "game": "onepiece",
        "price_usd": card.get("market_price"),
        "image_url": card.get("card_image"),
        "set_name": card.get("set_name"),
    }
def get_yugioh_printings(partial_name):
    """Return Yu-Gi-Oh! set printings matching a partial name, for autocomplete."""
    if not partial_name:
        return []
    response = requests.get(YGO_SEARCH_URL, params={"fname": partial_name}, headers=HEADERS)
    if response.status_code != 200:
        return []

    cards = response.json().get("data", [])
    results = []
    for card in cards[:10]:
        for cs in card.get("card_sets", [{"set_name": "N/A", "set_code": "N/A"}]):
            results.append({
                "unique_id": f"{card['id']}|{cs['set_code']}",
                "name": card["name"],
                "set_name": cs["set_name"],
                "image_url": card["card_images"][0]["image_url"] if card.get("card_images") else None,
                "price_usd": cs.get("set_price"),
            })
    return results[:25]


def get_onepiece_printings(partial_name):
    """Return One Piece printings matching a partial name, for autocomplete."""
    if not partial_name:
        return []
    response = requests.get(OPTCG_FILTERED_URL, params={"card_name": partial_name}, headers=HEADERS)
    if response.status_code != 200:
        return []
    return response.json()[:25]


def get_yugioh_card_by_set_code(unique_id):
    """Fetch a specific Yu-Gi-Oh! card+set printing using the 'card_id|set_code' unique_id."""
    card_id, set_code = unique_id.split("|", 1)
    response = requests.get(YGO_SEARCH_URL, params={"id": card_id}, headers=HEADERS)
    if response.status_code != 200:
        return None

    data = response.json().get("data", [])
    if not data:
        return None
    card = data[0]

    matching_set = None
    for cs in card.get("card_sets", []):
        if cs["set_code"] == set_code:
            matching_set = cs
            break
    if not matching_set:
        matching_set = card.get("card_sets", [{}])[0] if card.get("card_sets") else {}

    price = matching_set.get("set_price")
    image = card["card_images"][0]["image_url"] if card.get("card_images") else None

    return {
        "card_id": f"{card['id']}|{matching_set.get('set_code', 'N/A')}",
        "name": card["name"],
        "game": "yugioh",
        "price_usd": float(price) if price else None,
        "image_url": image,
        "set_name": matching_set.get("set_name", "N/A"),
    }


def _to_float(value):
    """Turn a price from an API (text, number or missing) into a float or None."""
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def search_printings(game, query):
    """Search one game for printings matching a name, all in the same format."""
    if game == "mtg":
        results = []
        for c in get_mtg_printings(query):
            image = c.get("image_uris", {}).get("normal")
            if not image and c.get("card_faces"):
                image = c["card_faces"][0].get("image_uris", {}).get("normal")
            results.append({
                "card_id": c["id"],
                "name": c["name"],
                "set_name": c.get("set_name"),
                "image_url": image,
                "price_usd": _to_float(c.get("prices", {}).get("usd")),
            })
        return results

    if game == "pokemon":
        return get_pokemon_printings(query)

    if game == "yugioh":
        return [
            {
                "card_id": c["unique_id"],
                "name": c["name"],
                "set_name": c["set_name"],
                "image_url": c.get("image_url"),
                "price_usd": _to_float(c.get("price_usd")),
            }
            for c in get_yugioh_printings(query)
        ]

    if game == "onepiece":
        return [
            {
                "card_id": c["card_set_id"],
                "name": c["card_name"],
                "set_name": c.get("set_name"),
                "image_url": c.get("card_image"),
                "price_usd": _to_float(c.get("market_price")),
            }
            for c in get_onepiece_printings(query)
        ]

    return []