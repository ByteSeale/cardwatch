import os
import asyncio
import datetime
import hashlib
import json
import sys
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

import db
from cards import (
    fetch_all_gundam_prices, fetch_all_lorcana_prices, fetch_all_mtg_prices,
    fetch_all_onepiece_prices, fetch_all_pokemon_prices, fetch_all_riftbound_prices,
    fetch_all_yugioh_prices, get_card_by_id, search_card,
    search_printings, price_note, start_background_loading,
)

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)
# The daily market price job runs at 11:00 UTC, which is 6 a.m. Eastern (7 a.m. in summer).
DAILY_RUN_TIME = datetime.time(hour=11, minute=0, tzinfo=datetime.timezone.utc)
LOGIN_RETRY_SECONDS = 30 * 60
RECAP_TIME = datetime.time(hour=18, tzinfo=ZoneInfo("America/New_York"))

GAME_CHOICES = [
    app_commands.Choice(name="Magic: The Gathering", value="mtg"),
    app_commands.Choice(name="Pokémon", value="pokemon"),
    app_commands.Choice(name="Yu-Gi-Oh!", value="yugioh"),
    app_commands.Choice(name="One Piece", value="onepiece"),
    app_commands.Choice(name="Riftbound", value="riftbound"),
    app_commands.Choice(name="Lorcana", value="lorcana"),
    app_commands.Choice(name="Gundam", value="gundam"),
]


def card_label(name, version):
    """A card's name with its version, like "Liliana the Faultless (Foil)"."""
    return f"{name} ({version})" if version else name

def set_label(card):
    """A card's set with its number, like "Reality Fracture #97"."""
    set_name = card["set_name"] or "Unknown set"
    number = card.get("number")
    return f"{set_name} #{number}" if number else set_name


def buy_link(game, card_id):
    """A link to a card on TCGplayer, with the affiliate note, for Discord messages."""
    url = f"https://foilbeat.com/go/{game}/{quote(card_id)}?from=discord"
    return f"[Buy on TCGplayer](<{url}>)\n-# We earn a commission if you buy through this link."


async def run_blocking(func, *args, **kwargs):
    """Run a slow, blocking function in a background thread so the bot stays responsive."""
    return await asyncio.to_thread(func, *args, **kwargs)


async def sync_commands():
    """Send Discord the command list, but only if a command changed since last time.
    Sending it on every restart uses up Discord's request limit for nothing."""
    commands_now = [command.to_dict(bot.tree) for command in bot.tree.get_commands()]
    text = json.dumps(commands_now, sort_keys=True, default=str)
    fingerprint = hashlib.sha256(text.encode()).hexdigest()

    if await run_blocking(db.get_bot_setting, "commands") == fingerprint:
        return
    await bot.tree.sync()
    await run_blocking(db.save_bot_setting, "commands", fingerprint)
    print("Commands changed, so the new list was sent to Discord")


@bot.event
async def on_ready():
    await run_blocking(db.init_db)
    try:
        await sync_commands()
    except discord.HTTPException as err:
        print(f"Couldn't send the command list to Discord (status {err.status})")
    if not check_prices.is_running():
        check_prices.start()
    if not save_daily_market_prices.is_running():
        save_daily_market_prices.start()
    if not send_weekly_recaps.is_running():
        send_weekly_recaps.start()    
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if not await run_blocking(db.has_daily_prices, today):
        print("Daily prices: nothing saved for today yet, running the job now")
        asyncio.create_task(save_daily_market_prices())    
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")



