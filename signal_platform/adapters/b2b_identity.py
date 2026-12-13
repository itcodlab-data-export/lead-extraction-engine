"""Who the company IS (pure functions, no I/O). Run 14 accepted portals, brokers, tender/job boards, agencies, media, franchise
directories and government bodies because a buyer-segment word appeared somewhere on their pages. Here the segment must describe the
company itself (title, name, domain, meta description and the opening of its homepage), and intermediaries are recognised from their
own wording. Every rule is a generic text pattern; there are no site lists."""
import re

HEAD = 600                                                         # opening characters of the homepage body that describe the company

_SEP = r"(?:\s*(?:,|/|&|and)\s*|\s+)"
KINDS = (                                                          # (kind, pattern, zone): zone "head" = identity + opening body, "id" = identity only
    ("portal", rf"\bbuy{_SEP}(?:sell|rent)\b|\b(?:rent|sell){_SEP}buy\b|post (?:your )?(?:free )?(?:property|ad)\b|property portal|"
               r"real ?estate (?:portal|marketplace|agents?|brokers?|consultants?|advisors?)|property (?:dealers?|consultants?|brokers?|advisors?|exchange|search)|"
               r"\brealtors?\b|\bbrokers?\b|\bbrokerage\b|\d[\d,]*\+\s*(?:new |verified |upcoming )?(?:launch )?(?:projects|properties|listings|builders)|"
               r"(?:top|all|leading) builders (?:in|of)\b|compare (?:projects|properties|builders)|"
               r"(?:new launch|upcoming|new) projects in [a-z ]{3,30}(?:,|&| and )\s*[a-z]", "head"),   # one page listing many cities' projects
    ("tender", r"\be-?tenders?\b|tender (?:notices?|alerts?|search|information|portal|documents?|results?)|(?:latest|government|online|all) tenders\b|"
               r"bid (?:alerts?|documents?)|project (?:leads|intelligence|tracker)|tenders? (?:in|from) (?:india|all)", "head"),
    ("jobs", r"job (?:portal|search|seekers?|alerts?|openings in|vacancies in)|\bjobs in \w+|find (?:your )?(?:dream )?jobs?\b|apply (?:for|to) jobs|"
             r"post (?:a )?jobs?\b|recruitment (?:agency|firm|services|consultan\w+)|placement (?:agency|consultan\w+|services)|"
             r"staffing (?:agency|services|solutions|company)|hire (?:top )?(?:talent|candidates)|manpower (?:consultan\w+|agency|services)", "head"),
    ("agency", r"digital marketing|\bseo (?:services|agency|company|experts?)\b|web(?:site)? (?:design(?:ing)?|development) (?:company|agency|services)|"
               r"\bweb developers?\b|app development (?:company|agency|services)|software (?:development )?company|"
               r"lead generation (?:company|agency|services)|advertising agency|\bad agency\b|branding agency|it (?:services|solutions) company", "head"),
    ("media", r"\bmagazine\b|news (?:portal|website)|latest (?:industry )?news|breaking news|\be-?paper\b|business news|"
              r"\b[a-z]{3,}media\b|\bmedia (?:house|group|network|kit)\b|advertise with us|readership", "id"),
    ("franchise_directory", r"franchise (?:directory|consult\w+|portal|expo|marketplace)|franchises? for sale|franchise business opportunities|"
                            r"(?:\d+\+?|top|best|list of) franchises\b|business opportunit\w+", "id"),
    ("government", r"government of [a-z ]{3,30}(?:undertaking|enterprise|joint venture|company)|(?:govt|government)\.? undertaking|"
                   r"public sector (?:undertaking|enterprise|bank)|\bpsu\b|airports? authority|metro rail corporation|municipal corporation", "id"),
)
_RX = tuple((k, re.compile(p, re.I), z) for k, p, z in KINDS)
GOV_TLD = (".gov.in", ".nic.in", ".gov", ".bank.in", ".mil", ".mil.in")

def zones(title, name, domain, text, body):
    ident = " ".join((title or "", name or "", re.sub(r"[.\-]", " ", domain or ""), text or ""))
    return ident, ident + " " + (body or "")[:HEAD]

def intermediary(title, name, domain, text, body=""):
    """Kind of intermediary the company is ('portal', 'tender', 'jobs', 'agency', 'media', 'franchise_directory', 'government') or ''."""
    if (domain or "").lower().endswith(GOV_TLD): return "government"
    ident, head = zones(title, name, domain, text, body)
    for kind, rx, zone in _RX:
        if rx.search(ident if zone == "id" else head): return kind
    return ""

def fit(icp, title, name, domain, text, body=""):
    """Buyer-segment points (0-30) earned from the company's own identity only (not from anywhere on the page)."""
    from signal_platform.adapters import b2b_intent as intent
    return intent.segment_fit(icp, zones(title, name, domain, text, body)[1])[0]
