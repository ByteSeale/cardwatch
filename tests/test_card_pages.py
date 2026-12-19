from datetime import date, timedelta

import app
import db
from test_prices import DAY_1, DAY_2, make_card

CARD_PAGE = "/card/pokemon/raichu"


def save_card_with_history(days):
    """Save a pretend Raichu with one price on each of the last few days."""
    db.save_daily_prices("pokemon", [make_card("raichu", 314.73, 290.00)], date.today())
    with db.get_connection() as conn:
        for day in range(days):
            conn.execute(
                "INSERT INTO price_history (card_id, game, price_usd, recorded_at) "
                "VALUES ('raichu', 'pokemon', 314.73, now() - make_interval(days => %s))",
                (day,),
            )


def logged_in_browser():
    browser = app.app.test_client()
    with browser.session_transaction() as session:
        session["user"] = {"id": "1", "username": "Tester", "avatar": None}
    return browser


def test_anyone_can_see_a_card_but_not_alert_settings(empty_prices):
    save_card_with_history(3)
    page = app.app.test_client().get(CARD_PAGE)

    assert page.status_code == 200
    assert "$314.73" in page.text
    assert "Log in with Discord to track it" in page.text
    assert "Stop tracking" not in page.text


def test_people_tracking_a_card_see_their_alert_settings(empty_prices):
    save_card_with_history(3)
    db.track_card("1", "pokemon", "raichu", "raichu", 5.0, 314.73)
    page = logged_in_browser().get(CARD_PAGE)

    assert "Stop tracking" in page.text
    assert "Track this card" not in page.text


def test_other_people_never_see_your_alert_settings(empty_prices):
    save_card_with_history(3)
    db.track_card("someone else", "pokemon", "raichu", "raichu", 77.77, 314.73)
    page = logged_in_browser().get(CARD_PAGE)

    assert "Track this card" in page.text
    assert "77.77" not in page.text


def test_google_only_lists_cards_with_enough_history(empty_prices):
    save_card_with_history(2)
    browser = app.app.test_client()
    assert "noindex" in browser.get(CARD_PAGE).text
    assert CARD_PAGE not in browser.get("/sitemap.xml").text

    save_card_with_history(3)
    assert "noindex" not in browser.get(CARD_PAGE).text
    assert CARD_PAGE in browser.get("/sitemap.xml").text


def test_untracked_cards_show_their_daily_prices(empty_prices):
    for days_ago, price in ((2, 320.00), (1, 310.00), (0, 300.00)):
        day = date.today() - timedelta(days=days_ago)
        db.save_daily_prices("pokemon", [make_card("raichu", price)], day)
    page = app.app.test_client().get(CARD_PAGE)

    assert "$320.00" in page.text
    assert "No price history yet" not in page.text
    assert "noindex" in page.text


def test_unknown_cards_are_not_found(empty_prices):
    assert app.app.test_client().get("/card/pokemon/not-a-card").status_code == 404


def test_login_only_returns_to_our_own_card_pages():
    browser = app.app.test_client()
    for page, remembered in ((CARD_PAGE, CARD_PAGE), ("https://evil.example", None), ("//evil.example", None)):
        browser.get("/login", query_string={"next": page})
        with browser.session_transaction() as session:
            assert session["after_login"] == remembered


def test_the_carousel_shows_the_cheapest_listing(empty_prices):
    db.save_daily_prices("pokemon", [make_card("pikachu", 20.00, 18.00)], DAY_1)
    db.save_daily_prices("pokemon", [make_card("pikachu", 15.00, 14.00)], DAY_2)
    db.save_daily_prices("mtg", [make_card("tundra", 20.00)], DAY_1)
    db.save_daily_prices("mtg", [make_card("tundra", 15.00)], DAY_2)
    page = app.app.test_client().get("/")

    assert "tundra" in page.text
    assert "From $14.00" in page.text
    assert page.text.count("From $") == 1