@tasks.loop(minutes=30)
async def check_prices():
    tracked = await run_blocking(db.get_all_tracked_cards)

    for item in tracked:
        game = item["game"]
        card_id = item["card_id"]

        try:
            card = await run_blocking(get_card_by_id, game, card_id)
            if not card or card["price_usd"] is None:
                continue

            new_price = card["price_usd"]
            await run_blocking(db.record_price, card_id, game, new_price)
            await run_blocking(
                db.update_card_details,
                game,
                card_id,
                card["image_url"],
                card["set_name"],
                card["version"],
                card["listing_url"],
            )

            trackers = await run_blocking(db.get_trackers_for_card, game, card_id)
            for tracker in trackers:
                reference = tracker["reference_price"]
                if reference is None:
                    reference = tracker["last_price"]
                threshold = tracker["alert_threshold"]

                direction = None
                if reference is not None:
                    if reference - new_price >= threshold:
                        direction = "down"
                    elif tracker["alert_on_rise"] and new_price - reference >= threshold:
                        direction = "up"

                if direction:
                    try:
                        user = await bot.fetch_user(int(tracker["user_id"]))
                        message = (
                            f"**{tracker['card_name']}** moved {direction}: "
                            f"${reference:.2f} -> ${new_price:.2f} "
                            f"(threshold: ${threshold:.2f})"
                        )
                        if card["listing_url"]:
                            message += f"\n{buy_link(game, card_id)}"
                        await user.send(message)
                    except discord.Forbidden:
                        pass
                    await run_blocking(db.update_reference_price, tracker["id"], new_price)
                elif reference is None or (new_price > reference and not tracker["alert_on_rise"]):
                    await run_blocking(db.update_reference_price, tracker["id"], new_price)

                await run_blocking(db.update_last_price, tracker["id"], new_price)
        except Exception as err:
            print(f"Price check failed for {game} {card_id}: {err}")

        await asyncio.sleep(1)

DAILY_FETCHERS = {
    "mtg": fetch_all_mtg_prices,
    "pokemon": fetch_all_pokemon_prices,
    "yugioh": fetch_all_yugioh_prices,
    "onepiece": fetch_all_onepiece_prices,
    "riftbound": fetch_all_riftbound_prices,
    "lorcana": fetch_all_lorcana_prices,
    "gundam": fetch_all_gundam_prices,
}


@tasks.loop(time=DAILY_RUN_TIME)
async def save_daily_market_prices():
    today = datetime.datetime.now(datetime.timezone.utc).date()

    for game, fetch in DAILY_FETCHERS.items():
        try:
            game_cards = await run_blocking(fetch)
            saved = await run_blocking(db.save_daily_prices, game, game_cards, today)
            print(f"Daily prices: saved {saved} {game} cards for {today}")
        except Exception as err:
            print(f"Daily prices failed for {game}: {err}")
            
    try:
        removed = await run_blocking(db.delete_old_daily_prices)
        print(f"Daily prices: removed {removed} old rows")
    except Exception as err:
        print(f"Daily prices clean-up failed: {err}")

@tasks.loop(time=RECAP_TIME)
async def send_weekly_recaps():
    """Runs every day at 6 p.m. Eastern, but only sends on Sundays."""
    today = datetime.datetime.now(RECAP_TIME.tzinfo).date()
    # The timer runs every day, but we only send on Sundays.
    if today.weekday() != 6:
        return

    for user_id in await run_blocking(db.get_recap_users, today):
        try:
            cards = await run_blocking(db.get_recap_cards, user_id)
            if cards:
                user = await bot.fetch_user(int(user_id))
                await user.send(embed=make_recap(cards))
            # Mark it after sending, so if the message fails, the bot can still try again.
            await run_blocking(db.mark_recap_sent, user_id, today)
        except Exception as err:
            print(f"Weekly recap failed for {user_id}: {err}")
        await asyncio.sleep(1)

async def card_name_autocomplete(interaction: discord.Interaction, current: str):
    game = interaction.namespace.game
    if not game or len(current) < 2:
        return []

    try:
        results = await run_blocking(search_printings, game, current)
    except Exception:
        return []

    choices = []
    for card in results[:25]:
        label = f"{card_label(card['name'], card['version'])} · {set_label(card)}"
        choices.append(app_commands.Choice(name=label[:100], value=card["card_id"][:100]))
    return choices


async def watchlist_autocomplete(interaction: discord.Interaction, current: str):
    game = interaction.namespace.game
    cards = await run_blocking(db.get_watchlist, interaction.user.id)

    choices = []
    for c in cards:
        if game and c["game"] != game:
            continue
        if current.lower() in c["card_name"].lower():
            choices.append(app_commands.Choice(name=c["card_name"][:100], value=c["card_id"]))

    return choices[:25]


async def find_card(game, name):
    """Look a card up by its exact ID first (picked from autocomplete), then by name."""
    try:
        card = await run_blocking(get_card_by_id, game, name)
        if not card:
            card = await run_blocking(search_card, game, name)
        return card
    except Exception as err:
        print(f"Card lookup failed for {game} {name}: {err}")
        return None


