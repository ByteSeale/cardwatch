# CardWatch

A Discord bot that tracks trading card prices across four games - Magic: The Gathering, Pokemon, Yu-Gi-Oh!, and One Piece - with live autocomplete, a personal watchlist, price history, and automatic DM alerts when a tracked card's price moves.

## Features

- `/price` - look up a card's current price with live autocomplete showing every real printing/edition as you type
- `/track` - add a card to your watchlist with a custom alert threshold (defaults to $1.00)
- `/untrack` - remove a card, with autocomplete scoped to only your own tracked cards
- `/watchlist` - view everything you're currently tracking
- `/history` - see recorded price snapshots over time for a tracked card
- Background price-check loop (every 30 minutes) that DMs you when a tracked card's price moves past your threshold
- Rich Discord embeds with card thumbnails, set names, and colored sidebars instead of plain text

## Supported Games

- Magic: The Gathering (via Scryfall API)
- Pokemon (via Pokemon TCG API)
- Yu-Gi-Oh! (via YGOPRODeck API)
- One Piece (via OPTCG API)

## Tech Stack

- Python 3
- discord.py (slash commands, autocomplete, background tasks)
- SQLite for watchlist and price history storage
- python-dotenv for secrets
- requests for API calls

## Setup

1. Clone the repo
2. Create a virtual environment and activate it
3. Run `pip install -r requirements.txt`
4. Create a `.env` file with your bot token: `DISCORD_TOKEN=***
5. Run `python bot.py`

## Project Structure

- `bot.py` - Discord bot entry point, slash commands, autocomplete, background price-check loop
- `cards.py` - API clients for Scryfall, Pokemon TCG, YGOPRODeck, and OPTCG
- `db.py` - SQLite schema and queries for watchlist and price history
- `requirements.txt` - Python dependencies
- `.gitignore` - excludes venv, .env, __pycache__, and the SQLite database

## Future Improvements

- Support for additional trading card games
- Server-wide watchlist alerts in a designated channel instead of DMs only
- Price trend charts/graphs for /history
- Website to Track, untrack, and Show history with Discord log in.
- Better Embeds
- Buttons ont he /watchlist to untrack easily within discord.
- Pragination Buttons
- Select menu for untrack.