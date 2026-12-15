"""Devanagari Hindi -> Hinglish / English gloss (pure). Buyers in India often write in Devanagari ("प्लॉट का रेट क्या है?"); the connector's
lexicon is Latin-script Hinglish / English, so known Hindi words and Devanagari digits are rewritten to the words it already reads. Unknown
Devanagari words are left as they are. Latin text passes through unchanged."""
import re

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# Longest phrases first (the table is sorted by length below), so "मुझसे संपर्क करें" wins over "संपर्क करें".
WORDS = {
    # buyer asks
    "खरीदना चाहता": "want to buy", "खरीदना चाहती": "want to buy", "खरीदना चाहते": "want to buy", "खरीदना है": "want to buy",
    "ख़रीदना है": "want to buy", "लेना चाहता": "want to buy", "लेना चाहते": "want to buy", "लेना है": "lena hai want to buy",
    "बुक करना है": "ready to book", "खरीदना": "kharidna", "चाहिए": "chahiye", "कितने का": "kitne ka", "कितने में": "kitne me",
    "कितना": "kitna", "कितनी": "kitni", "रेट": "rate", "कीमत": "price", "क़ीमत": "price", "दाम": "price", "भाव": "rate",
    "क्या": "kya", "है": "hai", "हैं": "hai", "कहाँ": "kahan", "कहां": "kahan", "कहा": "kaha", "कब": "kab", "कैसे": "kaise",
    "बताइए": "batao", "बताइये": "batao", "बताओ": "batao", "बताएं": "batao", "बताये": "batao", "बता": "bata", "भेजिए": "bhejo",
    "भेजो": "bhejo", "भेजें": "bhejo", "जानकारी": "details", "डिटेल्स": "details", "डिटेल": "details", "नंबर": "number",
    "मुझसे संपर्क करें": "contact me", "मुझे कॉल करें": "call me", "कॉल करें": "call me", "व्हाट्सएप करें": "whatsapp me",
    "बजट": "budget", "मेरा बजट": "my budget", "लाख": " lakh", "करोड़": " crore", "लोकेशन": "location", "साइट विज़िट": "site visit",
    "साइट विजिट": "site visit", "विज़िट": "visit", "विजिट": "visit", "देखने आना": "site visit", "लोन": "loan", "होम लोन": "home loan",
    "ईएमआई": "emi", "किश्त": "emi", "बैंक": "bank", "रजिस्ट्री": "registry", "पज़ेशन": "possession", "कब्ज़ा": "possession",
    "अप्रूव्ड": "approved", "मंज़ूर": "approved", "इंटरेस्टेड": "interested", "रुचि है": "interested", "सुझाव": "suggest",
    "सलाह": "advice", "बेहतर": "better", "तुलना": "compare", "या": "or", "मुझे": "mujhe", "हमें": "hume", "हमको": "humko",
    "मैं": "i", "हम": "we", "मेरा": "my", "मेरी": "my", "हमारा बजट": "our budget", "प्लॉट": "plot", "प्लाट": "plot",
    "फ्लैट": "flat", "फ़्लैट": "flat", "ज़मीन": "land", "जमीन": "land", "मकान": "house", "घर": "house", "बंगला": "villa",
    "दुकान": "shop", "मिलेगा": "milega", "मिलेगी": "milegi", "का": "ka", "के": "ke", "की": "ki", "को": "ko", "स्क्वायर फीट": "sqft", "वर्ग फुट": "sqft", "पास": "near", "में": "in",
    # seller / broker wording (so the existing seller and broker checks still fire)
    "उपलब्ध": "available", "बुकिंग शुरू": "bookings open", "बुकिंग चालू": "bookings open", "बुकिंग": "booking",
    "संपर्क करें": "contact us", "आज ही कॉल करें": "call now", "ऑफर": "offer", "बिक्री के लिए": "for sale", "बेचना है": "for sale",
    "हमारे पास": "we have", "हमारा प्रोजेक्ट": "our project", "हमारे प्रोजेक्ट": "our project", "ब्रोकर": "broker", "एजेंट": "agent",
    "सब्सक्राइब": "subscribe", "चैनल": "channel",
    # places buyers name in Devanagari (more can be added; a comment without one still inherits its video / thread's place)
    "नागपुर": "nagpur", "बेसा": "besa", "मिहान": "mihan", "हिंगणा": "hingna", "वर्धा रोड": "wardha road", "पुणे": "pune",
    "मुंबई": "mumbai", "नाशिक": "nashik", "औरंगाबाद": "aurangabad", "ठाणे": "thane", "नवी मुंबई": "navi mumbai", "दिल्ली": "delhi",
    "नोएडा": "noida", "गुड़गांव": "gurgaon", "गुरुग्राम": "gurugram", "जयपुर": "jaipur", "इंदौर": "indore", "भोपाल": "bhopal",
    "लखनऊ": "lucknow", "पटना": "patna", "अहमदाबाद": "ahmedabad", "रायपुर": "raipur", "हैदराबाद": "hyderabad", "बेंगलुरु": "bengaluru",
}
_TABLE = sorted(WORDS.items(), key=lambda kv: -len(kv[0]))
_PATTERN = re.compile(r"(?<![\u0900-\u097F])(?:" + "|".join(re.escape(k) for k, _ in _TABLE) + r")(?![\u0900-\u097F])")   # whole words only
_MAP = dict(_TABLE)

def has_devanagari(text):
    return bool(DEVANAGARI.search(text or ""))

def gloss(text):
    """`text` with known Devanagari words replaced by their Hinglish / English gloss and Devanagari digits by 0-9. Latin text is unchanged."""
    t = str(text or "")
    if not has_devanagari(t): return t
    t = _PATTERN.sub(lambda m: f" {_MAP[m.group(0)].strip()} ", t.translate(DIGITS))
    t = re.sub(r"(\d)\s+(lakh|crore)\b", r"\1 \2", t)
    return " ".join(t.replace(" ?", "?").replace(" ।", ".").replace("।", ".").split())
