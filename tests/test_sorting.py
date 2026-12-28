import app

CARDS = [
    {"name": "raichu", "low_price": None, "price_usd": 8.00},
    {"name": "Pikachu", "low_price": 2.00, "price_usd": 9.00},
    {"name": "abra", "low_price": None, "price_usd": None},
    {"name": "Mew", "low_price": 5.00, "price_usd": 1.00},
]


def price(card):
    return app.shown_price(card["low_price"], card["price_usd"])


def names(cards):
    return [card["name"] for card in cards]


def test_names_sort_a_to_z_ignoring_capitals():
    assert names(app.sort_cards(CARDS, "name", "name", price)) == ["abra", "Mew", "Pikachu", "raichu"]


def test_prices_use_the_shown_price_and_put_unpriced_cards_last():
    assert names(app.sort_cards(CARDS, "price_low", "name", price)) == ["Pikachu", "Mew", "raichu", "abra"]
    assert names(app.sort_cards(CARDS, "price_high", "name", price)) == ["raichu", "Mew", "Pikachu", "abra"]


def test_the_default_keeps_the_original_order_and_never_changes_the_list():
    before = list(CARDS)
    assert app.sort_cards(CARDS, "best", "name", price) == before
    app.sort_cards(CARDS, "name", "name", price)
    assert CARDS == before


def test_the_search_page_sorts_results(monkeypatch):
    monkeypatch.setattr(app, "search_printings", lambda game, query: [dict(card, card_id=card["name"], game="pokemon", set_name="Test", number="1", version=None, image_url=None, listing_url=None) for card in CARDS])
    monkeypatch.setattr(app, "_recent_searches", {})
    monkeypatch.setattr(app.db, "get_watchlist", lambda user_id: [])
    browser = app.app.test_client()
    with browser.session_transaction() as session:
        session["user"] = {"id": "1", "username": "Tester", "avatar": None}

    page = browser.get("/search?game=pokemon&q=pika&sort=price_high").text
    assert page.index("raichu") < page.index("Mew") < page.index("Pikachu") < page.index("abra")
    assert "<option value=\"price_high\" selected>" in page
