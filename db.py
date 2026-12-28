import atexit
import os
from datetime import datetime, timedelta, timezone

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")


pool = ConnectionPool(
    DATABASE_URL,
    min_size=1,
    max_size=5,
    kwargs={"row_factory": dict_row, "prepare_threshold": None},
    check=ConnectionPool.check_connection,
    open=True,
)
atexit.register(pool.close)


def get_connection():
    """Borrow a connection from the pool. Rows come back as dictionaries."""
    return pool.connection()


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
        conn.execute("""
            CREATE TABLE IF NOT EXISTS watchlist_shares (
                user_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_prices (
                game TEXT NOT NULL,
                card_id TEXT NOT NULL,
                price_date DATE NOT NULL,
                price_usd DOUBLE PRECISION NOT NULL,
                PRIMARY KEY (game, card_id, price_date)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS daily_prices_date_idx
            ON daily_prices (price_date)
        """)
        conn.execute("""
            ALTER TABLE daily_prices
            ADD COLUMN IF NOT EXISTS low_price DOUBLE PRECISION 
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS card_details (
                game TEXT NOT NULL,
                card_id TEXT NOT NULL,
                card_name TEXT NOT NULL,
                set_name TEXT,
                version TEXT,
                image_url TEXT,
                listing_url TEXT,
                PRIMARY KEY (game, card_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved_games (
                game TEXT PRIMARY KEY,
                updated TEXT NOT NULL,
                cards JSONB NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tcgcsv_cards (
                game TEXT NOT NULL,
                card_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                card JSONB NOT NULL,
                search_name TEXT GENERATED ALWAYS AS
                    (regexp_replace(lower(coalesce(card->>'name', '')), '[^a-z0-9]', '', 'g')) STORED,
                search_number TEXT GENERATED ALWAYS AS
                    (regexp_replace(lower(coalesce(card->>'number', '')), '[^a-z0-9]', '', 'g')) STORED,
                PRIMARY KEY (game, card_id)
            )
        """)
        conn.execute("""
            INSERT INTO tcgcsv_cards (game, card_id, position, card)
            SELECT s.game, c.card->>'card_id', c.position - 1, c.card
            FROM saved_games AS s,
                jsonb_array_elements(s.cards) WITH ORDINALITY AS c(card, position)
            WHERE NOT EXISTS (SELECT 1 FROM tcgcsv_cards AS t WHERE t.game = s.game)
            ON CONFLICT DO NOTHING
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS weekly_recaps (
                user_id TEXT PRIMARY KEY,
                last_sent DATE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS image_url TEXT")
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS set_name TEXT")
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS version TEXT")
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS listing_url TEXT")
        conn.execute("ALTER TABLE watchlist_shares ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ")
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS reference_price DOUBLE PRECISION")
        conn.execute("ALTER TABLE tracked_cards ADD COLUMN IF NOT EXISTS alert_on_rise BOOLEAN NOT NULL DEFAULT false")
        conn.execute("UPDATE tracked_cards SET reference_price = last_price WHERE reference_price IS NULL")


def track_card(user_id, game, card_name, card_id, alert_threshold=1.0, last_price=None,
               image_url=None, set_name=None, version=None, listing_url=None):
    """Add a card to a user's watchlist. Returns False if they already track it."""
    with get_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO tracked_cards
                (user_id, game, card_name, card_id, alert_threshold, last_price,
                 image_url, set_name, version, listing_url, reference_price)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, game, card_id) DO NOTHING
            RETURNING id
            """,
            (str(user_id), game, card_name, card_id, alert_threshold, last_price,
             image_url, set_name, version, listing_url, last_price),
        ).fetchone()
        return row is not None


def update_card_details(game, card_id, image_url, set_name, version=None, listing_url=None):
    """Refresh the image, set, version and listing link on every watchlist row for one card."""
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE tracked_cards
            SET image_url = %s,
                set_name = %s,
                version = COALESCE(%s, version),
                listing_url = COALESCE(%s, listing_url)
            WHERE game = %s AND card_id = %s
            """,
            (image_url, set_name, version, listing_url, game, card_id),
        )


