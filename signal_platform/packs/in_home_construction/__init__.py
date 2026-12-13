"""India pack `in_home_construction`: people buying land / homes, building a house, doing interiors or hiring home services, and the B2B suppliers
that sell to builders. Five sub-niches. Every phrase is a generic buyer question (English + Hinglish) or a community scope; no city, client,
channel, person or result URL is listed here. Portals and broker-heavy sites go to the blocklist so their own listings are never leads."""

NAME, LABEL, COUNTRY, DEFAULT = "in_home_construction", "India home & construction", "IN", "land_plots_flats"

PORTALS = ("99acres.com", "magicbricks.com", "housing.com", "nobroker.in", "commonfloor.com", "makaan.com", "squareyards.com", "proptiger.com",
           "olx.in", "quikr.com", "indiamart.com", "justdial.com", "sulekha.com", "urbancompany.com", "nestaway.com", "anarock.com")
COMMUNITY = ("site:reddit.com", "site:quora.com", "site:indianrealestateforum.com", "site:mouthshut.com", "site:t.me")

SUB = {
    "land_plots_flats": {
        "label": "Land, plots & flats", "mode": "B2C",
        "keywords": ["plot", "residential plot", "flat", "2bhk", "3bhk", "row house"],
        "phrases": ("plot lena hai", "flat lena hai", "kaunsa area best hai", "rate kya chal raha hai", "budget mein plot", "loan milega kya",
                    "NA plot", "RERA approved", "resale flat", "first home"),
        "dev": ("metro", "ring road", "expressway", "new layout", "plot rates", "upcoming area"),
        "topic": ("plot", "plots", "land", "layout", "flat", "flats", "apartment", "2bhk", "3bhk", "row house", "property", "properties", "bungalow"),
        "tours": ("residential plot tour", "plot site visit", "nmrda plot", "flat tour"),
    },
    "home_building_consultants": {
        "label": "Home building & consultants", "mode": "B2C",
        "keywords": ["house construction", "home construction", "architect", "civil contractor", "building plan"],
        "phrases": ("ghar banwana hai", "construction cost per sqft", "contractor chahiye", "architect suggest karo", "map pass", "naksha",
                    "turnkey construction", "labour rate", "bhoomi pujan"),
        "dev": ("construction cost", "house plan", "contractor review", "material rates"),
    },
    "interiors_home_decor": {
        "label": "Interiors & home decor", "mode": "B2C",
        "keywords": ["interior designer", "modular kitchen", "wardrobe", "false ceiling", "home interior"],
        "phrases": ("interior karwana hai", "modular kitchen cost", "2bhk interior budget", "designer suggest karo", "wardrobe ka rate",
                    "false ceiling cost", "home makeover"),
        "dev": ("interior cost", "modular kitchen", "home tour", "2bhk interior"),
    },
    "local_home_services": {
        "label": "Local home services", "mode": "B2C",
        "keywords": ["waterproofing", "painting", "plumber", "electrician", "solar rooftop", "pest control"],
        "phrases": ("seepage problem", "waterproofing karwana hai", "painter chahiye", "solar lagwana hai", "rate kya hai", "achha contractor batao"),
        "dev": ("waterproofing", "solar rooftop", "house painting cost"),
    },
    "industry_b2b_suppliers": {
        "label": "Builders & B2B suppliers", "mode": "B2B",
        "keywords": ["builder", "developer", "construction company", "real estate developer", "contractor"],
        "segments": ["Builders / Developers", "Construction companies", "Civil contractors", "Architects & interior firms"],
        "phrases": ("new project launch", "tender", "procurement", "vendor registration", "bulk order"),
        "dev": ("new project", "launch", "site progress"),
    },
}
