# The home page's command list, and the example Discord reply shown for each one.
COMMANDS = [
    {
        "name": "/search",
        "text": "Browse every match with its price, then pick one to track.",
        "title": "Results for tundra",
        "lines": [
            "Tundra · Revised Edition · $719.36",
            "Tundra · Unlimited Edition · $1200.98",
            "Tundra · Collectors' Edition · $322.25",
        ],
        "menu": "Choose a card to track...",
    },
    {
        "name": "/price",
        "text": "Look up what a card costs right now.",
        "title": "Tundra",
        "lines": ["Revised Edition", "Market price: $719.36", "Game: Magic: The Gathering"],
    },
    {
        "name": "/track",
        "text": "Add a card to your watchlist and choose how big a drop to hear about.",
        "title": "Now tracking Tundra",
        "lines": ["I'll DM you if the market price drops by $5.00 or more."],
    },
    {
        "name": "/watchlist",
        "text": "See every card you're tracking.",
        "title": "Your Watchlist",
        "lines": ["Tundra · $719.36 · alert if it drops $5.00", "Savannah · $410.54 · alert if it drops $5.00"],
    },
    {
        "name": "/history",
        "text": "See recent prices for a card you track.",
        "title": "Price History: Tundra",
        "lines": ["Today · $719.36", "Yesterday · $724.10", "2 days ago · $731.00"],
    },
    {
        "name": "/recap",
        "text": "Get a summary of your watchlist every Sunday.",
        "title": "Your weekly Foilbeat recap",
        "lines": [
            "Your watchlist is worth $1,129.90, down $11.64 this week.",
            "Biggest drop: Tundra · -$11.64",
        ],
    },
    {
        "name": "/untrack",
        "text": "Pick cards to stop tracking.",
        "title": "Which cards do you want to stop tracking?",
        "lines": [],
        "menu": "Choose cards to stop tracking...",
    },
]
