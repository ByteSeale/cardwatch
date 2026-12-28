import os

import pytest
from dotenv import load_dotenv

load_dotenv()
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL or TEST_DATABASE_URL == os.getenv("DATABASE_URL"):
    raise RuntimeError("Set TEST_DATABASE_URL in .env to a separate, empty database.")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

import db


@pytest.fixture
def empty_prices():
    """Start a test with the price tables built and empty."""
    db.init_db()
    with db.get_connection() as conn:
        conn.execute("TRUNCATE daily_prices, card_details, price_history, tracked_cards, saved_games, tcgcsv_cards")