def untrack_card(user_id, game, card_id):
    """Remove a card from a user's watchlist. Returns True if something was removed."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM tracked_cards WHERE user_id = %s AND game = %s AND card_id = %s",
            (str(user_id), game, card_id),
        )
        return cur.rowcount > 0


def update_threshold(user_id, game, card_id, alert_threshold):
    """Change the alert threshold on one card in one user's watchlist."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE tracked_cards
            SET alert_threshold = %s
            WHERE user_id = %s AND game = %s AND card_id = %s
            """,
            (alert_threshold, str(user_id), game, card_id),
        )
        return cur.rowcount > 0


def set_alert_on_rise(user_id, game, card_id, alert_on_rise):
    """Turn rise alerts on or off for one card in one user's watchlist."""
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE tracked_cards
            SET alert_on_rise = %s
            WHERE user_id = %s AND game = %s AND card_id = %s
            """,
            (alert_on_rise, str(user_id), game, card_id),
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


def update_reference_price(tracker_id, price):
    """Move the price that drops are measured from, for one watchlist row."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE tracked_cards SET reference_price = %s WHERE id = %s",
            (price, tracker_id),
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


def get_tracked_card(user_id, game, card_id):
    """One card from one user's watchlist, or None if they don't track it."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM tracked_cards
            WHERE user_id = %s AND game = %s AND card_id = %s
            """,
            (str(user_id), game, card_id),
        ).fetchone()


def get_public_card(game, card_id):
    """What anyone can see about one card, with its newest price. None if Foilbeat doesn't know it."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT d.*, newest.price_usd AS last_price
            FROM card_details AS d
            LEFT JOIN LATERAL (
                SELECT price_usd, recorded_at FROM price_history
                WHERE game = d.game AND card_id = d.card_id AND price_usd IS NOT NULL
                UNION ALL
                SELECT price_usd, price_date::timestamptz FROM daily_prices
                WHERE game = d.game AND card_id = d.card_id
                ORDER BY recorded_at DESC
                LIMIT 1
            ) AS newest ON true
            WHERE d.game = %s AND d.card_id = %s
            """,
            (game, card_id),
        ).fetchone()


def get_cards_with_history(min_days, days=90):
    """The cards with prices from at least min_days different days, for the sitemap."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT h.game, h.card_id, MAX(h.recorded_at) AS updated
            FROM price_history AS h
            JOIN card_details AS d ON d.game = h.game AND d.card_id = h.card_id
            WHERE h.price_usd IS NOT NULL
              AND h.recorded_at >= now() - make_interval(days => %s)
            GROUP BY h.game, h.card_id
            HAVING COUNT(DISTINCT (h.recorded_at AT TIME ZONE 'UTC')::date) >= %s
            ORDER BY h.game, h.card_id
            """,
            (days, min_days),
        ).fetchall()


def get_price_history_since(card_id, game, days=90):
    """Every price snapshot for one card from the last few days, oldest first."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT price_usd, recorded_at FROM price_history
            WHERE card_id = %s AND game = %s
              AND recorded_at >= now() - make_interval(days => %s)
            ORDER BY recorded_at ASC
            """,
            (card_id, game, days),
        ).fetchall()

def get_recent_daily_prices(card_id, game):
    """The last few days of market prices for one card, oldest first."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT price_usd, price_date::timestamptz AS recorded_at
            FROM daily_prices
            WHERE card_id = %s AND game = %s
            ORDER BY price_date ASC
            """,
            (card_id, game),
        ).fetchall()
    
