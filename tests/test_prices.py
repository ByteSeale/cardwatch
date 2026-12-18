from datetime import date

import db


def make_card(card_id, price, low_price=None):
    """A pretend card with everything save_daily_prices needs."""
    return {
        "card_id": card_id, "name": card_id, "set_name": "Test Set", "version": "Normal",
        "image_url": None, "listing_url": None, "price_usd": price, "low_price": low_price,
    }


def test_saving_prices_keeps_the_cheapest_listing(empty_prices):
    db.save_daily_prices("pokemon", [make_card("raichu", 314.73, 290.00)], date(2026, 12, 18))

    with db.get_connection() as conn:
        row = conn.execute("SELECT price_usd, low_price FROM daily_prices").fetchone()

    assert row["price_usd"] == 314.73
    assert row["low_price"] == 290.00


DAY_1 = date(2026, 12, 17)
DAY_2 = date(2026, 12, 18)


def drop_names():
    """The names of the cards the carousel would show."""
    return [drop["card_name"] for drop in db.get_price_drops()]


def test_a_real_drop_is_shown(empty_prices):
    db.save_daily_prices("pokemon", [make_card("pikachu", 20.00, 18.00)], DAY_1)
    db.save_daily_prices("pokemon", [make_card("pikachu", 15.00, 14.00)], DAY_2)

    assert drop_names() == ["pikachu"]


def test_prices_saved_without_a_listing_are_skipped(empty_prices):
    db.save_daily_prices("pokemon", [make_card("raichu", 550.00)], DAY_1)
    db.save_daily_prices("pokemon", [make_card("raichu", 314.73, 290.00)], DAY_2)

    assert drop_names() == []


def test_drops_nobody_is_selling_near_are_skipped(empty_prices):
    db.save_daily_prices("pokemon", [make_card("geodude", 20.00, 18.00)], DAY_1)
    db.save_daily_prices("pokemon", [make_card("geodude", 15.00, 125.00)], DAY_2)

    assert drop_names() == []


def test_magic_drops_show_without_a_listing(empty_prices):
    db.save_daily_prices("mtg", [make_card("tundra", 20.00)], DAY_1)
    db.save_daily_prices("mtg", [make_card("tundra", 15.00)], DAY_2)

    assert drop_names() == ["tundra"]