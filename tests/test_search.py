import app
import db


def test_search_page_stops_after_the_limit(monkeypatch):
    db.init_db()
    monkeypatch.setattr(app, "search_printings", lambda game, query: [])
    monkeypatch.setattr(app, "_recent_searches", {})

    browser = app.app.test_client()
    with browser.session_transaction() as session:
        session["user"] = {"id": "1", "username": "Tester", "avatar": None}

    for _ in range(app.SEARCH_LIMIT):
        assert browser.get("/search?game=mtg&q=tundra").status_code == 200

    assert browser.get("/search?game=mtg&q=tundra").status_code == 429