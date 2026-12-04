import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "cardwatch.sqlite"

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tracked_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            game TEXT NOT NULL,
            card_name TEXT NOT NULL,
            card_id TEXT NOT NULL,
            added_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(guild_id, user_id, game, card_id)
        );

        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id TEXT NOT NULL,
            game TEXT NOT NULL,
            price_usd REAL,
            recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
    """)
    conn.commit()

    try:
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN alert_threshold REAL DEFAULT 1.0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN last_price REAL")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()

    
def track_card(guild_id, user_id, game, card_name, card_id, alert_threshold=1.0, last_price=None):
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO tracked_cards (guild_id, user_id, game, card_name, card_id, alert_threshold, last_price) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(guild_id), str(user_id), game, card_name, card_id, alert_threshold, last_price),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()



def untrack_card(guild_id, user_id, game, card_id):
    conn = get_connection()
    cur = conn.execute(
        "DELETE FROM tracked_cards WHERE guild_id = ? AND user_id = ? AND game = ? AND card_id = ?",
        (str(guild_id), str(user_id), game, card_id),
    )
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted


def get_watchlist(guild_id, user_id):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM tracked_cards WHERE guild_id = ? AND user_id = ? ORDER BY added_at DESC",
        (str(guild_id), str(user_id)),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_all_tracked_cards():
    conn = get_connection()
    rows = conn.execute("SELECT DISTINCT game, card_id FROM tracked_cards").fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_trackers_for_card(game, card_id):
    """Return every tracked_cards row (every user/server tracking this card)."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM tracked_cards WHERE game = ? AND card_id = ?",
        (game, card_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_last_price(tracker_id, new_price):
    """Update the stored last_price for one specific tracked_cards row by its id."""
    conn = get_connection()
    conn.execute(
        "UPDATE tracked_cards SET last_price = ? WHERE id = ?",
        (new_price, tracker_id),
    )
    conn.commit()
    conn.close()


def record_price(card_id, game, price_usd):
    conn = get_connection()
    conn.execute(
        "INSERT INTO price_history (card_id, game, price_usd) VALUES (?, ?, ?)",
        (card_id, game, price_usd),
    )
    conn.commit()
    conn.close()


def get_price_history(card_id, game, limit=10):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM price_history WHERE card_id = ? AND game = ? ORDER BY recorded_at DESC LIMIT ?",
        (card_id, game, limit),
    ).fetchall()
    conn.close()

    return [dict(row) for row in rows]



if __name__ == "__main__":
    init_db()
    print("Database initialized at", DB_PATH)