def get_most_watched(per_game=3):
    """The cards tracked by the most people, top few per game."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM (
                SELECT
                    game,
                    card_id,
                    MAX(card_name) AS card_name,
                    MAX(set_name) AS set_name,
                    MAX(version) AS version,
                    MAX(image_url) AS image_url,
                    MAX(listing_url) AS listing_url,
                    MAX(last_price) AS last_price,
                    COUNT(*) AS watchers,
                    ROW_NUMBER() OVER (
                        PARTITION BY game
                        ORDER BY COUNT(*) DESC, MAX(last_price) DESC NULLS LAST
                    ) AS rank
                FROM tracked_cards
                GROUP BY game, card_id
            ) AS ranked
            WHERE rank <= %s
            ORDER BY game, rank
            """,
            (per_game,),
        ).fetchall()


def get_share(user_id):
    """A user's share link details, or None if they aren't sharing."""
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM watchlist_shares WHERE user_id = %s",
            (str(user_id),),
        ).fetchone()


def start_sharing(user_id, username, token, days=None):
    """Turn sharing on with a new link. Any old link stops working.
    days=None means the link lasts until the user stops sharing."""
    expires_at = datetime.now(timezone.utc) + timedelta(days=days) if days else None
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO watchlist_shares (user_id, username, token, expires_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE
            SET username = EXCLUDED.username,
                token = EXCLUDED.token,
                expires_at = EXCLUDED.expires_at,
                created_at = now()
            """,
            (str(user_id), username, token, expires_at),
        )


def stop_sharing(user_id):
    """Turn sharing off. The link stops working right away."""
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM watchlist_shares WHERE user_id = %s",
            (str(user_id),),
        )


def get_share_by_token(token):
    """Find who a share link belongs to, or None if the link isn't valid or has expired."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM watchlist_shares
            WHERE token = %s
            AND (expires_at IS NULL OR expires_at > now())
            """,
            (token,),
        ).fetchone()


def get_biggest_mover(user_id, hours=24):
    """The card on a user's watchlist whose price moved the most in the last few hours."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT
                t.card_name,
                t.version,
                t.game,
                t.card_id,
                t.last_price,
                t.last_price - earlier.price_usd AS change
            FROM tracked_cards AS t
            JOIN LATERAL (
                SELECT price_usd FROM price_history
                WHERE price_history.game = t.game
                AND price_history.card_id = t.card_id
                AND recorded_at <= now() - make_interval(hours => %s)
                ORDER BY recorded_at DESC
                LIMIT 1
            ) AS earlier ON true
            WHERE t.user_id = %s
            AND t.last_price IS NOT NULL
            AND earlier.price_usd IS NOT NULL
            ORDER BY abs(t.last_price - earlier.price_usd) DESC
            LIMIT 1
            """,
            (hours, str(user_id)),
        ).fetchone()


def get_price_drops(limit=20, days=2, min_price=3.0):
    """The cards whose prices dropped the most (by percent) over the last few days,
    across every game, biggest drop first."""
    with get_connection() as conn:
        return conn.execute(
            """
            WITH newest AS (
                SELECT game, MAX(price_date) AS newest_date
                FROM daily_prices
                GROUP BY game
            ),
            latest AS (
                SELECT p.game, p.card_id, p.price_usd AS now_price, p.low_price
                FROM daily_prices AS p
                JOIN newest AS n ON n.game = p.game AND n.newest_date = p.price_date
            ),
            earlier AS (
                SELECT DISTINCT ON (p.game, p.card_id)
                    p.game, p.card_id, p.price_usd AS old_price
                FROM daily_prices AS p
                JOIN newest AS n ON n.game = p.game
                WHERE p.price_date < n.newest_date
                AND p.price_date >= n.newest_date - %s
                AND (p.game = 'mtg' OR p.low_price IS NOT NULL)
                ORDER BY p.game, p.card_id, p.price_date
            )
            SELECT
                d.game, d.card_id, d.card_name, d.set_name, d.version,
                d.image_url, d.listing_url,
                e.old_price,
                l.now_price,
                l.low_price,
                l.now_price - e.old_price AS change,
                (l.now_price - e.old_price) / e.old_price * 100 AS change_pct,
                                ROW_NUMBER() OVER (
                    PARTITION BY d.game
                    ORDER BY (l.now_price - e.old_price) / e.old_price
                ) AS game_rank
            FROM latest AS l
            JOIN earlier AS e ON e.game = l.game AND e.card_id = l.card_id
            JOIN card_details AS d ON d.game = l.game AND d.card_id = l.card_id
            WHERE l.now_price < e.old_price
            AND e.old_price >= %s
            AND l.now_price >= e.old_price * 0.5
            AND (l.game = 'mtg' OR l.low_price <= l.now_price * 1.25)
            ORDER BY game_rank, change_pct
            LIMIT %s
            """,
            (days, min_price, limit),
        ).fetchall()


def save_daily_prices(game, cards, price_date, min_price=1.0):
    """Save one day's prices for many cards at once.
    Running it twice on the same day updates the prices instead of making duplicates."""
    rows = [
            (game, c["card_id"], price_date, c["price_usd"], c.get("low_price"))
        for c in cards
        if c["price_usd"] is not None and c["price_usd"] >= min_price
        ]

    details = [
        (game, c["card_id"], c["name"], c["set_name"], c["version"],
        c["image_url"], c["listing_url"])
        for c in cards
        if c["price_usd"] is not None and c["price_usd"] >= min_price
        ]    

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO daily_prices (game, card_id, price_date, price_usd, low_price)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (game, card_id, price_date) DO UPDATE
                SET price_usd = EXCLUDED.price_usd,
                    low_price = EXCLUDED.low_price
                """,
                rows,
            )
            cur.executemany(
                """
                INSERT INTO card_details
                    (game, card_id, card_name, set_name, version, image_url, listing_url)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (game, card_id) DO UPDATE
                SET card_name = EXCLUDED.card_name,
                    set_name = EXCLUDED.set_name,
                    version = EXCLUDED.version,
                    image_url = EXCLUDED.image_url,
                    listing_url = EXCLUDED.listing_url
                """,
                details,
            )
    return len(rows)