def price_embed(card, game_name):
    """The message /price sends for one card."""
    if card["price_usd"] is not None:
        price_text = f"${card['price_usd']:.2f}"
    else:
        price_text = "No price data"

    embed = discord.Embed(
        title=card["name"],
        description=card["set_name"],
        color=discord.Color.purple(),
    )
    embed.add_field(name="Market price", value=price_text, inline=True)
    embed.add_field(name="Game", value=game_name, inline=True)
    if card.get("low_price"):
        embed.add_field(name="Cheapest for sale", value=f"${card['low_price']:.2f} (any condition)", inline=False)
    if card["image_url"]:
        embed.set_thumbnail(url=card["image_url"])
    return embed


@bot.tree.command(name="price", description="Look up the current price of a card")
@app_commands.describe(game="Which trading card game", name="The card's name")
@app_commands.choices(game=GAME_CHOICES)
@app_commands.autocomplete(name=card_name_autocomplete)
async def price(interaction: discord.Interaction, game: app_commands.Choice[str], name: str):
    await interaction.response.defer()

    card = await find_card(game.value, name)
    if not card:
        await interaction.followup.send(f"Couldn't find a card named **{name}**.")
        return

    await interaction.followup.send(embed=price_embed(card, game.name))

PAGE_SIZE = 10

class TrackSelect(discord.ui.Select):
    """The menu for tracking a card from the page you're looking at."""
    def __init__(self):
        super().__init__(placeholder="Choose a card to track...")

    def show_cards(self, cards, start):
        """Fill the menu with the cards on the current page."""
        self.options = [
            discord.SelectOption(
                label=card_label(card["name"], card["version"])[:100],
                description=set_label(card)[:100],
                value=str(number),
            )
            for number, card in enumerate(cards, start)
        ]

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        card = self.view.cards[int(self.values[0])]
        message = await add_to_watchlist(
            interaction.user.id, card, self.view.threshold, self.view.rises
        )
        await interaction.followup.send(message, ephemeral=True)


class SearchPages(discord.ui.View):
    """Search results shown ten at a time."""
    def __init__(self, name, cards, threshold=1.0, rises=False):
        super().__init__(timeout=300)
        self.name = name
        self.cards = cards
        self.threshold = threshold
        self.rises = rises
        self.page = 0
        self.last_page = (len(cards) - 1) // PAGE_SIZE
        self.menu = TrackSelect()
        self.add_item(self.menu)
        self.update_buttons()


    def make_embed(self):
        """The message for the current page."""
        start = self.page * PAGE_SIZE
        lines = []
        for card in self.cards[start:start + PAGE_SIZE]:
            price = "No price" if card["price_usd"] is None else f"${card['price_usd']:.2f}"
            label = card_label(card["name"], card["version"])
            lines.append(f"**{label}** · {set_label(card)} · {price}")

        embed = discord.Embed(
            title=f"Results for {self.name}"[:256],
            description="\n".join(lines),
            color=discord.Color.purple(),
        )
        embed.set_footer(text=f"Page {self.page + 1} of {self.last_page + 1} · {len(self.cards)} results · Market prices")
        return embed

    def update_buttons(self):
        """Turn off Previous on the first page and Next on the last."""
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page == self.last_page
        start = self.page * PAGE_SIZE
        self.menu.show_cards(self.cards[start:start + PAGE_SIZE], start)

    async def show_page(self, interaction):
        """Swap the message over to the current page."""
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="◀ Previous")
    async def previous_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page -= 1
        await self.show_page(interaction)

    @discord.ui.button(label="Next ▶")
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page += 1
        await self.show_page(interaction)

@bot.tree.command(name="search", description="Browse every card that matches a name")
@app_commands.describe(game="Which trading card game", name="All or part of the card's name")
@app_commands.choices(game=GAME_CHOICES)
async def search(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
    name: app_commands.Range[str, 2, 100],
):
    await interaction.response.defer(ephemeral=True)

    await send_search_pages(interaction, game.value, name)


async def send_search_pages(interaction, game, name, threshold=1.0, rises=False):
    """Search for a name and reply with the pages of results."""

    try:
        cards = await run_blocking(search_printings, game, name)
    except Exception as err:
        print(f"Search failed for {game} {name}: {err}")
        await interaction.followup.send("Card search isn't working right now. Please try again in a moment.")
        return

    if not cards:
        await interaction.followup.send(f"No cards found for **{name}**.")
        return

    pages = SearchPages(name, cards, threshold, rises)
    await interaction.followup.send(embed=pages.make_embed(), view=pages)
    

