import cards
import tcgcsv

LINK = "https://partner.tcgplayer.com/c/1/2/3?u=https%3A%2F%2Fwww.tcgplayer.com%2Fproduct%2F111"


def load_pretend_prices(monkeypatch):
    """Pretend the bot already downloaded a few Magic prices."""
    prices = [
        {"card_id": "111|Normal", "low_price": 5.00},
        {"card_id": "111|Foil", "low_price": 9.00},
        {"card_id": "222|Foil", "low_price": 20.00},
    ]
    monkeypatch.setattr(tcgcsv, "_games", {"mtg": ("today", prices)})
    monkeypatch.setattr(tcgcsv, "_low_prices", {})


def test_each_magic_finish_gets_its_own_price(monkeypatch):
    load_pretend_prices(monkeypatch)
    card = {"id": "abc", "name": "Test Card", "tcgplayer_id": 111, "tcgplayer_etched_id": 222}

    versions = [cards._mtg_version(card, finish) for finish in ("nonfoil", "foil", "etched")]
    nonfoil, foil, etched = cards._add_low_prices(versions)

    assert (nonfoil["low_price"], foil["low_price"], etched["low_price"]) == (5.00, 9.00, 20.00)
    assert "_price_key" not in foil


def test_watchlist_magic_prices_come_from_the_link(monkeypatch):
    load_pretend_prices(monkeypatch)

    assert cards.cheapest_listing("mtg", "abc|nonfoil", LINK) == 5.00
    assert cards.cheapest_listing("mtg", "abc|foil", LINK) == 9.00
    assert cards.cheapest_listing("mtg", "abc|foil") is None