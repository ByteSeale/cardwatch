import os

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    """Open a connection to Postgres. Rows come back as dictionaries."""
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    """Create the tables if they don't exist yet."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tracked_cards (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                user_id TEXT NOT NULL,
                game TEXT NOT NULL,
                card_name TEXT NOT NULL,
                card_id TEXT NOT NULL,
                alert_threshold DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                last_price DOUBLE PRECISION,
                added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (user_id, game, card_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                card_id TEXT NOT NULL,
                game TEXT NOT NULL,
                price_usd DOUBLE PRECISION,
                recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS price_history_card_idx
            ON price_history (game, card_id, recorded_at DESC)
        """)


def track_card(user_id, game, card_name, card_id, alert_threshold=1.0, last_price=None):
    """Add a card to a user's watchlist. Returns False if they already track it."""
    with get_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO tracked_cards (user_id, game, card_name, card_id, alert_threshold, last_price)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, game, card_id) DO NOTHING
            RETURNING id
            """,
            (str(user_id), game, card_name, card_id, alert_threshold, last_price),
        ).fetchone()
        return row is not None


def untrack_card(user_id, game, card_id):
    """Remove a card from a user's watchlist. Returns True if something was removed."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM tracked_cards WHERE user_id = %s AND game = %s AND card_id = %s",
            (str(user_id), game, card_id),
        )
        return cur.rowcount > 0


def get_watchlist(user_id):
    """All cards one user is tracking, newest first."""
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM tracked_cards WHERE user_id = %s ORDER BY added_at DESC",
            (str(user_id),),
        ).fetchall()


def get_all_tracked_cards():
    """Every distinct card anyone is tracking (used by the price-check loop)."""
    with get_connection() as conn:
        return conn.execute("SELECT DISTINCT game, card_id FROM tracked_cards").fetchall()


def get_trackers_for_card(game, card_id):
    """Every watchlist row for one card (one row per user tracking it)."""
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM tracked_cards WHERE game = %s AND card_id = %s",
            (game, card_id),
        ).fetchall()


def update_last_price(tracker_id, new_price):
    """Store the latest price seen for one watchlist row."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE tracked_cards SET last_price = %s WHERE id = %s",
            (new_price, tracker_id),
        )


def record_price(card_id, game, price_usd):
    """Save a price snapshot for the history."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO price_history (card_id, game, price_usd) VALUES (%s, %s, %s)",
            (card_id, game, price_usd),
        )


def get_price_history(card_id, game, limit=10):
    """The most recent price snapshots for one card, newest first."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM price_history
            WHERE card_id = %s AND game = %s
            ORDER BY recorded_at DESC
            LIMIT %s
            """,
            (card_id, game, limit),
        ).fetchall()


if __name__ == "__main__":
    init_db()
    print("Database initialized.")