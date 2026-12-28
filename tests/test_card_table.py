import cards
import db
import tcgcsv


def pretend_card(card_id, name, number="001", low_price=None):
    """A pretend TCGCSV card with everything Foilbeat saves."""
    return {
        "card_id": card_id, "name": name, "number": number, "game": "pokemon",
        "set_name": "Test Set", "version": "Normal", "price_usd": 10.0,
        "low_price": low_price, "image_url": None, "listing_url": None,
    }


def save_pretend_game(monkeypatch):
    """Save three pretend Pokemon cards, and empty memory like on the website."""
    monkeypatch.setattr(tcgcsv, "_games", {})
    db.save_game("pokemon", "today", [
        pretend_card("1|Normal", "Pikachu ex", "SV001", 4.00),
        pretend_card("2|Normal", "Pikachu", "SV002", 1.50),
        pretend_card("3|Normal", "Raichu", "SV003"),
    ])


def test_the_website_finds_one_card_in_the_database(empty_prices, monkeypatch):
    save_pretend_game(monkeypatch)

    assert cards.get_tcgcsv_card("pokemon", "3|Normal")["name"] == "Raichu"
    assert cards.get_tcgcsv_card("pokemon", "999|Normal") is None


def test_the_website_searches_the_database_exact_names_first(empty_prices, monkeypatch):
    save_pretend_game(monkeypatch)

    names = [card["name"] for card in cards.search_tcgcsv("pokemon", "pika-chu")]
    assert names == ["Pikachu", "Pikachu ex"]
    assert [card["name"] for card in cards.search_tcgcsv("pokemon", "sv003")] == ["Raichu"]


def test_cheapest_prices_come_back_in_one_lookup(empty_prices, monkeypatch):
    save_pretend_game(monkeypatch)

    prices = tcgcsv.low_prices("pokemon", ["1|Normal", "3|Normal", "999|Normal"])
    assert prices == {"1|Normal": 4.00}


def test_saving_a_game_again_replaces_its_cards(empty_prices, monkeypatch):
    save_pretend_game(monkeypatch)
    db.save_game("pokemon", "tomorrow", [pretend_card("2|Normal", "Pikachu", "SV002")])

    assert cards.get_tcgcsv_card("pokemon", "1|Normal") is None
    assert cards.get_tcgcsv_card("pokemon", "2|Normal")["name"] == "Pikachu"


def test_starting_up_copies_saved_games_into_the_card_table(empty_prices, monkeypatch):
    save_pretend_game(monkeypatch)
    with db.get_connection() as conn:
        conn.execute("TRUNCATE tcgcsv_cards")

    db.init_db()

    assert cards.get_tcgcsv_card("pokemon", "2|Normal")["name"] == "Pikachu"
    assert [card["name"] for card in cards.search_tcgcsv("pokemon", "raichu")] == ["Raichu"]
