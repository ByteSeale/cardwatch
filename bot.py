import os
import discord
from discord import app_commands
from discord.ext import commands, tasks
import asyncio
from dotenv import load_dotenv

from cards import search_card, get_mtg_printings, get_pokemon_printings, get_card_by_id, get_yugioh_printings, get_onepiece_printings
import db

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    db.init_db()
    await bot.tree.sync()
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("Slash commands synced.")
    check_prices.start()

@tasks.loop(minutes=30)
async def check_prices():
    tracked = db.get_all_tracked_cards()
    for item in tracked:
        game = item["game"]
        card_id = item["card_id"]

        card = get_card_by_id(game, card_id)
        if not card or card["price_usd"] is None:
            continue

        new_price = card["price_usd"]
        db.record_price(card_id, game, new_price)

        trackers = db.get_trackers_for_card(game, card_id)
        for tracker in trackers:
            old_price = tracker["last_price"]
            threshold = tracker["alert_threshold"] or 1.0

            if old_price is not None and abs(new_price - old_price) >= threshold:
                try:
                    user = await bot.fetch_user(int(tracker["user_id"]))
                    direction = "up" if new_price > old_price else "down"
                    await user.send(
                        f"**{tracker['card_name']}** moved {direction}: "
                        f"${old_price:.2f} -> ${new_price:.2f} (threshold: ${threshold:.2f})"
                    )
                except discord.Forbidden:
                    pass

            db.update_last_price(tracker["id"], new_price)

        await asyncio.sleep(1)



async def card_name_autocomplete(interaction: discord.Interaction, current: str):
    game = interaction.namespace.game
    if not game or len(current) < 2:
        return []

    if game == "mtg":
        printings = get_mtg_printings(current)
        return [
            app_commands.Choice(name=f"{c['name']} ({c['set_name']})"[:100], value=c["id"])
            for c in printings
        ]
    elif game == "pokemon":
        printings = get_pokemon_printings(current)
        return [
            app_commands.Choice(name=f"{c['name']} ({c['set']['name']})"[:100], value=c["id"])
            for c in printings
        ]
    elif game == "yugioh":
        printings = get_yugioh_printings(current)
        return [
            app_commands.Choice(name=f"{c['name']} ({c['set_name']})"[:100], value=c["unique_id"])
            for c in printings
        ]
    elif game == "onepiece":
        printings = get_onepiece_printings(current)
        return [
            app_commands.Choice(name=f"{c['card_name']} ({c['set_name']})"[:100], value=c["card_set_id"])
            for c in printings
        ]
    return []


@bot.tree.command(name="price", description="Look up the current price of a card")
@app_commands.autocomplete(name=card_name_autocomplete)
@app_commands.describe(game="Which trading card game", name="The card's name")
@app_commands.choices(game=[
    app_commands.Choice(name="Magic: The Gathering", value="mtg"),
    app_commands.Choice(name="Pokemon", value="pokemon"),
    app_commands.Choice(name="Yu-Gi-Oh!", value="yugioh"),
    app_commands.Choice(name="One Piece", value="onepiece"),
])

async def price(interaction: discord.Interaction, game: app_commands.Choice[str], name: str):
    await interaction.response.defer()

    card = get_card_by_id(game.value, name)
    if not card:
        card = search_card(game.value, name)

    if not card:
        await interaction.followup.send(f"Couldn't find a card named **{name}**.")
        return


    price_str = f"${card['price_usd']:.2f}" if card["price_usd"] else "No price data"

    embed = discord.Embed(
        title=card["name"],
        description=f"{card['set_name']}",
        color=discord.Color.purple(),
    )
    embed.add_field(name="Price", value=price_str, inline=True)
    embed.add_field(name="Game", value=game.name, inline=True)
    if card["image_url"]:
        embed.set_thumbnail(url=card["image_url"])

    await interaction.followup.send(embed=embed)

@bot.tree.command(name="track", description="Add a card to your watchlist")
@app_commands.autocomplete(name=card_name_autocomplete)
@app_commands.describe(game="Which trading card game", name="The card's name", threshold="Alert when price changes by this much (default $1.00)")
@app_commands.choices(game=[
    app_commands.Choice(name="Magic: The Gathering", value="mtg"),
    app_commands.Choice(name="Pokemon", value="pokemon"),
    app_commands.Choice(name="Yu-Gi-Oh!", value="yugioh"),
    app_commands.Choice(name="One Piece", value="onepiece"),
])