def delete_old_daily_prices(keep_days=3):
    """Remove daily prices older than keep_days, so the table stays small."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM daily_prices WHERE price_date <= CURRENT_DATE - %s",
            (keep_days,),
        )
        return cur.rowcount


def has_daily_prices(price_date):
    """True if any market prices are saved for that day."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM daily_prices WHERE price_date = %s) AS found",
            (price_date,),
        ).fetchone()
        return row["found"]

def get_listing_url(game, card_id):
    """The saved listing link for one card, or None if Foilbeat doesn't have one."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT listing_url FROM tracked_cards
            WHERE game = %s AND card_id = %s AND listing_url IS NOT NULL
            UNION ALL
            SELECT listing_url FROM card_details
            WHERE game = %s AND card_id = %s AND listing_url IS NOT NULL
            LIMIT 1
            """,
            (game, card_id, game, card_id),
        ).fetchone()
        return row["listing_url"] if row else None


def get_saved_game_updated(game):
    """When TCGCSV published the cards saved for one game, or None if nothing is saved yet."""
    with get_connection() as conn:
        row = conn.execute("SELECT updated FROM saved_games WHERE game = %s", (game,)).fetchone()
        return row["updated"] if row else None


def load_saved_game(game):
    """One game's saved cards, as (updated, cards), or None if nothing is saved yet."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT updated, cards FROM saved_games WHERE game = %s", (game,)
        ).fetchone()
        return (row["updated"], row["cards"]) if row else None


def save_game(game, updated, cards):
    """Save every card in one game, replacing what was saved before. Each card also
    gets its own row, so the website can look up just the cards it needs."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO saved_games (game, updated, cards)
            VALUES (%s, %s, %s)
            ON CONFLICT (game) DO UPDATE
            SET updated = EXCLUDED.updated,
                cards = EXCLUDED.cards
            """,
            (game, updated, Jsonb(cards)),
        )
        conn.execute("DELETE FROM tcgcsv_cards WHERE game = %s", (game,))
        with conn.cursor() as cur:
            with cur.copy("COPY tcgcsv_cards (game, card_id, position, card) FROM STDIN") as copy:
                for position, card in enumerate(cards):
                    copy.write_row((game, card["card_id"], position, Jsonb(card)))


def get_tcgcsv_card(game, card_id):
    """One card from a TCGCSV game, by its Foilbeat ID, or None if it isn't saved."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT card FROM tcgcsv_cards WHERE game = %s AND card_id = %s",
            (game, card_id),
        ).fetchone()
    return row["card"] if row else None


