"""Areas events happen in, with a centre point for rough distances."""

import math

PLACES = {
    "mission": ("Mission", 37.7599, -122.4148),
    "soma": ("SoMa", 37.7785, -122.4056),
    "hayes": ("Hayes Valley", 37.7759, -122.4245),
    "northbeach": ("North Beach", 37.8061, -122.4103),
    "sunset": ("Sunset", 37.7535, -122.4950),
    "richmond": ("Richmond", 37.7800, -122.4830),
    "dogpatch": ("Dogpatch", 37.7576, -122.3880),
    "castro": ("Castro", 37.7609, -122.4350),
    "chinatown": ("Chinatown", 37.7941, -122.4078),
    "japantown": ("Japantown", 37.7854, -122.4294),
    "westernaddition": ("Western Addition", 37.7790, -122.4330),
    "presidio": ("Presidio", 37.7989, -122.4662),
    "ggpark": ("Golden Gate Park", 37.7694, -122.4862),
    "embarcadero": ("Embarcadero", 37.7955, -122.3937),
    "fidi": ("Financial District", 37.7946, -122.3999),
    "bernal": ("Bernal Heights", 37.7389, -122.4152),
    "oakland": ("Oakland", 37.8044, -122.2712),
    "berkeley": ("Berkeley", 37.8715, -122.2730),
    "marin": ("Marin Headlands", 37.8270, -122.4990),
    "pacifica": ("Pacifica", 37.6000, -122.5020),
    "mountainview": ("Mountain View", 37.4143, -122.0774),
}


def place_name(key):
    return PLACES[key][0] if key in PLACES else key


def distance_km(a, b):
    """Straight-line distance between two areas' centres."""
    if a not in PLACES or b not in PLACES:
        return 10.0
    _, lat1, lon1 = PLACES[a]
    _, lat2, lon2 = PLACES[b]
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))
