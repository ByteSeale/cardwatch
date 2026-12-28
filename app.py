from datetime import datetime, timedelta, timezone
from functools import wraps
import math
import os
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from dotenv import load_dotenv
from flask import (
    Flask, Response, abort, flash, make_response, redirect, render_template, request, session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

import db
from cards import (
    cheapest_listing, get_cached_card, get_card_by_id, price_note, search_printings,
)
from discord_commands import COMMANDS

load_dotenv()

DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET")
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI")
DISCORD_API = "https://discord.com/api"
SECURE_COOKIES = os.getenv("SECURE_COOKIES", "false").lower() == "true"

BOT_INVITE_URL = "https://discord.com/oauth2/authorize?" + urlencode({
    "client_id": DISCORD_CLIENT_ID,
    "scope": "bot applications.commands",
    "permissions": "0",
})
SOCIAL_LINKS = [
    ("Ko-fi", "https://ko-fi.com/xxnerfy"),
    ("X", "https://x.com/xxnerfy_twitch"),
    ("Twitch", "https://www.twitch.tv/xxnerfy"),
]
GAME_NAMES = {
    "mtg": "Magic: The Gathering",
    "pokemon": "Pokémon TCG",
    "yugioh": "Yu-Gi-Oh!",
    "onepiece": "One Piece TCG",
    "riftbound": "Riftbound",
    "lorcana": "Disney Lorcana",
    "gundam": "Gundam Card Game",
}
SHARE_LENGTHS = {"1": 1, "7": 7, "30": 30, "never": None}
PRICE_SORTS = {
    "name": "Name A–Z",
    "price_low": "Price: low to high",
    "price_high": "Price: high to low",
}
SEARCH_SORTS = {"best": "Best match", **PRICE_SORTS}
WATCHLIST_SORTS = {"added": "Recently added", **PRICE_SORTS}
MAX_CARD_ID_LENGTH = 200
MIN_HISTORY_DAYS = 3  # days of prices a card page needs before Google can list it
ALLOWED_LISTING_HOSTS = {
    "www.tcgplayer.com",
    "tcgplayer.com",
    "partner.tcgplayer.com",
    "ygoprodeck.com",
    "www.ygoprodeck.com",
} 

AFFILIATE_LINK = "https://partner.tcgplayer.com/c/8473188/1780961/21018"

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com",
    "img-src 'self' https: data:",
    "connect-src 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "object-src 'none'",
])

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is not set. Add it to .env (or Railway's variables).")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=SECURE_COOKIES,
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
csrf = CSRFProtect(app)


@app.after_request
def add_security_headers(response):
    """Tell browsers how to protect visitors on every page."""
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if SECURE_COOKIES:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


def login_required(view):
    """Send visitors to the login page if they aren't logged in."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

SEARCH_LIMIT = 30
SEARCH_WINDOW = 60
_recent_searches = {}


def too_many_searches(user_id):
    """True if someone already searched 30 times in the last minute. Counts this search if not."""
    now = time.time()
    recent = [when for when in _recent_searches.get(user_id, []) if now - when < SEARCH_WINDOW]
    if len(recent) >= SEARCH_LIMIT:
        return True

    if len(_recent_searches) > 1000:
        _recent_searches.clear()
    _recent_searches[user_id] = recent + [now]
    return False

def current_theme():
    """The visitor's chosen color theme. Foilbeat starts in dark mode."""
    theme = request.cookies.get("theme")
    return theme if theme in ("dark", "light") else "dark"


@app.context_processor
def inject_globals():
    """Values every template can use."""
    return {
        "user": session.get("user"),
        "bot_invite_url": BOT_INVITE_URL,
        "social_links": SOCIAL_LINKS,
        "current_year": datetime.now(timezone.utc).year,
        "asset_version": os.getenv("RAILWAY_GIT_COMMIT_SHA", "dev")[:8],
        "theme": current_theme(),
        "price_note": price_note,
        "cheapest_listing": cheapest_listing,
    }

@app.template_filter("tcg_size")
def tcg_size(url, size):
    """Ask TCGplayer for a different size of a card picture, like "400w" or "in_1000x1000".
    TCGCSV gives the small "200w" picture. Links from other sites are left alone."""
    if url and "tcgplayer-cdn.tcgplayer.com" in url:
        return url.replace("_200w.", f"_{size}.")
    return url


def safe_listing_url(url):
    """The link if it's https and on an approved site, otherwise None."""
    if not url:
        return None
    parts = urlparse(url)
    if parts.scheme == "https" and parts.hostname in ALLOWED_LISTING_HOSTS:
        return url
    return None

def printing_name(game, card_id):
    """What TCGplayer calls this version, like "Reverse Holofoil"."""
    version = card_id.partition("|")[2]
    if game == "mtg":
        return {"nonfoil": "Normal", "foil": "Foil"}.get(version)
    return version or None

def affiliate_url(url, source="website", printing=None):
    """A TCGplayer link with Foilbeat's affiliate code. Links to other sites don't change."""
    parts = urlparse(url)

    # Scryfall's links carry its own code, so take out the card's real page first.
    if parts.hostname == "partner.tcgplayer.com":
        url = safe_listing_url(parse_qs(parts.query).get("u", [""])[0])
        if not url:
            return None
        parts = urlparse(url)

    if parts.hostname not in ("www.tcgplayer.com", "tcgplayer.com"):
        return url
    if printing and parts.path.startswith("/product/"):
        url += ("&" if parts.query else "?") + urlencode({"Printing": printing})
    return f"{AFFILIATE_LINK}?{urlencode({'subId1': source, 'u': url})}"

@app.template_filter("anchor")
def anchor_id(card_id):
    """Turn a card ID into something safe to use as an HTML id, like result-46986414-LOB-001."""
    return re.sub(r"[^A-Za-z0-9_-]", "-", card_id)


def parse_threshold(value):
    """A dollar amount from $0.01 to $100,000, rounded to cents, or None if it isn't one."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount) or not 0.01 <= amount <= 100_000:
        return None
    return round(amount, 2)


def read_card_form():
    """The game and card ID sent by a form. Stops the request if either is missing or invalid."""
    game = request.form.get("game", "")
    card_id = request.form.get("card_id", "")
    if game not in GAME_NAMES or not card_id or len(card_id) > MAX_CARD_ID_LENGTH:
        abort(400)
    return game, card_id


def shown_price(low, market):
    """The price a card shows: its cheapest listing if we know it, otherwise its market price."""
    return low if low is not None else market


def sort_cards(cards, sort, name_key, price_of):
    """A sorted copy of cards. "name" sorts A to Z, "price_low" and "price_high" sort by
    price_of(card) with unpriced cards last, and anything else keeps the original order."""
    if sort == "name":
        return sorted(cards, key=lambda card: (card.get(name_key) or "").lower())
    if sort in ("price_low", "price_high"):
        priced = [card for card in cards if price_of(card) is not None]
        unpriced = [card for card in cards if price_of(card) is None]
        priced.sort(key=price_of, reverse=(sort == "price_high"))
        return priced + unpriced
    return list(cards)


def group_by_game(cards):
    """Split cards into (game, cards) groups, in a fixed game order, skipping empty games."""
    groups = []
    for game in GAME_NAMES:
        game_cards = [c for c in cards if c["game"] == game]
        if game_cards:
            groups.append((game, game_cards))
    return groups


def price_changes(rows):
    """Keep only the snapshots where the price changed, newest first."""
    changes = []
    previous = None

    for row in rows:
        if row["price_usd"] is None:
            continue
        price = round(row["price_usd"], 2)
        if price == previous:
            continue

        if previous is None:
            direction = "start"
        elif price > previous:
            direction = "up"
        else:
            direction = "down"

        changes.append({
            "price": price,
            "recorded_at": row["recorded_at"],
            "direction": direction,
            "difference": None if previous is None else price - previous,
        })
        previous = price

    changes.reverse()
    return changes

def price_chart(rows, width=600, height=200, pad=10):
    """Turn price snapshots into points for the card page graph. None if there's too little to draw."""
    prices = [(row["recorded_at"], row["price_usd"]) for row in rows if row["price_usd"] is not None]
    if len(prices) < 2:
        return None

    start, end = prices[0][0], prices[-1][0]
    low = min(price for _, price in prices)
    high = max(price for _, price in prices)

    bottom, top = low, high
    if low == high:
        bottom, top = low - 1, high + 1

    seconds = (end - start).total_seconds() or 1
    points = []
    for when, price in prices:
        x = pad + (when - start).total_seconds() / seconds * (width - 2 * pad)
        y = height - pad - (price - bottom) / (top - bottom) * (height - 2 * pad)
        points.append(f"{x:.1f},{y:.1f}")

    return {
        "points": " ".join(points),
        "low": low, "high": high,
        "start": start, "end": end,
        "width": width, "height": height,
    }

# ----- Pages -----

@app.route("/")
def home():
    popular = db.get_most_watched()
    drops = db.get_price_drops()# NEW
    hero_cards = sorted(
        (c for c in popular if c["image_url"]),
        key=lambda c: (c["watchers"], c["last_price"] or 0),
        reverse=True,
    )[:3]

    stats = None
    if "user" in session:
        user_id = session["user"]["id"]
        cards = db.get_watchlist(user_id)
        stats = {
            "count": len(cards),
            "value": sum(c["last_price"] for c in cards if c["last_price"] is not None),
            "mover": db.get_biggest_mover(user_id),
        }

    return render_template(
        "home.html",
        popular_groups=group_by_game(popular),
        drops=drops,
        commands=COMMANDS,
        hero_cards=hero_cards,
        game_names=GAME_NAMES,
        stats=stats,
    )


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/watchlist")
@login_required
def watchlist():
    user_id = session["user"]["id"]
    sort = request.args.get("sort", "added")
    if sort not in WATCHLIST_SORTS:
        sort = "added"
    cards = db.get_watchlist(user_id)
    for card in cards:
        card["cheapest"] = cheapest_listing(card["game"], card["card_id"], card["listing_url"])
    cards = sort_cards(cards, sort, "card_name",
                       lambda card: shown_price(card["cheapest"], card["last_price"]))
    share = db.get_share(user_id)

    share_url = None
    share_expires = None
    share_expired = False
    share_days = "7"
    if share:
        share_expires = share["expires_at"]
        if share_expires and share_expires <= datetime.now(timezone.utc):
            share_expired = True
        else:
            share_url = url_for("shared_watchlist", token=share["token"], _external=True)

        if share_expires:
            seconds = (share_expires - share["created_at"]).total_seconds()
            share_days = str(round(seconds / 86400))
        else:
            share_days = "never"

    return render_template(
        "watchlist.html",
        groups=group_by_game(cards),
        total=len(cards),
        game_names=GAME_NAMES,
        share_url=share_url,
        share_expires=share_expires,
        share_expired=share_expired,
        share_days=share_days,
        sort=sort,
        sorts=WATCHLIST_SORTS,
    )


@app.route("/go/<game>/<path:card_id>")
def go_to_listing(game, card_id):
    if game not in GAME_NAMES or len(card_id) > MAX_CARD_ID_LENGTH:
        abort(404)

    url = db.get_listing_url(game, card_id)
    if not url:
        card = get_cached_card(game, card_id)
        url = card["listing_url"] if card else None

    url = safe_listing_url(url)
    source = "discord" if request.args.get("from") == "discord" else "website"
    url = affiliate_url(url, source, printing_name(game, card_id)) if url else None
    if not url:
        abort(404)
    return redirect(url, code=302)


def history_days(rows):
    """How many different days (in UTC) we have a price for."""
    return len({
        row["recorded_at"].astimezone(timezone.utc).date()
        for row in rows if row["price_usd"] is not None
    })


@app.route("/card/<game>/<path:card_id>")
def card_detail(game, card_id):
    """Anyone can see a card's prices. Alert settings only show to people tracking it."""
    if game not in GAME_NAMES or len(card_id) > MAX_CARD_ID_LENGTH:
        abort(404)

    tracked = None
    if "user" in session:
        tracked = db.get_tracked_card(session["user"]["id"], game, card_id)
    card = tracked or db.get_public_card(game, card_id)
    if not card:
        abort(404)

    rows = db.get_price_history_since(card_id, game)
    can_index = history_days(rows) >= MIN_HISTORY_DAYS     
    if not rows:                                           
        rows = db.get_recent_daily_prices(card_id, game)  
    return render_template(
        "card.html",
        card=card,
        tracking=tracked is not None,
        can_index=can_index,
        changes=price_changes(rows),
        chart=price_chart(rows),
        game_names=GAME_NAMES,
    )


@app.route("/robots.txt")
def robots():
    """Tells search engines what to skip, and where the list of card pages is."""
    lines = [
        "User-agent: *",
        "Disallow: /go/",
        "Disallow: /login",
        f"Sitemap: {url_for('sitemap', _external=True)}",
    ]
    return Response("\n".join(lines) + "\n", mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    """The pages we'd like Google to list."""
    cards = db.get_cards_with_history(MIN_HISTORY_DAYS)
    return Response(render_template("sitemap.xml", cards=cards), mimetype="application/xml")


@app.route("/search")
@login_required
def search():
    game = request.args.get("game", "mtg")
    if game not in GAME_NAMES:
        game = "mtg"
    query = request.args.get("q", "").strip()[:100]
    sort = request.args.get("sort", "best")
    if sort not in SEARCH_SORTS:
        sort = "best"

    results = []
    error = None
    status = 200
    if len(query) >= 2 and too_many_searches(session["user"]["id"]):
        error = "That's a lot of searches! Please wait a minute and try again."
        status = 429
    elif len(query) >= 2:
        try:
            results = search_printings(game, query)
            results = sort_cards(results, sort, "name",
                                 lambda card: shown_price(card.get("low_price"), card.get("price_usd")))
        except Exception:
            error = "Card search isn't available right now. Please try again in a moment."

    tracked_ids = {
        c["card_id"] for c in db.get_watchlist(session["user"]["id"]) if c["game"] == game
    }

    return render_template(
        "search.html",
        game=game,
        query=query,
        results=results,
        error=error,
        tracked_ids=tracked_ids,
        game_names=GAME_NAMES,
        sort=sort,
        sorts=SEARCH_SORTS,
    ), status


# ----- Changing your watchlist -----

@app.route("/track", methods=["POST"])
@login_required
def track():
    game, card_id = read_card_form()
    query = request.form.get("q", "")[:100]
    sort = request.form.get("sort", "best")
    if sort not in SEARCH_SORTS:
        sort = "best"
    threshold = parse_threshold(request.form.get("threshold")) or 1.0
    alert_on_rise = request.form.get("alert_on_rise") == "on"

    from_card_page = request.form.get("from") == "card"
    card = get_cached_card(game, card_id)
    if not card:
        try:
            card = get_card_by_id(game, card_id)
        except Exception:
            card = None
    if not card:
        flash("Sorry, we couldn't load that card. Please try again.", "error")
        if from_card_page:
            return redirect(url_for("card_detail", game=game, card_id=card_id))
        return redirect(url_for("search", game=game, q=query, sort=sort))

    added = db.track_card(
        session["user"]["id"],
        card["game"],
        card["name"],
        card["card_id"],
        threshold,
        card["price_usd"],
        image_url=card["image_url"],
        set_name=card["set_name"],
        version=card["version"],
        listing_url=card["listing_url"],
    )
    if added and card["price_usd"] is not None:
        db.record_price(card["card_id"], card["game"], card["price_usd"])
    if added and alert_on_rise:
        db.set_alert_on_rise(session["user"]["id"], card["game"], card["card_id"], True)

    label = f"{card['name']} ({card['version']})" if card["version"] else card["name"]
    if added:
        flash(f"✓ Now tracking {label}", "success")
    else:
        flash(f"You're already tracking {label}", "info")
    if from_card_page:
        return redirect(url_for("card_detail", game=game, card_id=card_id))
    return redirect(url_for("search", game=game, q=query, sort=sort, _anchor=f"result-{anchor_id(card_id)}"))


@app.route("/threshold", methods=["POST"])
@login_required
def change_threshold():
    game, card_id = read_card_form()
    threshold = parse_threshold(request.form.get("threshold"))
    if threshold is None:
        flash("Please enter a dollar amount from 0.01 to 100,000, like 1.50", "error")
        return redirect(url_for("card_detail", game=game, card_id=card_id))
        
    alert_on_rise = request.form.get("alert_on_rise") == "on"
    
    if db.update_threshold(session["user"]["id"], game, card_id, threshold):
        db.set_alert_on_rise(session["user"]["id"], game, card_id, alert_on_rise)
        flash(f"✓ Alert updated to ${threshold:.2f}", "success")
    else:
        flash("That card isn't on your watchlist.", "error")
    return redirect(url_for("card_detail", game=game, card_id=card_id))


@app.route("/untrack", methods=["POST"])
@login_required
def untrack():
    game, card_id = read_card_form()
    card = db.get_tracked_card(session["user"]["id"], game, card_id)
    if card and db.untrack_card(session["user"]["id"], game, card_id):
        flash(f"Stopped tracking {card['card_name']}", "info")
    else:
        flash("That card isn't on your watchlist.", "error")
    return redirect(url_for("watchlist"))


@app.route("/untrack-bulk", methods=["POST"])
@login_required
def untrack_bulk():
    selected = request.form.getlist("cards")
    removed = 0
    for value in selected[:500]:
        game, _, card_id = value.partition("|")
        if game in GAME_NAMES and card_id and len(card_id) <= MAX_CARD_ID_LENGTH:
            if db.untrack_card(session["user"]["id"], game, card_id):
                removed += 1

    if removed:
        flash(f"Stopped tracking {removed} {'card' if removed == 1 else 'cards'}", "info")
    else:
        flash("No cards were selected.", "error")
    return redirect(url_for("watchlist"))


# ----- Sharing -----

@app.route("/share", methods=["POST"])
@login_required
def share_watchlist():
    user = session["user"]
    choice = request.form.get("days", "7")
    if choice not in SHARE_LENGTHS:
        abort(400)

    db.start_sharing(user["id"], user["username"], secrets.token_urlsafe(16), SHARE_LENGTHS[choice])
    flash("✓ Your share link is ready. Anyone with it can see your watchlist.", "success")
    return redirect(url_for("watchlist"))


@app.route("/share/stop", methods=["POST"])
@login_required
def stop_sharing():
    db.stop_sharing(session["user"]["id"])
    flash("Sharing is off. Your old link no longer works.", "info")
    return redirect(url_for("watchlist"))


@app.route("/share/<token>")
def shared_watchlist(token):
    share = db.get_share_by_token(token)
    if not share:
        abort(404)

    cards = db.get_watchlist(share["user_id"])
    response = make_response(render_template(
        "shared.html",
        owner=share["username"],
        groups=group_by_game(cards),
        total=len(cards),
        game_names=GAME_NAMES,
    ))
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


# ----- Logging in with Discord -----

@app.route("/login")
def login():
    state = secrets.token_urlsafe(16)
    session["oauth_state"] = state

    # Remember which card page someone came from. Only our own card pages are allowed,
    # so nobody can use our login link to send people to another site.
    next_page = request.args.get("next", "")
    session["after_login"] = next_page if next_page.startswith("/card/") else None

    params = {
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": DISCORD_REDIRECT_URI,
        "response_type": "code",
        "scope": "identify",
        "state": state,
    }
    return redirect(f"https://discord.com/oauth2/authorize?{urlencode(params)}")


@app.route("/callback")
def callback():
    if request.args.get("state") != session.pop("oauth_state", None):
        abort(400)

    code = request.args.get("code")
    if not code:
        return redirect(url_for("home"))

    token_response = requests.post(
        f"{DISCORD_API}/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": DISCORD_REDIRECT_URI,
        },
        auth=(DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET),
        timeout=10,
    )
    if token_response.status_code != 200:
        abort(400)
    access_token = token_response.json()["access_token"]

    user_response = requests.get(
        f"{DISCORD_API}/users/@me",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    if user_response.status_code != 200:
        abort(400)
    discord_user = user_response.json()

    next_page = session.get("after_login")
    session.clear()
    session.permanent = True
    session["user"] = {
        "id": discord_user["id"],
        "username": discord_user.get("global_name") or discord_user["username"],
        "avatar": discord_user.get("avatar"),
    }
    return redirect(next_page or url_for("home"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    db.delete_user_data(session["user"]["id"])
    session.clear()
    flash("Your Foilbeat data has been deleted, and you've been logged out.", "info")
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=True, port=8000)