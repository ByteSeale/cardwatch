import requests

from cards import HEADERS

# Pokemon: a card with more than one version
response = requests.get(
    "https://api.tcgdex.net/v2/en/cards/lc-3",
    headers=HEADERS,
    timeout=15,
)
pokemon = response.json()

if "name" not in pokemon:
    print("POKEMON not found:", response.status_code, pokemon)
else:
    print("POKEMON:", pokemon["name"], "|", pokemon["set"]["name"])
    print("   Versions:", pokemon.get("variants"))
    for version, prices in ((pokemon.get("pricing") or {}).get("tcgplayer") or {}).items():
        print("   ", version, "->", prices)

# One Piece: a card that has alternate arts
onepiece = requests.get(
    "https://optcgapi.com/api/sets/card/OP01-120/",
    headers=HEADERS,
    timeout=15,
).json()
print()
print("ONE PIECE:", len(onepiece), "results")
for card in onepiece:
    print("   ", card)
    print()