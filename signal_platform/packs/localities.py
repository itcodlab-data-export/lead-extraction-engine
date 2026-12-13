"""Locality gazetteer: the well-known localities, corridors and planning-authority names of a city, used as places for public buyer posts.
A YouTube plot tour titled "Besa 1500 sqft plot" is in Nagpur even though the title never says "Nagpur"; without this list such posts and
every comment under them were dropped as off-geo. Lower-case place names only (no businesses, people, URLs or projects)."""

LOCALITIES = {
    "IN": {
        "nagpur": ("wardha road", "mihan", "besa", "pipla", "beltarodi", "hingna", "jamtha", "koradi", "kanholi", "samruddhi", "nmrda",
                   "manish nagar", "hudkeshwar", "butibori", "kamptee", "khapri", "shankarpur", "wadi", "dighori", "umred road", "katol road",
                   "amravati road", "kalmeshwar", "godhani", "mouda", "gondkhairi", "trimurti nagar", "pardi", "kharbi", "wathoda"),
    },
}

def of(country, cities):
    """Localities of the campaign's cities (keeps order, no duplicates); [] for a city not in the list."""
    table = LOCALITIES.get(str(country or "").upper()) or {}
    out = [loc for c in cities or () for loc in table.get(str(c).lower(), ())]
    return list(dict.fromkeys(out))
