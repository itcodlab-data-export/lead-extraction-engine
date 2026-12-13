"""Country detection from the campaign's target_locations -> search-engine locale parameters and a domain country gate.
Nothing is hard-coded per client: the country is read from the ICP's own locations, so a US, UK or UAE client gets its own locale."""
import re

LOCALES = {  # cc -> (Bing params, DuckDuckGo kl, country-code TLD)
    "IN": ("cc=IN&mkt=en-IN&setlang=en", "in-en", "in"), "US": ("cc=US&mkt=en-US&setlang=en", "us-en", "us"),
    "GB": ("cc=GB&mkt=en-GB&setlang=en-GB", "uk-en", "uk"), "AE": ("cc=AE&mkt=en-AE&setlang=en", "xa-en", "ae")}
HINTS = (("IN", r"india|mumbai|delhi|ncr|bengaluru|bangalore|pune|hyderabad|nagpur|ahmedabad|chennai|kolkata|jaipur|surat|lucknow|indore|noida|gurgaon|gurugram|maharashtra|gujarat|karnataka|telangana|tamil nadu|kerala|rajasthan|madhya pradesh|uttar pradesh|west bengal|haryana|chhattisgarh|andhra pradesh"),
         ("AE", r"uae|emirates|dubai|abu dhabi|sharjah"), ("GB", r"\buk\b|united kingdom|england|london|manchester|scotland"),
         ("US", r"\busa?\b|united states|new york|california|texas|florida|chicago"))
FREE_TLDS = {"io", "co", "ai", "me", "tv"}   # ccTLDs used worldwide by ordinary businesses

def country(icp):
    text = " ".join(str(x) for x in (icp.get("target_locations") or [])).lower()
    for cc, pat in HINTS:
        if re.search(pat, text): return cc
    return None

GL = {"IN": "in", "US": "us", "GB": "gb", "AE": "ae"}
US_ZIP = re.compile(r"\b[A-Z]{2}\s\d{5}(?:-\d{4})?\b")      # "Austin, TX 78701"
IN_MARK = re.compile(r"\+91|\b91[\s\-]?[6-9]\d{4}[\s\-]?\d{5}\b|\bindia\b|\b[1-8]\d{5}\b", re.I)

def gl(cc): return GL.get(cc, "")

def proof(cc, domain, text, phone=""):
    """Hard target-country proof (first-party text / place metadata / domain / phone). No target country -> True.
    India: .in domain, +91 or valid Indian mobile, Indian city/state/country word or 6-digit PIN. US ZIP lines reject non-US targets."""
    if cc not in LOCALES: return True
    if not domain_ok(domain, cc): return False
    tld = domain.rsplit(".", 1)[-1]
    if cc != "US" and US_ZIP.search(text or "") and tld != LOCALES[cc][2]: return False
    pat = next(p for c, p in HINTS if c == cc)
    return tld == LOCALES[cc][2] or bool(re.search(pat, (text or "").lower())) or (cc == "IN" and bool(phone.startswith("+91") or IN_MARK.search(text or "")))

def bing_params(cc): return LOCALES[cc][0] if cc in LOCALES else ""
def ddg_kl(cc): return LOCALES[cc][1] if cc in LOCALES else ""

def domain_ok(domain, cc):
    """False for sites that cannot belong to a business in the target country (.edu/.gov/.mil, other countries' ccTLDs)."""
    if cc not in LOCALES: return True
    tld = domain.rsplit(".", 1)[-1]
    if tld in ("edu", "gov", "mil") and cc != "US": return False
    if domain.endswith((".gov.in", ".nic.in", ".ac.in", ".edu.in")): return False
    return not (len(tld) == 2 and tld != LOCALES[cc][2] and tld not in FREE_TLDS)
