"""
Kirana Hinglish & Phonetic Normalizer for General Trade Voice Ordering.

Solves 3 core problems in Indian FMCG voice recognition:
1. Phonetic ASR errors on Marico brand/product names (e.g. "Parashoot" -> "Parachute",
   "Safola" -> "Saffola", "Leavon" -> "Livon", "Neehar" -> "Nihar").
2. Hindi/Regional number & colloquial unit conversion (e.g. "do darjan" -> 24 pieces,
   "aadha darjan" -> 6 pieces, "ek darjan" -> 12 pieces) vs ambiguous container units
   ("peti", "box", "carton", "case") that require explicit unit clarification (CS07).
3. Ambiguous relative quantities ("thoda zyada", "a few more", "kuch pieces") that
   must trigger clarification rather than guessing (CS11).
"""

import re
from typing import Dict, Any, Optional, Tuple


# 1. Phonetic Brand & Product Replacements (handles English + Devanagari + Hinglish ASR variations)
PHONETIC_REPLACEMENTS = [
    (r"\bparashoot\b|\bparasoot\b|\bparachut\b|\bपैराशूट\b", "Parachute"),
    (r"\bsafola\b|\bsaffolla\b|\bsaphola\b|\bसफोला\b", "Saffola"),
    (r"\bleavon\b|\bleave\s*on\b|\bliv\s*on\b|\bलिवॉन\b|\bलिवोन\b", "Livon"),
    (r"\bsetwet\b|\bset\s*wait\b|\bसेट\s*वेट\b", "Set Wet"),
    (r"\bneehar\b|\bnihaar\b|\bनिहार\b", "Nihar"),
    (r"\bjasmine\b|\bjasmin\b|\bचमेली\b|\bजैस्मिन\b", "Jasmine"),
    (r"\baloevera\b|\baloe\s*vera\b|\balo\s*vera\b|\bएलोवेरा\b", "Aloe Vera"),
    (r"\bmasala\s*oats?\b|\bमसाला\s*ओट्स\b", "Masala Oats"),
    (r"\boats?\b|\bओट्स\b", "Oats"),
    (r"\bpeanut\s*butter\b|\bपीनट\s*बटर\b", "Peanut Butter"),
    (r"\bhoney\b|\bशहद\b|\bहनी\b", "Honey"),
    (r"\bhair\s*cream\b|\bहेयर\s*क्रीम\b", "Hair Cream"),
    (r"\bhair\s*gel\b|\bहेयर\s*जेल\b", "Hair Gel"),
    (r"\bdeo\b|\bdeodorant\b|\bडियो\b", "Deodorant"),
    (r"\bserum\b|\bसीरम\b", "Serum"),
]

# 2. Hindi & Colloquial Number Word Dictionary
HINDI_NUMBER_WORDS = {
    "ek": 1, "एक": 1, "one": 1,
    "do": 2, "दो": 2, "two": 2,
    "teen": 3, "तीन": 3, "three": 3,
    "chaar": 4, "char": 4, "चार": 4, "four": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "five": 5,
    "chhah": 6, "chhe": 6, "che": 6, "छह": 6, "six": 6,
    "saat": 7, "सात": 7, "seven": 7,
    "aath": 8, "आठ": 8, "eight": 8,
    "nau": 9, "नौ": 9, "nine": 9,
    "das": 10, "दस": 10, "ten": 10,
    "gyarah": 11, "ग्यारह": 11, "eleven": 11,
    "barah": 12, "बारह": 12, "twelve": 12,
    "pandrah": 15, "पंद्रह": 15, "fifteen": 15,
    "bees": 20, "बीस": 20, "twenty": 20,
    "pachchees": 25, "pachees": 25, "पच्चीस": 25, "twenty five": 25,
    "tees": 30, "तीस": 30, "thirty": 30,
    "pachas": 50, "पचास": 50, "fifty": 50,
}

# 3. Unspecified Container Units (CS07: Product_Master has no box/carton/peti conversion!)
UNSPECIFIED_CONTAINER_UNITS = {
    "box", "boxes", "peti", "पेटी", "बॉक्स", "carton", "cartons", "कार्टन", "case", "cases", "bori"
}

