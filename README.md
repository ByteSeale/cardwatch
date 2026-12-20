# Foilbeat

**Know when your cards move.** Foilbeat tracks trading card prices for Magic: The Gathering, Pokémon, Yu-Gi-Oh!, One Piece, Riftbound, Lorcana and Gundam, and alerts you on Discord when a price drops.

**Live site:** [foilbeat.com](https://foilbeat.com)

![Foilbeat home page](docs/screenshots/home.png)

## Features

### Website
- **Log in with Discord.** No new account or password needed.
- **Search all seven games** and track the exact version of a card: foil or non-foil for Magic, holo or reverse holo for Pokémon, rarity for Yu-Gi-Oh!, and alternate arts for One Piece.
- **Personal watchlist** with card images, current prices, links to each card's listing, and the watchlist grouped by game.
- **Card pages** with a price graph and price history in your own time zone. Price increases are shown in red and drops in green.
- **Custom price alerts.** Choose how big a move matters to you for each card.
- **Share your watchlist** with a private link that can expire after 1, 7 or 30 days. Alert amounts stay private.
- **Bulk remove** and a custom confirmation dialog.
- **Price drops carousel** with the biggest drops over the last 3 days, across all seven games.
- **Home page dashboard** showing your watchlist value and your biggest mover of the day.
- **Delete my data** removes everything Foilbeat stores about you in one click.
- **Dark and light mode** with a toggle. The site starts in dark mode.

### Discord bot
- `/search` shows every match in pages, with prices and collector numbers, and lets you track a card right from the results.
- `/price` looks up a card's current price, with autocomplete for every printing and version.
- `/track` and `/untrack` manage the same watchlist as the website.
- `/watchlist` and `/history` show your cards and their recent prices.
- A background price check sends you a DM when a tracked card drops past your alert amount.
- `/recap` turns on a weekly DM with your watchlist's value and its biggest drops and rises.

## Screenshots

| Watchlist | Card page |
|---|---|
| ![Watchlist](docs/screenshots/watchlist.png) | ![Card page](docs/screenshots/card.png) |

## Tech stack

- **Python 3**, **Flask** and **Jinja2** for the website, served by **gunicorn**
- **discord.py** for the bot (slash commands, autocomplete, background tasks)
- **PostgreSQL** on **Neon**, accessed with **psycopg 3** and a connection pool
- **HTML, CSS and vanilla JavaScript**, with no front-end framework
- **Railway** for hosting (separate services for the website and the bot)
- **Cloudflare** for the domain, DNS and email forwarding

### Card data
- Magic: The Gathering: [Scryfall](https://scryfall.com/docs/api)
- Pokémon, Yu-Gi-Oh!, One Piece, Riftbound, Lorcana and Gundam: TCGplayer data through [TCGCSV](https://tcgcsv.com)

## How it works

The website and the bot are two services that share one PostgreSQL database. Every card from every game is converted into the same standard format (name, set, version, price, image and listing link), so the rest of the app doesn't need to know which service a card came from. The bot checks prices for every tracked card every 30 minutes, records the price history, and sends alerts.

TCGCSV publishes new prices once a day. The bot checks for a new release every 30 minutes, downloads it only when there is one, and saves the cards in PostgreSQL. The website reads that saved copy, so restarts and searches never send extra requests to TCGCSV.

## Security

- Discord OAuth2 login with a `state` check, and the session cleared at login
- Session cookies that are HTTP-only, SameSite=Lax, HTTPS-only in production, and expire after 30 days
- CSRF protection on every form that changes data, including log out
- A strict Content Security Policy with no inline JavaScript, plus `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy` and HSTS headers
- Every database query uses parameters, and every route checks that the data belongs to the logged-in user
- Input checks on alert amounts, card IDs, search text and share link lengths
- Shared watchlist pages are hidden from search engines and use random, expiring links
- The bot requests no server permissions

## Performance and testing

- Recent search results are cached, so tracking cards from a search is instant
- Database connections are pooled instead of opened for every query
- Card data is cached in the database, which cut each restart from thousands of requests to a handful
- Load-tested with [Locust](https://locust.io): 100 concurrent users browsing the public pages (home, shared watchlists, Privacy, Terms and static files) with zero failures

## Project structure

- `app.py`: the Flask website (pages, login, watchlist actions, sharing, security headers)
- `bot.py`: the Discord bot (slash commands, autocomplete, background price checks)
- `cards.py`: card search and lookup for all seven games, in one standard format
- `tcgcsv.py`: downloads and saves TCGplayer card data from TCGCSV
- `db.py`: the database tables and queries
- `templates/`: the website's HTML pages
- `static/`: CSS, JavaScript and the logo
- `loadtest/`: the Locust load test

## Roadmap
- VTuber trading cards, with prices from eBay
- Drops: opt-in alerts for new set releases and special products
- A browser extension for price lookups and alerts
- Rate limiting and automated tests

## About this repository

This code is shared for viewing as part of my portfolio. It is not open source: please don't copy, modify or reuse it. To try Foilbeat, visit [foilbeat.com](https://foilbeat.com) or add the bot from the site.

## License

Copyright © 2026 ByteSeale. All rights reserved. This repository is for viewing only. See [LICENSE](LICENSE).

Foilbeat is not affiliated with or endorsed by Wizards of the Coast, The Pokémon Company, Konami, Bandai, TCGplayer or Discord.