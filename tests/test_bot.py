from bot import price_embed


def field_names(card):
    """The labels /price would show for a card."""
    embed = price_embed(card, "Test Game")
    return [field.name for field in embed.fields]


def test_price_shows_the_cheapest_listing():
    card = {"name": "Raichu", "set_name": "Base Set", "price_usd": 314.73,
            "low_price": 290.00, "image_url": None}

    assert field_names(card) == ["Market price", "Game", "Cheapest for sale"]


def test_price_works_for_magic_cards():
    card = {"name": "Tundra", "set_name": "Revised Edition", "price_usd": 719.36,
            "image_url": "https://example.com/tundra.jpg"}

    assert field_names(card) == ["Market price", "Game"]