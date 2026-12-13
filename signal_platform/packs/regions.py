"""Region gazetteer: the main cities of a state, and the main metros of a country. A brief that names only a state ("Maharashtra") or only a
country ("India") used to give discovery ONE place word, so every burst asked almost the same queries and saw the same few sites; and a
B2B site that says "Pune" never proved it is in Maharashtra. Lower-case public place names only (no businesses, people or URLs)."""

STATE_CITIES = {
    "IN": {
        "maharashtra": ("mumbai", "pune", "nagpur", "thane", "nashik", "navi mumbai", "aurangabad", "chhatrapati sambhajinagar", "kolhapur",
                        "solapur", "amravati", "nanded", "sangli", "jalgaon", "akola", "latur", "ahmednagar", "satara", "chandrapur",
                        "wardha", "pimpri chinchwad", "kalyan", "vasai virar", "panvel", "ratnagiri", "dhule", "yavatmal", "bhiwandi"),
        "gujarat": ("ahmedabad", "surat", "vadodara", "rajkot", "gandhinagar", "bhavnagar", "jamnagar", "anand", "vapi", "bharuch"),
        "karnataka": ("bengaluru", "bangalore", "mysuru", "mysore", "mangaluru", "hubballi", "belagavi", "davanagere", "ballari", "tumakuru"),
        "madhya pradesh": ("indore", "bhopal", "jabalpur", "gwalior", "ujjain", "sagar", "rewa", "satna"),
        "telangana": ("hyderabad", "secunderabad", "warangal", "karimnagar", "nizamabad", "khammam"),
        "tamil nadu": ("chennai", "coimbatore", "madurai", "tiruchirappalli", "salem", "tiruppur", "erode", "vellore"),
        "delhi": ("new delhi", "delhi", "dwarka", "rohini", "saket"),
        "uttar pradesh": ("lucknow", "noida", "greater noida", "ghaziabad", "kanpur", "agra", "varanasi", "prayagraj", "meerut"),
        "rajasthan": ("jaipur", "jodhpur", "udaipur", "kota", "ajmer", "bikaner"),
        "west bengal": ("kolkata", "howrah", "durgapur", "siliguri", "asansol"),
        "haryana": ("gurugram", "gurgaon", "faridabad", "panipat", "ambala", "karnal"),
        "chhattisgarh": ("raipur", "bhilai", "bilaspur", "durg", "korba"),
        "kerala": ("kochi", "thiruvananthapuram", "kozhikode", "thrissur", "kollam"),
        "andhra pradesh": ("visakhapatnam", "vijayawada", "guntur", "tirupati", "nellore"),
        "punjab": ("ludhiana", "amritsar", "jalandhar", "mohali", "patiala"),
    },
}
METROS = {"IN": ("mumbai", "delhi", "bengaluru", "hyderabad", "chennai", "kolkata", "pune", "ahmedabad", "nagpur", "jaipur", "lucknow", "indore",
                 "surat", "chandigarh", "kochi", "coimbatore", "bhopal", "nashik", "vadodara", "visakhapatnam")}
COUNTRY_NAMES = {"IN": ("india", "pan india", "all india")}

def _key(v): return " ".join(str(v or "").lower().replace("-", " ").split())

def _entry(country, v):
    """'Maharashtra, India' is the state Maharashtra: country words after a comma only qualify the place."""
    parts = [_key(x) for x in str(v or "").split(",") if _key(x)]
    keep = [x for x in parts if not is_country(country, x)] or parts
    return keep[0] if len(keep) == 1 else _key(v)

def cities_of_state(country, state):
    """Main cities of `state` in `country` (lower-case, in order); () for a place that is not a known state."""
    return (STATE_CITIES.get(str(country or "IN").upper()) or {}).get(_key(state), ())

def is_state(country, name): return bool(cities_of_state(country, name))

def metros(country): return METROS.get(str(country or "IN").upper(), ())

def is_country(country, name): return _key(name) in COUNTRY_NAMES.get(str(country or "IN").upper(), ())

def expand(country, places):
    """The brief's own places first, then the main cities of every state it names, then (only when it names no city or state at all, just
    the country) the country's metros. Lower-case, no duplicates."""
    places = [_entry(country, p) for p in places or () if _key(p)]
    out = [p for p in places if not is_country(country, p)]
    for p in places:
        out += cities_of_state(country, p)
    if not out and any(is_country(country, p) for p in places): out += metros(country)
    return list(dict.fromkeys(out))

def extra(country, entries):
    """Only the places `expand` ADDS for these whole location entries (state cities, or metros for a country-only brief), never the entries
    themselves: "Nagpur, Maharashtra" is one city with its state, not a new place, and adds nothing."""
    own = {_entry(country, e) for e in entries or ()}
    return [c for c in expand(country, entries) if c not in own]