def search_tcgcsv_cards(game, key, limit=100):
    """Cards from a TCGCSV game whose squashed name or number contains key,
    exact name matches first, then in TCGplayer's order."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT card FROM tcgcsv_cards
            WHERE game = %s AND (search_name LIKE %s OR search_number LIKE %s)
            ORDER BY search_name <> %s, position
            LIMIT %s
            """,
            (game, f"%{key}%", f"%{key}%", key, limit),
        ).fetchall()
    return [row["card"] for row in rows]


def get_low_prices(game, card_ids):
    """The cheapest listing for many cards at once, as {card_id: price}.
    Cards that aren't saved, or have no price, are left out."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT card_id, (card->>'low_price')::float8 AS low_price
            FROM tcgcsv_cards
            WHERE game = %s AND card_id = ANY(%s) AND card->>'low_price' IS NOT NULL
            """,
            (game, list(card_ids)),
        ).fetchall()
    return {row["card_id"]: row["low_price"] for row in rows}


def start_recap(user_id):
    """Sign a person up for the weekly recap. Returns False if they already were."""
    with get_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO weekly_recaps (user_id)
            VALUES (%s)
            ON CONFLICT (user_id) DO NOTHING
            RETURNING user_id
            """,
            (str(user_id),),
        ).fetchone()
        return row is not None


def stop_recap(user_id):
    """Stop a person's weekly recap. Returns False if they weren't signed up."""
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM weekly_recaps WHERE user_id = %s", (str(user_id),))
        return cur.rowcount > 0


def get_recap_cards(user_id, days=7):
    """One person's watchlist, with each card's price now and its first price this week."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT
                t.card_name, t.version, t.last_price AS now_price,
                (
                    SELECT h.price_usd FROM price_history AS h
                    WHERE h.game = t.game
                    AND h.card_id = t.card_id
                    AND h.price_usd IS NOT NULL
                    AND h.recorded_at >= now() - make_interval(days => %s)
                    ORDER BY h.recorded_at
                    LIMIT 1
                ) AS old_price
            FROM tracked_cards AS t
            WHERE t.user_id = %s
            AND t.last_price IS NOT NULL
            """,
            (days, str(user_id)),
        ).fetchall()

def get_recap_users(today):
    """Everyone signed up for the weekly recap who hasn't been sent today's yet."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT user_id FROM weekly_recaps WHERE last_sent IS NULL OR last_sent < %s",
            (today,),
        ).fetchall()
        return [row["user_id"] for row in rows]


def mark_recap_sent(user_id, today):
    """Remember that a person got today's recap, so a restart can't send it twice."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE weekly_recaps SET last_sent = %s WHERE user_id = %s",
            (today, str(user_id)),
        )


def get_bot_setting(name):
    """One value the bot saved for itself, or None if it hasn't saved it yet."""
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM bot_settings WHERE name = %s", (name,)).fetchone()
        return row["value"] if row else None


def save_bot_setting(name, value):
    """Save one value for the bot, replacing the old one."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO bot_settings (name, value)
            VALUES (%s, %s)
            ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value
            """,
            (name, value),
        )


def delete_user_data(user_id):
    """Remove everything Foilbeat stores about one person: their watchlist and share link."""
    with get_connection() as conn:
        conn.execute("DELETE FROM tracked_cards WHERE user_id = %s", (str(user_id),))
        conn.execute("DELETE FROM watchlist_shares WHERE user_id = %s", (str(user_id),))
        conn.execute("DELETE FROM weekly_recaps WHERE user_id = %s", (str(user_id),))

if __name__ == "__main__":
    init_db()
    print("Database initialized.")