@bot.tree.command(name="track", description="Add a card to your watchlist")
@app_commands.describe(
    game="Which trading card game",
    name="The card's name",
    threshold="Alert me when the price drops by at least this many dollars (default $1.00)",
    rises="Also alert me when the price goes up (off by default)",
)
@app_commands.choices(game=GAME_CHOICES)
@app_commands.autocomplete(name=card_name_autocomplete)
async def track(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
    name: str,
    threshold: app_commands.Range[float, 0.01] = 1.0,
    rises: bool = False,
):
    picked = "|" in name
    await interaction.response.defer(ephemeral=not picked)

    if not picked:
        await send_search_pages(interaction, game.value, name, threshold, rises)
        return

    card = await find_card(game.value, name)
    if not card:
        await interaction.followup.send(f"Couldn't find a card named **{name}**.")
        return

    message = await add_to_watchlist(interaction.user.id, card, threshold, rises)
    await interaction.followup.send(message)

class UntrackSelect(discord.ui.Select):
    def __init__(self, cards):
        options = [
            discord.SelectOption(
                label=c["card_name"][:100],
                description=GAME_NAMES.get(c["game"], c["game"]),
                value=f"{c['game']}|{c['card_id']}",
            )
            for c in cards[:25]
        ]
        super().__init__(
            placeholder="Choose cards to stop tracking...",
            min_values=1,
            max_values=len(options),
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        removed = 0
        for value in self.values:
            game, card_id = value.split("|", 1)
            if await run_blocking(db.untrack_card, interaction.user.id, game, card_id):
                removed += 1

        word = "card" if removed == 1 else "cards"
        await interaction.response.edit_message(
            content=f"Removed {removed} {word} from your watchlist.",
            view=None,
        )


@bot.tree.command(name="untrack", description="Pick cards to remove from your watchlist")
async def untrack(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)

    cards = await run_blocking(db.get_watchlist, interaction.user.id)
    if not cards:
        await interaction.followup.send("Your watchlist is empty.", ephemeral=True)
        return

    view = discord.ui.View(timeout=120)
    view.add_item(UntrackSelect(cards))

    message = "Which cards do you want to stop tracking?"
    if len(cards) > 25:
        message += f" (Showing the 25 most recent of {len(cards)}.)"

    await interaction.followup.send(message, view=view, ephemeral=True)


GAME_NAMES = {choice.value: choice.name for choice in GAME_CHOICES}


@bot.tree.command(name="watchlist", description="Show the cards you're tracking")
async def watchlist(interaction: discord.Interaction):
    await interaction.response.defer()

    cards = await run_blocking(db.get_watchlist, interaction.user.id)
    if not cards:
        await interaction.followup.send("Your watchlist is empty. Use /track to add a card.")
        return

    embed = discord.Embed(title="Your Watchlist", color=discord.Color.purple())
    for c in cards[:25]:
        if c["last_price"] is not None:
            price_text = f"${c['last_price']:.2f}"
        else:
            price_text = "No price yet"
        change_word = "moves" if c["alert_on_rise"] else "drops"
        embed.add_field(
            name=c["card_name"][:256],
            value=f"{GAME_NAMES.get(c['game'], c['game'])} · {price_text} · alert if it {change_word} ${c['alert_threshold']:.2f}",
            inline=False,
        )

    if len(cards) > 25:
        embed.set_footer(text=f"Showing 25 of {len(cards)} cards")

    await interaction.followup.send(embed=embed)


async def add_to_watchlist(user_id, card, threshold=1.0, rises=False):
    """Track one card for one person. Returns the message to show them."""
    label = card_label(card["name"], card["version"])
    added = await run_blocking(
        db.track_card,
        user_id,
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
    if not added:
        return f"You're already tracking **{label}**."

    if rises:
        await run_blocking(db.set_alert_on_rise, user_id, card["game"], card["card_id"], True)
    if card["price_usd"] is not None:
        await run_blocking(db.record_price, card["card_id"], card["game"], card["price_usd"])

    change_word = "moves" if rises else "drops"
    message = (
        f"Now tracking **{label}** ({card['set_name']}). "
        f"I'll DM you if the market price {change_word} by ${threshold:.2f} or more."
    )
    note = price_note(card["game"])
    if note:
        message += f"\n-# {note}"
    return message


def find_moves(cards):
    """Every card whose price changed this week, as (change, card), biggest drop first."""
    moves = []
    for card in cards:
        if card["old_price"] is None:
            continue
        change = round(card["now_price"] - card["old_price"], 2)
        if change != 0:
            moves.append((change, card))
    moves.sort(key=lambda move: move[0])
    return moves


def recap_line(change, card):
    """One card in the recap, like "**Liliana Vess (Foil)** · -$2.10 (now $14.00)"."""
    sign = "+" if change > 0 else "-"
    label = card_label(card["card_name"], card["version"])
    return f"**{label}** · {sign}${abs(change):,.2f} (now ${card['now_price']:,.2f})"


def make_recap(cards):
    """The weekly recap message for one person's watchlist."""
    moves = find_moves(cards)
    total = sum(card["now_price"] for card in cards)
    week_change = round(sum(change for change, card in moves), 2)
    direction = "up" if week_change > 0 else "down"

    embed = discord.Embed(
        title="Your weekly Foilbeat recap",
        description=f"Your watchlist is worth **${total:,.2f}**, {direction} ${abs(week_change):,.2f} this week.",
        color=discord.Color.purple(),
    )
    if week_change == 0:
        embed.description = f"Your watchlist is worth **${total:,.2f}**, the same as last week."

    drops = [recap_line(*move) for move in moves[:3] if move[0] < 0]
    rises = [recap_line(*move) for move in moves[::-1][:3] if move[0] > 0]
    if drops:
        embed.add_field(name="Biggest drops", value="\n".join(drops), inline=False)
    if rises:
        embed.add_field(name="Biggest rises", value="\n".join(rises), inline=False)
    embed.set_footer(text="Turn this off any time with /recap")
    return embed


@bot.tree.command(name="recap", description="Turn your weekly watchlist recap on or off")
@app_commands.describe(on="True to get a DM every Sunday, False to stop")
async def recap(interaction: discord.Interaction, on: bool):
    await interaction.response.defer(ephemeral=True)

    if on:
        changed = await run_blocking(db.start_recap, interaction.user.id)
        message = "Your weekly recap is on. I'll DM you every Sunday at 6 p.m. ET."
    else:
        changed = await run_blocking(db.stop_recap, interaction.user.id)
        message = "Your weekly recap is off."

    if not changed:
        message = f"Your weekly recap was already {'on' if on else 'off'}."
    await interaction.followup.send(message)

@bot.tree.command(name="history", description="Show recent prices for a card you're tracking")
@app_commands.describe(game="Which trading card game", name="The card's name")
@app_commands.choices(game=GAME_CHOICES)
@app_commands.autocomplete(name=watchlist_autocomplete)
async def history(interaction: discord.Interaction, game: app_commands.Choice[str], name: str):
    await interaction.response.defer()

    rows = await run_blocking(db.get_price_history, name, game.value, 10)
    if not rows:
        await interaction.followup.send(
            "No price history for that card yet. Track it first with /track."
        )
        return

    card_name = name
    for c in await run_blocking(db.get_watchlist, interaction.user.id):
        if c["card_id"] == name and c["game"] == game.value:
            card_name = c["card_name"]
            break

    embed = discord.Embed(title=f"Price History: {card_name}", color=discord.Color.purple())
    for row in rows:
        if row["price_usd"] is not None:
            price_text = f"${row['price_usd']:.2f}"
        else:
            price_text = "N/A"
        embed.add_field(
            name=discord.utils.format_dt(row["recorded_at"], "f"),
            value=price_text,
            inline=False,
        )

    await interaction.followup.send(embed=embed)


def run_bot():
    """Log in and run. If Discord refuses the login, wait and start over instead of crashing,
    because trying again right away only makes a rate limit last longer."""
    try:
        bot.run(TOKEN)
    except discord.HTTPException as err:
        minutes = LOGIN_RETRY_SECONDS // 60
        print(f"Discord refused the login (status {err.status}). Trying again in {minutes} minutes.", flush=True)
        time.sleep(LOGIN_RETRY_SECONDS)
        os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    db.init_db()
    start_background_loading(download=True)
    run_bot()