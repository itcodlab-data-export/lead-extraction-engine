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
ARTICLE = re.compile(r"(?:^|\s)#{1,3}\s|\b(?:best areas? to (?:invest|buy|live)|top \d+\b|complete guide|buyer'?s guide|investment guide|price trends?|market (?:update|report|outlook)|future of)\b", re.I)   # a site's own article, not a person's question
PUBLISHERS = ("youtube.com", "youtu.be", "facebook.com", "instagram.com", "news.google.com")   # the page author is the publisher, usually a seller
BUYER_ASK = re.compile(r"\b(?:i|i'm|im|i am|we|we're|we are|my|our)\b[^.?!]{0,60}\b(?:looking|want|wanna|planning|plan|need|searching|thinking|confused|budget)", re.I)
MAX_AGE_DAYS = 548                      # older than 18 months is never kept

# --- Comments (YouTube / Reddit / forum replies): a buyer comment is short, often Hinglish, and only makes sense with its parent post. ---
BUYER_COMMENT = re.compile(
    r"\brate\s+(?:kya|kitna|kitni|kya\s+hai|batao|bataiye)|\bkitne\s+(?:ka|ki|ke|me|mein)\b|\bkitna\s+(?:hai|padega|lagega)|\bprice\s+(?:kya|kitna|batao|please|pls|plz)|"
    r"\b(?:what(?:'s| is) the (?:price|rate|cost)|price\s*\?|rate\s*\?|cost\s*\?)|\bsend (?:me )?(?:the )?details|\bdetails (?:please|pls|plz|bhejo|share|send)|"
    r"\b(?:i(?:'m| am)?|we are|me|mujhe|hum)\s+(?:interested|intrested)|\binterested\b|\bsite visit\b|\bvisit (?:karna|krna|chahiye|possible)|"
    r"\bloan (?:milega|available|possible|hoga|facility)|\bbank loan\b|\bemi (?:option|milega|available)|\bcontact (?:number|no\.?|details)\s*\??|"
    r"\b(?:call|ring) me\b|\bwhats\s?app (?:me|karo|kijiye|kro)|\bwhatsapp (?:number|no\.?)\s*\??|\bshare (?:the )?(?:brochure|details|location|map|layout)|"
    r"\bbrochure\b|\b(?:nmrda|nit|rl|rera|dtcp)\s+(?:hai|he|approved|sanctioned)\s*(?:kya|\?)|\b(?:nmrda|rera|rl)\s*(?:approved\s*)?\?|"
    r"\brate per sq\.?\s?f(?:ee)?t|\bshare (?:your )?(?:contact|number)|\b(?:mujhe|hume|humko)\s+(?:bhi\s+)?chahiye|\bmy budget\b|\bbudget\s+\d+\s*(?:lakh|lac|l)\b|"
    r"\b(?:available|bacha|baki|left)\s+hai\s*(?:kya|\?)|\b(?:possession|registry)\s+(?:kab|kaise|kya)|\blocation (?:kya|kaha|kahan|please|pls)|\bkaha(?:n)? (?:hai|par)",
    re.I)
GENERIC_COMMENT = re.compile(r"^\s*(?:nice|good|great|awesome|superb|best|wow|amazing|helpful|very (?:nice|good|helpful)|thanks?|thank you|thx|first|"
                             r"nice (?:video|info|information|project)|good (?:video|info|information|job|work)|👍|🔥|❤️|🙏)[\s!.🙏👍🔥❤️]*$", re.I)
BROKER_COMMENT = re.compile(r"\b(?:i|we) (?:have|also have|sell|deal in|provide|offer)\b[^.?!]{0,40}\b(?:plots?|flats?|layouts?|projects?|properties|options)|"
                            r"\bcontact (?:me|us) for\b|\bdm (?:me|us) for\b|\bour (?:company|firm|agency|project|layout)\b|\bbroker\b|\bagent here\b|"
                            r"\b(?:check|visit) (?:my|our) (?:channel|page|profile|website)|\bsubscribe\b|\bfor (?:more|best) (?:plots|deals|options)\b", re.I)
# A short viewer ask under a property container ("Location?", "EMI?", "Kitne ka hai", "Number please"): one of the buyer words below, in a
# comment of at most SHORT_WORDS words that is a question (a "?", a Hinglish / polite ask word, or a bare 1-4 word ask). Statements and praise
# ("rates are increasing", "nice location", "price is too high") are not asks; broker / seller checks run before this in classify.
SHORT_WORDS = 15
SHORT_ASK = re.compile(r"\b(?:rates?|price|prices|cost|costs|location|loc|details?|detail|contact|emi|loan|sq\.?\s?f(?:ee)?t|sqft|size|number|no\.|"
                       r"kitne|kitna|kitni|kaha|kahan|interested|available|address|map|(?:pls|plz|please)\s+dm|dm\s+(?:details|price|rate|number))\b", re.I)
ASK_WORD = re.compile(r"\?|\b(?:kya|kitna|kitne|kitni|kaha|kahan|kab|kaise|batao|bataiye|bata|bhejo|bhej|please|pls|plz|chahiye|milega|milegi|"
                      r"send|share|dm|what|where|how much|how|which|any|total)\b", re.I)
STATEMENT = re.compile(r"\b(?:is|are|was|were|has|have|will|going|getting|too|very|so)\b|\b(?:nice|good|great|best|prime|excellent|awesome|superb|"
                       r"beautiful|amazing|perfect|fair|cheap|costly|expensive|high|low)\b", re.I)
PHONE_IN_TEXT = re.compile(r"(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}")

def short_ask(t):
    """True when a short comment is a buyer question (see SHORT_ASK). A comment that carries a phone number is never a short ask: that is a
    seller sharing a number."""
    n = len(t.split())
    if not t or n > SHORT_WORDS or PHONE_IN_TEXT.search(t) or not SHORT_ASK.search(t): return False
    if STATEMENT.search(t) and "?" not in t: return False
    return bool(ASK_WORD.search(t)) or n <= 4

CONTACT_ASK = re.compile(r"\b(?:call|ring|contact|whats\s?app|message|msg)\s+(?:me|karo|kijiye|kro|on)\b|\bmy (?:number|no\.?|whatsapp|email)\b|\bmera (?:number|no)\b", re.I)