# 4. Vague / Ambiguous Quantity Phrases (CS11: Must ask clarification, never guess!)
AMBIGUOUS_QUANTITY_PATTERNS = [
    r"\ba\s*few\s*more\b",
    r"\bsome\s*more\b",
    r"\bthoda\s*zyada\b",
    r"\bthode\s*aur\b",
    r"\bkuch\s*pieces?\b",
    r"\bpichh?li\s*baar\s*se\s*thoda\b",
    r"\bथोड़ा\s*ज्यादा\b",
    r"\bकुछ\s*पीस\b",
    r"\ba\s*couple\s*more\b",
]


def normalize_utterance(text: str) -> Dict[str, Any]:
    """
    Normalizes an incoming retailer speech transcript:
      - Fixes phonetic brand/product transcriptions
      - Detects colloquial dozen ('darjan') quantities and converts to pieces
      - Flags unspecified container units ('box', 'peti', 'carton') for CS07
      - Flags vague quantity phrases ('a few more', 'thoda zyada') for CS11
    """
    if not text:
        return {
            "raw_text": "",
            "normalized_text": "",
            "has_unconvertible_box_unit": False,
            "has_ambiguous_quantity": False,
            "detected_box_unit": None,
            "darjan_conversions": [],
        }

    norm = text.strip()
    for pattern, repl in PHONETIC_REPLACEMENTS:
        norm = re.sub(pattern, repl, norm, flags=re.IGNORECASE)

    # Convert "aadha darjan" / "half dozen" -> "6 pieces"
    darjan_conversions = []
    half_dozen_pat = re.compile(r"\b(aadha|adha|half|आधा)\s*(darjan|dozen|दर्जन)\b", re.IGNORECASE)
    if half_dozen_pat.search(norm):
        norm = half_dozen_pat.sub("6 pieces", norm)
        darjan_conversions.append("aadha darjan -> 6 pieces")

    # Convert "<number/word> darjan/dozen" -> "<N*12> pieces"
    def _replace_darjan(match: re.Match) -> str:
        num_token = match.group(1).strip().lower()
        if num_token.isdigit():
            count = int(num_token)
        else:
            count = HINDI_NUMBER_WORDS.get(num_token, 1)
        pieces = count * 12
        darjan_conversions.append(f"{match.group(0)} -> {pieces} pieces")
        return f"{pieces} pieces"

    num_words_alt = "|".join(re.escape(k) for k in HINDI_NUMBER_WORDS.keys())
    darjan_pat = re.compile(
        rf"\b(\d+|{num_words_alt})\s*(darjan|dozen|दर्जन)\b",
        re.IGNORECASE,
    )
    norm = darjan_pat.sub(_replace_darjan, norm)

    # Check for unspecified container units (box / peti / carton) -> CS07
    lower_tokens = set(re.findall(r"[\w\u0900-\u097F]+", norm.lower()))
    matched_containers = lower_tokens.intersection(UNSPECIFIED_CONTAINER_UNITS)
    has_box_unit = len(matched_containers) > 0
    detected_box = sorted(matched_containers)[0] if has_box_unit else None

    # Check for vague quantity expressions -> CS11
    has_ambiguous_qty = any(
        re.search(pat, norm, flags=re.IGNORECASE) for pat in AMBIGUOUS_QUANTITY_PATTERNS
    )

    return {
        "raw_text": text,
        "normalized_text": norm,
        "has_unconvertible_box_unit": has_box_unit,
        "detected_box_unit": detected_box,
        "has_ambiguous_quantity": has_ambiguous_qty,
        "darjan_conversions": darjan_conversions,
    }


def validate_spoken_unit(unit_spoken: Optional[str]) -> Tuple[bool, str]:
    """
    Validates whether a spoken unit can be mapped deterministically to sellable units.
    Returns (is_valid, message_or_normalized_unit).
    """
    if not unit_spoken:
        return True, "unit"
    u = unit_spoken.strip().lower()
    if any(b in u for b in UNSPECIFIED_CONTAINER_UNITS):
        return (
            False,
            f"UNIT_CLARIFICATION_REQUIRED (CS07): Retailer asked for '{unit_spoken}', "
            "but box/carton/peti-to-piece conversion is not defined in Product_Master. "
            "Do NOT guess a conversion; politely ask the retailer how many individual pieces or packs they need.",
        )
    return True, u
