"""Generic English / Indian-real-estate wording used to tell a BUYER's public question from a seller's, broker's or portal's ad.
Patterns describe how people write, never specific accounts, URLs or businesses. Listing portals are rejected by host."""
import re

PORTALS = ("99acres.com", "magicbricks.com", "housing.com", "nobroker.in", "squareyards.com", "commonfloor.com", "olx.in", "makaan.com", "roofandfloor.com",
           "propertywala.com", "justdial.com", "sulekha.com", "indiamart.com", "quikr.com", "proptiger.com", "realestateindia.com", "indiaproperty.com", "tradeindia.com")
_S = (r"bookings?\s+(?:is |are )?(?:now )?open", r"limited (?:plots|units|offer)|(?:last|few|only \d+) plots? left|plots? left",
      r"plots? (?:are )?available|available plots?|plots? for sale|\bfor sale\b", r"free (?:site|plot) visit|site visit free",
      r"call (?:us|now|for price|today)|contact (?:us|now|for price)|enquire now|whatsapp (?:us|now)|dm (?:me )?for (?:price|details)",
      r"(?:rera )?approved project by", r"book your (?:plot|site|dream)", r"\bwe (?:offer|are offering)\b|\bour (?:project|layout|plots?)\b",
      r"starting (?:from|at) (?:just )?(?:₹|rs\.?)?\s*\d", r"looking for (?:buyers|customers|clients)", r"exclusive offer|hot deal|best price|pre-?launch offer|special offer",
      r"looking for (?:the|a|an|your) (?:perfect|best|ideal|right|dream)", r"\b(?:your|ur) (?:dream|future|own) (?:home|house|plot|investment)",
      r"ideal (?:location|place|plot)|prime location", r"booking (?:amt|amount)|token amount|no[- ]cost emi|easy (?:installments?|emi)|\d+ months? (?:no cost )?emi",
      r"plots? in (?:just|only)|\b(?:in|at) just (?:₹|rs\.?)?\s*\d|\bonly (?:₹|rs\.?)\s*\d")
SELLER = tuple(re.compile(p, re.I) for p in _S)
ACTIVE = re.compile(r"looking (?:for|to)(?! (?:buyers|customers|clients))|wants? to (?:buy|purchase|invest|get)|wanna buy|planning (?:to|on)|plans? to (?:buy|purchase)|"
                    r"ready to (?:buy|book)|shortlist\w*|about to (?:buy|book)|need (?:a|to buy)", re.I)
SEEKING = re.compile(r"suggest\w*|recommend\w*|advice|advise|opinion|guidance|which (?:area|one|location|corridor|layout|builder)|best (?:area|location|corridor|place)|"
                     r"where (?:to|should i) (?:buy|invest)|anyone (?:bought|purchased|invested|know|has|have|tried)|is it (?:worth|safe|good)|should i|can i|"
                     r"how (?:to|do i|can i) (?:buy|verify|check)|help me|need help|my budget|our budget|budget (?:is|of|around)|(?:under|within|upto|up to) \d", re.I)
FIRST_PERSON = re.compile(r"\b(?:i|i'm|im|i am|we|we're|my|our|me)\b", re.I)
COMPARE = re.compile(r"\bvs\.?\s|\bversus\b|compar\w+|which (?:area|one|location|corridor|is better)|best (?:area|location|corridor)", re.I)
DOUBT = re.compile(r"\b(?:safe|safety|verif\w*|check(?:ing)?|legit\w*|genuine|clear title|title|registry|fraud|scam|dispute|doubt|valid|loan)\b", re.I)
INVEST = re.compile(r"\binvest\w*|appreciation|returns?\b|\broi\b|resale value", re.I)
PUBLISHERS = ("youtube.com", "youtu.be", "facebook.com", "instagram.com", "news.google.com")   # the page author is the publisher, usually a seller
BUYER_ASK = re.compile(r"\b(?:i|i'm|im|i am|we|we're|we are|my|our)\b[^.?!]{0,60}\b(?:looking|want|wanna|planning|plan|need|searching|thinking|confused|budget)", re.I)
MAX_AGE_DAYS = 548                      # older than 18 months is never kept
