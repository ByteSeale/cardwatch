from urllib.parse import parse_qs, urlparse

import cards
from app import AFFILIATE_LINK, affiliate_url, printing_name


def test_pokemon_printing_comes_from_the_card_id():
    assert printing_name("pokemon", "85686|Reverse Holofoil") == "Reverse Holofoil"

def test_magic_foil_and_nonfoil_use_tcgplayer_names():
    assert printing_name("mtg", "abc123|foil") == "Foil"
    assert printing_name("mtg", "abc123|nonfoil") == "Normal"


def test_magic_etched_has_no_printing():
    assert printing_name("mtg", "abc123|etched") is None

def test_tcgplayer_links_get_the_affiliate_code():
    link = affiliate_url("https://www.tcgplayer.com/product/85686", "discord", "Reverse Holofoil")
    parts = parse_qs(urlparse(link).query)

    assert link.startswith(AFFILIATE_LINK)
    assert parts["subId1"] == ["discord"]
    assert parts["u"] == ["https://www.tcgplayer.com/product/85686?Printing=Reverse+Holofoil"]


def test_links_to_other_sites_do_not_change():
    url = "https://ygoprodeck.com/card/dark-magician"
    assert affiliate_url(url) == url


def test_scryfall_links_use_our_code_instead():
    scryfall_link = (
        "https://partner.tcgplayer.com/c/4931599/1830156/21018?subId1=api"
        "&u=https%3A%2F%2Fwww.tcgplayer.com%2Fproduct%2F12835%3Fpage%3D1"
    )
    link = affiliate_url(scryfall_link, "website", "Foil")
    parts = parse_qs(urlparse(link).query)

    assert link.startswith(AFFILIATE_LINK)
    assert "4931599" not in link
    assert parts["u"] == ["https://www.tcgplayer.com/product/12835?page=1&Printing=Foil"]


def test_links_hiding_an_unknown_site_are_refused():
    sneaky = "https://partner.tcgplayer.com/c/1/2/3?u=https%3A%2F%2Fevil.example"
    assert affiliate_url(sneaky) is None

def test_etched_foils_link_to_their_own_page():
    card = {
        "id": "abc123",
        "name": "Test Card",
        "tcgplayer_etched_id": 222,
        "purchase_uris": {"tcgplayer": "https://www.tcgplayer.com/product/111"},
    }

    assert cards._mtg_version(card, "etched")["listing_url"].endswith("/product/222")
    assert cards._mtg_version(card, "foil")["listing_url"].endswith("/product/111")