async def track(interaction: discord.Interaction, game: app_commands.Choice[str], name: str, threshold: float = 1.0):
    await interaction.response.defer()

    card = get_card_by_id(game.value, name)
    if not card:
        card = search_card(game.value, name)
    if not card:
        await interaction.followup.send(f"Couldn't find a card named **{name}**.")
        return

    added = db.track_card(
        interaction.guild_id, interaction.user.id, card["game"], card["name"], card["card_id"],
        alert_threshold=threshold, last_price=card["price_usd"],
    )
    if card["price_usd"]:
        db.record_price(card["card_id"], card["game"], card["price_usd"])

    if added:
        await interaction.followup.send(f"Now tracking **{card['name']}** ({card['set_name']}). I'll DM you if the price moves by ${threshold:.2f} or more.")
    else:
        await interaction.followup.send(f"You're already tracking **{card['name']}**.")



async def watchlist_autocomplete(interaction: discord.Interaction, current: str):
    game = interaction.namespace.game
    cards = db.get_watchlist(interaction.guild_id, interaction.user.id)

    results = []
    for c in cards:
        game_value = game.value if hasattr(game, "value") else game
        if game_value and c["game"] != game_value:
            continue
        if current.lower() in c["card_name"].lower():
            results.append(app_commands.Choice(name=c["card_name"][:100], value=c["card_id"]))

    return results[:25]



@bot.tree.command(name="untrack", description="Remove a card from your watchlist")
@app_commands.autocomplete(name=watchlist_autocomplete)
@app_commands.describe(game="mtg or pokemon", name="The card's name")
@app_commands.choices(game=[
    app_commands.Choice(name="Magic: The Gathering", value="mtg"),
    app_commands.Choice(name="Pokemon", value="pokemon"),
])
async def untrack(interaction: discord.Interaction, game: app_commands.Choice[str], name: str):

    await interaction.response.defer()

    card = get_card_by_id(game.value, name)
    if not card:
        card = search_card(game.value, name)
    if not card:
        await interaction.followup.send(f"Couldn't find a card named **{name}**.")
        return

    removed = db.untrack_card(interaction.guild_id, interaction.user.id, card["game"], card["card_id"])
    if removed:
        await interaction.followup.send(f"Stopped tracking **{card['name']}**.")
    else:
        await interaction.followup.send(f"You weren't tracking **{card['name']}**.")




@bot.tree.command(name="watchlist", description="Show your tracked cards")
async def watchlist(interaction: discord.Interaction):
    await interaction.response.defer()

    cards = db.get_watchlist(interaction.guild_id, interaction.user.id)
    if not cards:
        await interaction.followup.send("Your watchlist is empty. Use /track to add a card.")
        return

    embed = discord.Embed(title="Your Watchlist", color=discord.Color.purple())
    for c in cards[:25]:
        embed.add_field(name=c["card_name"], value=c["game"].upper(), inline=True)

    await interaction.followup.send(embed=embed)

@bot.tree.command(name="history", description="Show price history for a tracked card")
@app_commands.autocomplete(name=watchlist_autocomplete)
@app_commands.describe(game="Which trading card game", name="The card's name")
@app_commands.choices(game=[
    app_commands.Choice(name="Magic: The Gathering", value="mtg"),
    app_commands.Choice(name="Pokemon", value="pokemon"),
    app_commands.Choice(name="Yu-Gi-Oh!", value="yugioh"),
    app_commands.Choice(name="One Piece", value="onepiece"),
])
async def history(interaction: discord.Interaction, game: app_commands.Choice[str], name: str):
    await interaction.response.defer()

    rows = db.get_price_history(name, game.value, limit=10)
    if not rows:
        await interaction.followup.send("No price history found for that card yet. Track it first with /track.")
        return

    card_name = None
    watchlist_entry = db.get_watchlist(interaction.guild_id, interaction.user.id)
    for c in watchlist_entry:
        if c["card_id"] == name and c["game"] == game.value:
            card_name = c["card_name"]
            break

    embed = discord.Embed(
        title=f"Price History: {card_name or name}",
        color=discord.Color.purple(),
    )
    for row in rows:
        price_str = f"${row['price_usd']:.2f}" if row["price_usd"] else "N/A"
        embed.add_field(name=row["recorded_at"], value=price_str, inline=False)

    await interaction.followup.send(embed=embed)





if __name__ == "__main__":
    bot.run(TOKEN)
