import app
import bot
import cards


def test_every_game_is_set_up_everywhere():
    games = set(app.GAME_NAMES)

    assert set(cards.GET_CARD) == games
    assert set(cards.SEARCH) == games
    assert set(bot.DAILY_FETCHERS) == games
    assert {choice.value for choice in bot.GAME_CHOICES} == games
