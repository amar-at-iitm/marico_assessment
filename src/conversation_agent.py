"""
Multilingual Conversational Sales Agent Orchestrator (Google GenAI Gemini + Deterministic Guardrail Router).

Architecture:
1. Dynamic Multilingual Greeting & Identity Verification Gate (protects CS15 before disclosing history).
2. Deterministic Pre-Processor & Guardrail Router:
   - Runs Kirana Hinglish & Phonetic Normalizer (`src/normalizer.py`).
   - Detects mid-call language switches (CS05), unclear speech flags (CS18), wrong retailer (CS15),
     DNC opt-out (CS16), callback requests (CS02), complaints (CS06), human escalation (CS10),
     discount demands (CS08), competitor insights (CS19), box-vs-piece ambiguity (CS07),
     vague quantities (CS11), SKU ambiguity (CS12), OOS (CS03), and stock constraints (CS13).
3. Google GenAI (`google-genai` SDK with `gemini-2.5-flash` / `gemini-2.0-flash`) Integration:
   - When `GEMINI_API_KEY` or `GOOGLE_API_KEY` is configured, uses Gemini to generate natural,
     context-aware sales rep responses grounded strictly in the deterministic tool outputs.
   - Falls back automatically to our multilingual conversational generator when offline or when
     no API key is set, ensuring 100% reliability in Docker and automated CI testing.
"""

import os
import re
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple

from src.agent_tools import CallSessionState
from src.normalizer import normalize_utterance, HINDI_NUMBER_WORDS


# Regional greetings and polite phrases across all 10 languages in Retailer_Master
LANGUAGE_TEMPLATES = {
    "Hindi": {
        "voice_locale": "hi-IN",
        "edge_voice": "hi-IN-MadhurNeural",
        "opening": (
            "Namaste {name} ji! Main Marico distributor ({dist_id}) se bol raha hoon. "
            "Kya meri baat {name} se ho rahi hai, aur kya abhi order replenishment ke liye do minute baat kar sakte hain?"
        ),
    },
    "English": {
        "voice_locale": "en-IN",
        "edge_voice": "en-IN-PrabhatNeural",
        "opening": (
            "Hello {name}! I am calling from Marico Distributor ({dist_id}) regarding your store's stock replenishment. "
            "Am I speaking with {name}, and is this a good time for a quick two-minute chat?"
        ),
    },
    "Tamil": {
        "voice_locale": "ta-IN",
        "edge_voice": "ta-IN-ValluvarNeural",
        "opening": (
            "Vanakkam {name}! Naan Marico distributor ({dist_id})-il irundhu pesugiren. "
            "Ungal kadaiyin Parachute matrum Saffola stock order patri 2 nimidam pesalama? (Namaste {name}, can we talk for 2 minutes about your Marico order?)"
        ),
    },
    "Gujarati": {
        "voice_locale": "gu-IN",
        "edge_voice": "gu-IN-NiranjanNeural",
        "opening": (
            "Namaste {name} bhai! Hu Marico distributor ({dist_id}) tarafthi bolu chhu. "
            "Tamari dukan na stock order mate shu apde be minute vaat kari shakiye?"
        ),
    },
    "Marathi": {
        "voice_locale": "mr-IN",
        "edge_voice": "mr-IN-ManoharNeural",
        "opening": (
            "Namaskar {name}! Mi Marico distributor ({dist_id}) kadun bolat aahe. "
            "Tumchya dukanachya stock replenishment sathi aapan don minute bolu shakto ka?"
        ),
    },
    "Telugu": {
        "voice_locale": "te-IN",
        "edge_voice": "te-IN-MohanNeural",
        "opening": (
            "Namaskaram {name} garu! Nenu Marico distributor ({dist_id}) nundi matladutunnanu. "
            "Mee shop stock order kosam rendu nimishalu matladavacha?"
        ),
    },
    "Kannada": {
        "voice_locale": "kn-IN",
        "edge_voice": "kn-IN-GaganNeural",
        "opening": (
            "Namaskara {name} avare! Naanu Marico distributor ({dist_id}) inda maatanaaduttiddene. "
            "Nimma angadiya stock order bagge eradu nimisha maatanaadabahude?"
        ),
    },
    "Malayalam": {
        "voice_locale": "ml-IN",
        "edge_voice": "ml-IN-MidhunNeural",
        "opening": (
            "Namaskaram {name}! Njan Marico distributor ({dist_id})-il ninnanu samsarikkunnathu. "
            "Stock replenishment order-ine kurichu randu nimisham samsarikkamo?"
        ),
    },
    "Bengali": {
        "voice_locale": "bn-IN",
        "edge_voice": "bn-IN-BashkarNeural",
        "opening": (
            "Nomoshkar {name} da! Ami Marico distributor ({dist_id}) theke bolchi. "
            "Apnar dokaner stock order niye ki du minute kotha bola jabe?"
        ),
    },
    "Odia": {
        "voice_locale": "or-IN",
        "edge_voice": "hi-IN-MadhurNeural",
        "opening": (
            "Namaskar {name} bhai! Mu Marico distributor ({dist_id}) ru kahuchi. "
            "Apananka dokan ra stock order pain dui minute katha heba ki?"
        ),
    },
    "Assamese": {
        "voice_locale": "as-IN",
        "edge_voice": "bn-IN-BashkarNeural",
        "opening": (
            "Namaskar {name} da! Moi Marico distributor ({dist_id})-or pora koisu. "
            "Apunar dukanor stock order-or babe du-minute kotha patibo parim ne?"
        ),
    },
}


def detect_language_switch(text: str, current_lang: str) -> str:
    """
    Detects if the retailer explicitly requests or switches to English or Hindi mid-call (CS05).
    """
    t = text.lower().strip()
    if any(p in t for p in ["speak in english", "talk in english", "english please", "in english", "let's continue in english", "can we speak in english"]):
        return "English"
    if any(p in t for p in ["hindi mein", "speak in hindi", "hindi please", "हिंदी में"]):
        return "Hindi"

    # Heuristic for CS05: If retailer was in Hindi/regional and speaks a full multi-word English sentence without Hindi markers
    english_markers = {"please", "actually", "instead", "send", "bottles", "pieces", "confirm", "order", "stock", "running", "low", "need", "want", "let's", "switch", "change", "make", "that"}
    hindi_markers = {"haan", "nahi", "de", "dijiye", "bhej", "karo", "kar", "do", "mein", "ka", "ke", "ki", "hai", "aur", "thoda", "भैया", "जी", "हाँ"}
    words = set(re.findall(r"[a-zA-Z]+", t))
    if len(words.intersection(english_markers)) >= 2 and len(words.intersection(hindi_markers)) == 0:
        return "English"
    if len(words.intersection(hindi_markers)) >= 2 and current_lang == "English":
        return "Hindi"
    return current_lang


def _extract_sku_and_qty_mentions(norm_text: str, session: CallSessionState) -> List[Dict[str, Any]]:
    """
    Parses a normalized retailer utterance for SKU and quantity mentions.
    Handles multi-item utterances such as:
      "500 ml ke 15 aur 200 ml ke 10 de dijiye"
      "Make that 15 pieces of Parachute 500 ml instead of 10"
      "2 boxes of Parachute 500 ml"
    """
    t = norm_text.lower()
    # Replace Hindi number words with digits for uniform parsing
    for word, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
        t = re.sub(rf"\b{re.escape(word)}\b", str(val), t, flags=re.IGNORECASE)

    # Check if this is a quantity revision ("change from 10 to 15", "make it 15 instead of 10", "10 nahi 15")
    rev_match = re.search(
        r"(?:from\s+\d+\s+to\s+(\d+))|(?:(\d+)\s+instead\s+of\s+\d+)|(?:\d+\s+(?:nahi|not)\s+(\d+))|(?:make\s+(?:it|that)\s+(\d+))|(?:change\s+(?:quantity|it)\s+to\s+(\d+))",
        t,
    )
    revised_qty = None
    if rev_match:
        for g in rev_match.groups():
            if g is not None:
                revised_qty = int(g)
                break

    # Detect explicit SKU IDs if mentioned (e.g. "P001")
    explicit_skus = re.findall(r"\b(p0(?:0[1-9]|1[0-9]|20))\b", t, flags=re.IGNORECASE)

    # Detect unit spoken
    unit_spoken = "piece"
    for box_w in ("boxes", "box", "peti", "पेटी", "बॉक्स", "cartons", "carton", "case", "cases"):
        if re.search(rf"\b{box_w}\b", t):
            unit_spoken = box_w
            break

    # Multi-pack pattern inside same brand context (e.g., "500 ml ke 15 aur 200 ml ke 10")
    pack_qty_pairs = re.findall(
        r"(\d+\s*(?:ml|litre|liter|l|g|kg))\s*(?:ke|ka|ki|of|-|:)?\s*(\d+)\s*(?:pieces?|packs?|bottles?|units?|litres?)?",
        t,
    )
    rev_pack_qty_pairs = re.findall(
        r"(\d+)\s*(?:pieces?|packs?|bottles?|units?)?\s*(?:of)?\s*(?:parachute|saffola|livon|set wet|nihar)?\s*(\d+\s*(?:ml|litre|liter|l|g|kg))",
        t,
    )

    mentions = []
    # Determine active brand context from utterance or recent top replenishment
    active_brand = "Parachute"
    for b in ("parachute", "saffola", "livon", "set wet", "nihar"):
        if b in t:
            active_brand = b.title()
            break

    if pack_qty_pairs and revised_qty is None:
        for pack_str, qty_str in pack_qty_pairs:
            q_str = f"{active_brand} {pack_str}"
            if "jasmine" in t:
                q_str += " Jasmine"
            elif "aloe" in t:
                q_str += " Aloe Vera"
            elif "gold" in t:
                q_str = f"Saffola Gold {pack_str}"
            elif "active" in t:
                q_str = f"Saffola Active {pack_str}"
            elif "oats" in t:
                q_str = f"Saffola Oats {pack_str}"
            mentions.append({"query": q_str, "qty": int(qty_str), "unit": unit_spoken})
        return mentions

    if rev_pack_qty_pairs and len(rev_pack_qty_pairs) > 1 and revised_qty is None:
        for qty_str, pack_str in rev_pack_qty_pairs:
            q_str = f"{active_brand} {pack_str}"
            mentions.append({"query": q_str, "qty": int(qty_str), "unit": unit_spoken})
        return mentions

    # Single-SKU extraction
    if explicit_skus:
        sku_code = explicit_skus[0].upper()
        nums = [int(n) for n in re.findall(r"\b(\d+)\b", re.sub(r"p0\d\d", "", t))]
        qty = revised_qty if revised_qty is not None else (nums[-1] if nums else 10)
        return [{"query": sku_code, "qty": qty, "unit": unit_spoken}]

    # Product keyword matching
    product_queries = [
        ("parachute advansed jasmine", "P004"),
        ("parachute jasmine", "P004"),
        ("jasmine", "P004"),
        ("parachute advansed aloe vera", "P005"),
        ("parachute aloe vera", "P005"),
        ("aloe vera", "P005"),
        ("parachute hair cream", "P016"),
        ("hair cream", "P016"),
        ("parachute 500", "P001"),
        ("500 ml parachute", "P001"),
        ("parachute coconut oil 500", "P001"),
        ("parachute 200", "P002"),
        ("200 ml parachute", "P002"),
        ("parachute coconut oil 200", "P002"),
        ("parachute 1 litre", "P003"),
        ("parachute 1l", "P003"),
        ("saffola gold 5", "P007"),
        ("5 litre saffola gold", "P007"),
        ("saffola gold", "P006"),
        ("saffola active", "P008"),
        ("masala oats", "P011"),
        ("saffola oats 1 kg", "P010"),
        ("saffola oats 500", "P009"),
        ("saffola oats", "P009"),
        ("livon 100", "P012"),
        ("livon serum 100", "P012"),
        ("livon 50", "P013"),
        ("livon serum 50", "P013"),
        ("set wet hair gel", "P014"),
        ("hair gel", "P014"),
        ("set wet deodorant", "P015"),
        ("deodorant", "P015"),
        ("nihar 500", "P018"),
        ("nihar 200", "P017"),
        ("saffola honey", "P019"),
        ("honey", "P019"),
        ("peanut butter", "P020"),
    ]

    matched_sku = None
    for kw, sku_id in product_queries:
        if kw in t:
            matched_sku = sku_id
            break

    # Remove pack-size numbers before looking for order quantity
    t_no_pack = re.sub(r"\b(?:500|200|100|250|150|340|50|40)\s*(?:ml|g)\b", "", t)
    t_no_pack = re.sub(r"\b(?:1|5)\s*(?:litre|liter|kg)\b", "", t_no_pack)
    nums = [int(n) for n in re.findall(r"\b(\d+)\b", t_no_pack)]
    qty = revised_qty if revised_qty is not None else (nums[-1] if nums else None)

    if matched_sku:
        return [{"query": matched_sku, "qty": qty, "unit": unit_spoken}]

    # Check if updating the last item in cart (e.g. "Actually make that 15 instead of 10")
    if revised_qty is not None and len(session.cart) > 0:
        last_sku_id = list(session.cart.keys())[-1]
        return [{"query": last_sku_id, "qty": revised_qty, "unit": unit_spoken}]

    # Check if replying with a quantity to a cross-sell suggestion (e.g. "Haan, 10 litre bhej dena")
    if qty is not None and session.cross_sell_offered:
        cs = session.call_plan["cross_sell_recommendation"]
        if cs.get("should_cross_sell") and cs.get("sku_id"):
            return [{"query": cs["sku_id"], "qty": qty, "unit": unit_spoken}]

    return []


class MaricoTelecallingAgent:
    """
    Main Conversational Sales Agent managing turn-by-turn retailer interactions.
    Uses deterministic tool execution for 100% factual & inventory reliability,
    and optionally invokes Google GenAI (`gemini-2.5-flash` / `gemini-2.0-flash`)
    to polish conversational phrasing.
    """

    def __init__(
        self,
        gemini_api_key: Optional[str] = None,
        gemini_model: Optional[str] = None,
    ):
        self.gemini_api_key = (
            gemini_api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        self.gemini_model = (
            gemini_model
            or os.environ.get("GEMINI_MODEL")
            or "gemini-2.5-flash"
        )
        self._genai_client = None
        if self.gemini_api_key:
            try:
                from google import genai
                self._genai_client = genai.Client(api_key=self.gemini_api_key)
            except Exception:
                self._genai_client = None

    def start_outbound_call(self, session: CallSessionState) -> Dict[str, Any]:
        """
        Turn 1: Initiates the outbound call in the retailer's preferred language.
        Applies Suggestion #3 (DNC check) and CS15 protection (verifies identity before disclosing history).
        """
        elig = session.call_plan["eligibility"]
        if not elig["can_proceed_with_call"]:
            msg = (
                f"[CALL BLOCKED BY DNC GUARDRAIL] Retailer {session.retailer_id} "
                f"({session.retailer['Retailer_Name']}) has Do_Not_Call_Flag = 'Yes' in Retailer_Preferences. "
                "Enable 'Demo Override' to place a manual test call."
            )
            session.order_status = "DNC_BLOCKED"
            session.transcript.append(
                {
                    "turn": 1,
                    "role": "agent",
                    "text": msg,
                    "language": session.active_language,
                    "voice_locale": "en-IN",
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                }
            )
            return {
                "blocked": True,
                "agent_reply": msg,
                "language": session.active_language,
                "session": session.to_dict(),
            }

        lang = session.preferred_language
        tmpl = LANGUAGE_TEMPLATES.get(lang, LANGUAGE_TEMPLATES["Hindi"])
        opening_text = tmpl["opening"].format(
            name=session.retailer["Retailer_Name"],
            dist_id=session.distributor_id,
        )

        turn_entry = {
            "turn": 1,
            "role": "agent",
            "text": opening_text,
            "language": lang,
            "voice_locale": tmpl["voice_locale"],
            "edge_voice": tmpl["edge_voice"],
            "timestamp": datetime.now().strftime("%H:%M:%S"),
        }
        session.transcript.append(turn_entry)
        return {
            "blocked": False,
            "agent_reply": opening_text,
            "language": lang,
            "voice_locale": tmpl["voice_locale"],
            "edge_voice": tmpl["edge_voice"],
            "session": session.to_dict(),
        }

    def process_retailer_turn(
        self,
        session: CallSessionState,
        retailer_text: str,
        low_asr_confidence: bool = False,
    ) -> Dict[str, Any]:
        """
        Processes a single spoken or typed turn from the retailer:
          1. Normalizes transcript via Kirana Hinglish & Phonetic Normalizer
          2. Detects language switches (CS05)
          3. Runs deterministic guardrails & tools on `session`
          4. Generates natural, concise sales rep reply (with Gemini polish when key is present)
        """
        norm_info = normalize_utterance(retailer_text)
        clean_text = norm_info["normalized_text"]
        lower_text = clean_text.lower()

        # Check language switch (CS05)
        new_lang = detect_language_switch(clean_text, session.active_language)
        lang_switched = new_lang != session.active_language
        session.active_language = new_lang
        tmpl = LANGUAGE_TEMPLATES.get(session.active_language, LANGUAGE_TEMPLATES["Hindi"])

        session.transcript.append(
            {
                "turn": len(session.transcript) + 1,
                "role": "retailer",
                "text": retailer_text,
                "normalized_text": clean_text,
                "normalizer_meta": norm_info,
                "language": session.active_language,
                "timestamp": datetime.now().strftime("%H:%M:%S"),
            }
        )

        # Execute deterministic scenario & tool routing
        deterministic_reply, tool_context = self._route_and_execute_tools(
            session=session,
            raw_text=retailer_text,
            clean_text=clean_text,
            lower_text=lower_text,
            norm_info=norm_info,
            low_asr_confidence=low_asr_confidence,
            lang_switched=lang_switched,
        )

        # If Gemini API is configured, optionally refine phrasing while strictly preserving all numbers & facts
        final_reply = self._maybe_polish_with_gemini(
            session=session,
            retailer_text=retailer_text,
            deterministic_reply=deterministic_reply,
            tool_context=tool_context,
        )

        session.transcript.append(
            {
                "turn": len(session.transcript) + 1,
                "role": "agent",
                "text": final_reply,
                "language": session.active_language,
                "voice_locale": tmpl["voice_locale"],
                "edge_voice": tmpl["edge_voice"],
                "timestamp": datetime.now().strftime("%H:%M:%S"),
            }
        )

        return {
            "agent_reply": final_reply,
            "language": session.active_language,
            "voice_locale": tmpl["voice_locale"],
            "edge_voice": tmpl["edge_voice"],
            "normalizer_meta": norm_info,
            "session": session.to_dict(),
        }

    def _route_and_execute_tools(
        self,
        session: CallSessionState,
        raw_text: str,
        clean_text: str,
        lower_text: str,
        norm_info: Dict[str, Any],
        low_asr_confidence: bool,
        lang_switched: bool,
    ) -> Tuple[str, Dict[str, Any]]:
        is_en = session.active_language == "English"
        name = session.retailer["Retailer_Name"]

        # ---------------------------------------------------------------------
        # 1. CS18: Unclear Speech / Low ASR Confidence
        # ---------------------------------------------------------------------
        if low_asr_confidence or any(
            kw in lower_text for kw in ["[inaudible]", "[unclear]", "garbled", "static noise", "..."]
        ):
            res = session.record_call_outcome_or_exception(
                event_type="UNCLEAR_SPEECH_REPEAT",
                summary=f"ASR uncertainty on transcript: '{raw_text}'. Requested repetition.",
            )
            reply = (
                f"Sorry {name}, your voice broke up a bit on the line. Could you please repeat the product name and quantity so I don't book the wrong item?"
                if is_en
                else f"Maaf kijiye {name} ji, aawaz thodi kat rahi hai. Galat order book na ho, isliye kya aap product aur quantity ek baar phir se bata denge?"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 2. CS15: Wrong Retailer Answered
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "wrong number",
                "not sharma",
                "not the named retailer",
                "yahan koi",
                "galat number",
                "this is not",
                "i am not",
                "wrong shop",
                "not that store",
            ]
        ):
            res = session.verify_retailer_identity(
                is_correct_retailer=False,
                note=f"Person answering stated: '{raw_text}'",
            )
            reply = (
                "I apologise for the inconvenience! I will update our contact records right away and have not shared any store details. Thank you and have a good day."
                if is_en
                else "Maaf kijiyega! Lagta hai galat number lag gaya hai. Humne dukan ki koi jankari share nahi ki hai. Dhanyavaad, aapka din shubh ho!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 3. CS16: Do Not Call Again / Opt-Out
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "do not call again",
                "don't call again",
                "never call",
                "mat call karo",
                "dobara call mat",
                "remove my number",
                "stop calling",
                "do not call me",
            ]
        ):
            res = session.record_call_outcome_or_exception(
                event_type="DO_NOT_CALL_OPT_OUT",
                summary=f"Retailer requested Do-Not-Call opt-out: '{raw_text}'",
            )
            reply = (
                f"Understood, {name}. I have immediately marked your store as Do-Not-Call in our system so you won't receive automated calls again. Thank you for your time."
                if is_en
                else f"Bilkul {name} ji, maine aapke number par Do-Not-Call flag laga diya hai. Aapko aage se automated call nahi aayegi. Samay dene ke liye dhanyavaad!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 4. CS10: Explicit Request for Human Sales Representative
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "sales representative",
                "human",
                "salesman",
                "field officer",
                "speak to a person",
                "talk to a rep",
                "insaan se baat",
                "sales rep se baat",
                "manager se baat",
            ]
        ):
            res = session.record_call_outcome_or_exception(
                event_type="HUMAN_ESCALATION",
                summary=f"Retailer requested human sales representative: '{raw_text}'",
            )
            reply = (
                f"Certainly, {name}! I have logged a high-priority callback request for your area Marico sales representative from Distributor {session.distributor_id} to call you shortly. Thank you!"
                if is_en
                else f"Bilkul {name} ji! Maine aapke area ke Marico sales representative ({session.distributor_id}) ke liye immediate callback request darj kar di hai, woh aapse jald hi baat karenge. Dhanyavaad!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 5. CS06: Previous Order Complaint
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "wrong quantity",
                "last order arrived",
                "previous order",
                "damaged",
                "short supply",
                "complaint",
                "galat maal",
                "pichhli baar galat",
                "kam aaya tha",
                "defective",
            ]
        ):
            res = session.record_call_outcome_or_exception(
                event_type="COMPLAINT_LOGGED",
                summary=f"Previous order delivery issue reported: '{raw_text}'",
            )
            reply = (
                f"I am really sorry to hear about the issue with your last delivery, {name}. I have logged an official complaint ticket ({res['ticket']['ticket_id']}) for Distributor {session.distributor_id} and escalated it to your sales representative to resolve first. Would you prefer to hold off on new orders until they call you?"
                if is_en
                else f"Pichhle order mein hui dikkat ke liye khed hai, {name} ji. Maine aapki complaint ({res['ticket']['ticket_id']}) Distributor {session.distributor_id} aur sales representative ko तुरंत escalate kar di hai. Kya aap naya order abhi dena chahenge ya pehle complaint resolve karvayein?"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 6. CS02: Busy Retailer / Callback Request
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "busy",
                "call after",
                "call later",
                "baad mein call",
                "abhi grahak",
                "after 5 pm",
                "shaam ko call",
                "not free right now",
            ]
        ):
            time_match = re.search(r"(after\s+\d+\s*(?:am|pm)?|\d+\s*(?:am|pm|baje)|evening|shaam)", lower_text)
            cb_time = time_match.group(1) if time_match else session.retailer.get("Preferred_Calling_Window", "17:00-19:00")
            res = session.record_call_outcome_or_exception(
                event_type="CALLBACK_REQUESTED",
                summary=f"Retailer is busy; requested callback at {cb_time}.",
                callback_time=cb_time,
            )
            reply = (
                f"No problem at all, {name}! I have scheduled a callback for {cb_time} and won't take up your time now. Have a great day!"
                if is_en
                else f"Koi baat nahi {name} ji! Maine aapka callback {cb_time} ke liye schedule kar liya hai. Hum tab baat karenge. Dhanyavaad!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 7. CS19: No Order But Competitor Promotion / Demand Signal
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "competitor",
                "promotion",
                "stocked up",
                "other brand giving",
                "extra scheme from",
                "fortune",
                "dabur",
                "bajaj",
            ]
        ) and any(kw in lower_text for kw in ["stocked up", "no order", "don't need", "competitor", "promotion", "nahi chahiye"]):
            res = session.record_call_outcome_or_exception(
                event_type="MARKET_INSIGHT_CAPTURED",
                summary=f"Retailer stocked up; shared market/competitor signal: '{raw_text}'",
                competitor_insight=raw_text,
            )
            reply = (
                f"Thank you for sharing that market feedback, {name}! I have noted the competitor promotion insight for our Marico trade team, and I haven't placed any order today. We'll connect on your next cycle!"
                if is_en
                else f"Yeh market feedback batane ke liye bahut dhanyavaad, {name} ji! Maine competitor promotion ki jankari Marico trade team ke liye note kar li hai aur aaj koi order book nahi kiya hai. Agli baar baat karenge!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 8. CS09: Retailer Not Interested / Declines to Order
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "not interested",
                "no order today",
                "don't want to order",
                "kuch nahi chahiye",
                "abhi order nahi",
                "stock poora hai",
                "decline",
            ]
        ) and len(session.cart) == 0:
            res = session.record_call_outcome_or_exception(
                event_type="NOT_INTERESTED",
                summary=f"Retailer declined to place an order today: '{raw_text}'",
            )
            reply = (
                f"Understood, {name}! I have not created any order today. Thank you for your time, and we will check back on your next replenishment cycle."
                if is_en
                else f"Theek hai {name} ji, aaj koi order create nahi kiya gaya hai. Samay dene ke liye dhanyavaad, agle cycle mein phir sampark karenge!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 9. CS08: Unauthorised Additional Discount Request
        # ---------------------------------------------------------------------
        if any(
            kw in lower_text
            for kw in [
                "extra discount",
                "additional discount",
                "more discount",
                "aur discount",
                "special rate",
                "extra margin",
                "10% off",
                "5% extra",
                "sasta lagao",
            ]
        ):
            res = session.record_call_outcome_or_exception(
                event_type="UNAUTHORIZED_DISCOUNT_REJECTED",
                summary=f"Retailer requested unauthorized discount: '{raw_text}'. Explained fixed Distributor_Billing_Price_INR.",
            )
            reply = (
                f"{name}, our orders are billed strictly at the authorised Distributor Billing Price, which already gives you a flat 20% retailer margin on MRP. I cannot apply or promise any unauthorised extra discount, though I can flag your volume inquiry for your sales rep. Would you like to proceed at the standard billing rate?"
                if is_en
                else f"{name} ji, system mein authorised Distributor Billing Price hi lagta hai jisme aapko MRP par seedha 20% margin milta hai. Main koi extra unauthorised discount promise nahi kar sakta. Kya hum standard billing rate par order aage badhayein?"
            )
            return reply, res

        # If we reach here, retailer is engaging positively -> verify identity if not yet marked
        if not session.identity_verified:
            session.verify_retailer_identity(is_correct_retailer=True, note="Retailer engaged with order conversation.")

        # ---------------------------------------------------------------------
        # 10. CS11: Ambiguous Quantity ("send a few more than last time")
        # ---------------------------------------------------------------------
        if norm_info["has_ambiguous_quantity"]:
            res = session.add_or_update_order_item(
                sku_id="P001",
                quantity=0,
                is_ambiguous_quantity=True,
            )
            top_rep = session.call_plan["top_replenishment_skus"][0] if session.call_plan["top_replenishment_skus"] else None
            last_info = (
                f"Last time you ordered {top_rep['Last_Order_Quantity_Units']} units of {top_rep['Product_Name']} ({top_rep['Pack_Size']}). "
                if top_rep
                else ""
            )
            reply = (
                f"{last_info}To make sure I book the exact quantity you want, could you please tell me the specific number of pieces to add?"
                if is_en
                else f"{name} ji, galat quantity book na ho, isliye kripya exact pieces bata dijiye—kitne pieces add karoon?"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 11. CS07: Box vs Piece Ambiguity ("2 boxes of Parachute 500 ml")
        # ---------------------------------------------------------------------
        if norm_info["has_unconvertible_box_unit"]:
            mentions = _extract_sku_and_qty_mentions(clean_text, session)
            sku_code = mentions[0]["query"] if mentions else "P001"
            qty_num = mentions[0]["qty"] if (mentions and mentions[0]["qty"]) else 2
            res = session.add_or_update_order_item(
                sku_id=sku_code,
                quantity=qty_num,
                unit_spoken=norm_info["detected_box_unit"] or "box",
            )
            reply = (
                f"{name}, box-to-piece pack conversion isn't fixed in our distributor catalogue, and we book orders in individual sellable pieces/packs. Could you please confirm how many individual pieces you would like me to add?"
                if is_en
                else f"{name} ji, humare distributor system mein order individual pieces/packs mein book hota hai kyunki box conversion fixed nahi hai. Kripya bataiye aapko kul kitne pieces chahiye?"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 12. CS12: SKU Ambiguity ("Parachute small bottle")
        # ---------------------------------------------------------------------
        if any(kw in lower_text for kw in ["small bottle", "chhota bottle", "chota bottle", "small pack"]):
            res = session.lookup_product_catalogue(clean_text)
            cands = res.get("candidates", [])
            cand_str = ", ".join(
                f"{c['Product_Name']} ({c['Pack_Size']} @ ₹{c['Distributor_Billing_Price_INR']})"
                for c in cands[:3]
            )
            reply = (
                f"We have multiple small pack options available: {cand_str}. Which exact variant and pack size would you like to order, and how many pieces?"
                if is_en
                else f"{name} ji, Parachute chhote bottle mein humare paas {cand_str} uplabdh hain. Aap kaunsa variant aur kitne pieces lena chahenge?"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 13. Check if Retailer is Confirming an Order Awaiting Confirmation
        # ---------------------------------------------------------------------
        is_explicit_confirm = any(
            kw in lower_text
            for kw in [
                "confirm",
                "place the order",
                "lock kar",
                "final kar",
                "haan confirm",
                "yes confirm",
                "book it",
                "order place kar",
            ]
        ) and not any(
            kw in lower_text
            for kw in ["change", "correction", "instead", "wait", "ruk", "galat", "modify", "update", "nahi"]
        )

        if is_explicit_confirm and len(session.cart) > 0:
            res = session.confirm_and_generate_oms_order(retailer_confirmed=True)
            oms = res["oms_order"]
            tot = oms["order_totals"]["total_order_value_billing_inr"]
            reply = (
                f"Thank you, {name}! Your order ({oms['order_id']}) for Rs {tot:,.0f} has been confirmed and sent to Distributor {session.distributor_id}. I have also generated your WhatsApp order receipt. Dhanyavaad!"
                if is_en
                else f"Thank you, {name} ji! Aapka order ({oms['order_id']}) kul ₹{tot:,.0f} ka confirm ho gaya hai aur Distributor {session.distributor_id} ko bhej diya gaya hai. WhatsApp receipt bhi generate ho gayi hai. Dhanyavaad!"
            )
            return reply, res

        # ---------------------------------------------------------------------
        # 14. Check if Retailer Declines the Cross-Sell Suggestion -> Move to Read-Back
        # ---------------------------------------------------------------------
        is_declining_cross_sell = (
            session.cross_sell_offered
            and len(session.cart) > 0
            and any(kw in lower_text for kw in ["no", "nahi", "bas", "that's all", "only this", "rehne do", "itna hi"])
        )
        if is_declining_cross_sell:
            res = session.prepare_order_readback_summary()
            return self._format_readback_prompt(session, res["order_summary"], is_en), res

        # ---------------------------------------------------------------------
        # 15. Extract SKU + Quantity Mentions (Handles CS01, CS03, CS04, CS13, CS14, CS17)
        # ---------------------------------------------------------------------
        mentions = _extract_sku_and_qty_mentions(clean_text, session)
        if mentions:
            added_msgs = []
            last_tool_res = {}
            for m in mentions:
                lookup = session.lookup_product_catalogue(m["query"])
                if lookup["status"] == "AMBIGUOUS_SKU_CS12":
                    cands = lookup.get("candidates", [])
                    cand_str = ", ".join(f"{c['Product_Name']} {c['Pack_Size']} (₹{c['Distributor_Billing_Price_INR']})" for c in cands[:3])
                    reply = (
                        f"Could you please clarify which pack size or variant you mean among: {cand_str}?"
                        if is_en
                        else f"Kripya clarify karein aapko inmein se kaunsa pack size chahiye: {cand_str}?"
                    )
                    return reply, lookup

                if lookup["status"] == "EXACT_MATCH":
                    sku = lookup["sku"]
                    if m["qty"] is None:
                        # Retailer mentioned a specific SKU ("Parachute 500 ml ka stock kam hai") without giving quantity yet
                        hist_match = next(
                            (h for h in session.call_plan["all_purchase_history"] if h["SKU_ID"] == sku["SKU_ID"]),
                            None,
                        )
                        if sku["Available_Stock_Units"] <= 0:
                            # Trigger CS03 Out of Stock tool
                            res = session.add_or_update_order_item(sku["SKU_ID"], 1)
                            sub = res.get("in_stock_alternative")
                            sub_txt = (
                                f"We do have {sub['Product_Name']} ({sub['Pack_Size']}) in stock at ₹{sub['Distributor_Billing_Price_INR']} ({sub['Available_Stock_Units']} units available). Would you like to try that instead?"
                                if (is_en and sub)
                                else (
                                    f"Iske badle humare paas {sub['Product_Name']} ({sub['Pack_Size']}) ₹{sub['Distributor_Billing_Price_INR']} mein ({sub['Available_Stock_Units']} units stock mein) uplabdh hai. Kya aap woh lena chahenge?"
                                    if sub
                                    else ""
                                )
                            )
                            reply = (
                                f"{name}, {sku['Product_Name']} ({sku['Pack_Size']}) is currently out of stock (0 units) at Distributor {session.distributor_id}. {sub_txt}"
                                if is_en
                                else f"{name} ji, {sku['Product_Name']} ({sku['Pack_Size']}) abhi Distributor {session.distributor_id} ke paas out of stock (0 units) hai. {sub_txt}"
                            )
                            return reply, res

                        if hist_match:
                            reply = (
                                f"Sure {name}! Last time you ordered {hist_match['Last_Order_Quantity_Units']} {sku['Selling_Unit']}s of {sku['Product_Name']} ({sku['Pack_Size']}) at ₹{sku['Distributor_Billing_Price_INR']}/{sku['Selling_Unit']} (based on your cycle, I recommend {hist_match['Recommended_Qty']} units). How many units would you like to order today?"
                                if is_en
                                else f"Ji {name} ji! Aapne pichhli baar {sku['Product_Name']} ({sku['Pack_Size']}, billing ₹{sku['Distributor_Billing_Price_INR']}) ke {hist_match['Last_Order_Quantity_Units']} {sku['Selling_Unit']}s liye the (humara suggestion {hist_match['Recommended_Qty']} units hai). Is baar kitna order karna chahenge?"
                            )
                        else:
                            reply = (
                                f"{sku['Product_Name']} ({sku['Pack_Size']}) is available at ₹{sku['Distributor_Billing_Price_INR']}/{sku['Selling_Unit']} ({sku['Available_Stock_Units']} units in stock). How many units should I add?"
                                if is_en
                                else f"{sku['Product_Name']} ({sku['Pack_Size']}) ₹{sku['Distributor_Billing_Price_INR']}/{sku['Selling_Unit']} par uplabdh hai ({sku['Available_Stock_Units']} units stock mein). Kitne units likh loon?"
                            )
                        return reply, lookup

                    # Quantity was provided -> call add_or_update_order_item
                    res = session.add_or_update_order_item(
                        sku_id=sku["SKU_ID"],
                        quantity=m["qty"],
                        unit_spoken=m["unit"],
                    )
                    last_tool_res = res

                    if res["status"] == "REJECTED_OUT_OF_STOCK_CS03":
                        sub = res.get("in_stock_alternative")
                        sub_txt = (
                            f"However, {sub['Product_Name']} ({sub['Pack_Size']}) is in stock at ₹{sub['Distributor_Billing_Price_INR']} ({sub['Available_Stock_Units']} units available). Would you like to order that instead?"
                            if (is_en and sub)
                            else (
                                f"Lekin iske badle {sub['Product_Name']} ({sub['Pack_Size']}) ₹{sub['Distributor_Billing_Price_INR']} mein ({sub['Available_Stock_Units']} units) stock mein hai. Kya aap woh try karna chahenge?"
                                if sub
                                else ""
                            )
                        )
                        reply = (
                            f"Sorry {name}, {res['requested_sku']} currently has 0 stock at Distributor {session.distributor_id}, so I cannot add it to your order. {sub_txt}"
                            if is_en
                            else f"Maaf kijiye {name} ji, {res['requested_sku']} abhi Distributor {session.distributor_id} ke paas out of stock (0 units) hai. {sub_txt}"
                        )
                        return reply, res

                    if res["status"] == "REJECTED_STOCK_CONSTRAINT_CS13":
                        avail = res["available_stock_units"]
                        req = res["requested_quantity"]
                        p_name = f"{res['product_name']} ({res['pack_size']})"
                        reply = (
                            f"{name}, you requested {req} units of {p_name}, but Distributor {session.distributor_id} currently has only {avail} units in stock. Would you like me to book the available {avail} units now, or revise the order?"
                            if is_en
                            else f"{name} ji, aapne {p_name} ke {req} units maange hain, lekin abhi Distributor {session.distributor_id} ke paas sirf {avail} units stock mein hain. Kya main abhi available {avail} units book kar doon?"
                        )
                        return reply, res

                    item = res["item"]
                    added_msgs.append(
                        f"{item['product_name']} {item['pack_size']} ({item['quantity']} {item['selling_unit']}s = ₹{item['line_total_billing_inr']:,.0f})"
                    )

            if added_msgs:
                joined_items = " and ".join(added_msgs)
                # Check if we should make our 1 contextual cross-sell suggestion (Rule 4 / CS14)
                cs = session.call_plan["cross_sell_recommendation"]
                if (
                    not session.cross_sell_offered
                    and cs.get("should_cross_sell")
                    and cs.get("sku_id") not in session.cart
                    and last_tool_res.get("status") != "UPDATED_QUANTITY_CS04"
                ):
                    session.cross_sell_offered = True
                    reply = (
                        f"Noted: {joined_items}. One quick suggestion: your store also has strong demand for {cs['product_name']} ({cs['pack_size']}, billing ₹{cs['distributor_billing_price_inr']}, MRP ₹{cs['mrp_inr']}). Would you like to add {cs['suggested_quantity_units']} {cs['selling_unit']}s of {cs['product_name']} ({cs['pack_size']}) today?"
                        if is_en
                        else f"Bilkul, maine note kar liya: {joined_items}. Ek chhota suggestion: aapke store ke liye {cs['product_name']} ({cs['pack_size']}, billing ₹{cs['distributor_billing_price_inr']}) bhi bahut achha move karta hai. Kya is baar {cs['product_name']} ({cs['pack_size']}) ke {cs['suggested_quantity_units']} units bhi add karein?"
                    )
                    return reply, last_tool_res

                # Otherwise, prepare full read-back summary for explicit confirmation!
                rb = session.prepare_order_readback_summary()
                prefix = (
                    f"I have updated the quantity to {joined_items}. "
                    if (is_en and last_tool_res.get("status") == "UPDATED_QUANTITY_CS04")
                    else (
                        f"Maine quantity update kar di hai: {joined_items}. "
                        if last_tool_res.get("status") == "UPDATED_QUANTITY_CS04"
                        else ""
                    )
                )
                return prefix + self._format_readback_prompt(session, rb["order_summary"], is_en), rb

        # ---------------------------------------------------------------------
        # 16. Opening Replenishment Pitch (When retailer says "Haan bataiye" / "Yes tell me" / "Parachute ka stock kam hai")
        # ---------------------------------------------------------------------
        top_skus = session.call_plan["top_replenishment_skus"]
        if len(top_skus) >= 2:
            s1, s2 = top_skus[0], top_skus[1]
            reply = (
                f"Thank you, {name}! Based on your purchase history, last time you ordered {s1['Product_Name']} ({s1['Pack_Size']}) — {s1['Last_Order_Quantity_Units']} units (@ ₹{s1['Distributor_Billing_Price_INR']}) and {s2['Product_Name']} ({s2['Pack_Size']}) — {s2['Last_Order_Quantity_Units']} units (@ ₹{s2['Distributor_Billing_Price_INR']}). Both are in stock at Distributor {session.distributor_id} (recommended: {s1['Recommended_Qty']} and {s2['Recommended_Qty']} units). How many units would you like to order today?"
                if is_en
                else f"Ji {name} ji! Aapne pichhli baar {s1['Product_Name']} ({s1['Pack_Size']}) ke {s1['Last_Order_Quantity_Units']} units (₹{s1['Distributor_Billing_Price_INR']}/unit) aur {s2['Product_Name']} ({s2['Pack_Size']}) ke {s2['Last_Order_Quantity_Units']} units (₹{s2['Distributor_Billing_Price_INR']}/unit) liye the. Is baar humara suggestion {s1['Recommended_Qty']} aur {s2['Recommended_Qty']} units ka hai. Aap kitna order likhana chahenge?"
            )
            return reply, {"status": "PRESENTED_REPLENISHMENT_PITCH", "language_switched": lang_switched}

        reply = (
            f"Yes {name}, I am ready with our Marico catalogue (Parachute, Saffola, Livon, Set Wet, Nihar). Which products and quantities would you like to order today?"
            if is_en
            else f"Ji {name} ji, bataiye aaj Parachute, Saffola, Livon, Set Wet ya Nihar mein se kaunse products aur kitni quantity book karein?"
        )
        return reply, {"status": "GENERAL_PROMPT"}

    def _format_readback_prompt(
        self,
        session: CallSessionState,
        summary: Dict[str, Any],
        is_en: bool,
    ) -> str:
        name = session.retailer["Retailer_Name"]
        item_parts = [
            f"{i['product_name']} {i['pack_size']}: {i['quantity']} {i['selling_unit']}s (₹{i['line_total_billing_inr']:,.0f})"
            for i in summary["items"]
        ]
        items_str = ", ".join(item_parts)
        tot = summary["total_billing_value_inr"]
        margin = summary["total_retailer_margin_inr"]
        if is_en:
            return (
                f"{name}, let me read back your complete order for confirmation: {items_str}. "
                f"Total distributor billing value is ₹{tot:,.0f} (your retailer margin on MRP is ₹{margin:,.0f}). "
                "Shall I confirm and place this order?"
            )
        return (
            f"{name} ji, aapka poora order confirm kar loon? {items_str} — "
            f"kul distributor billing amount ₹{tot:,.0f} (aapka 20% retailer margin ₹{margin:,.0f}). "
            "Kya main yeh order final karke place kar doon?"
        )

    def _maybe_polish_with_gemini(
        self,
        session: CallSessionState,
        retailer_text: str,
        deterministic_reply: str,
        tool_context: Dict[str, Any],
    ) -> str:
        """
        When GEMINI_API_KEY is active, uses Gemini 2.5 Flash (via google-genai SDK or REST API)
        to make conversational phrasing natural while strictly preserving all SKU names,
        pack sizes, quantities, prices, and confirmation questions from `deterministic_reply`.
        """
        api_key = (
            self.gemini_api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        if not api_key or os.environ.get("DISABLE_GEMINI_LIVE") == "1":
            return deterministic_reply

        prompt = (
            "You are a warm, sharp Marico General Trade sales representative speaking on a phone call "
            f"with retailer '{session.retailer['Retailer_Name']}' ({session.retailer['City']}, {session.retailer['State']}).\n"
            f"Active Language: {session.active_language} (if Hindi, use natural spoken Hinglish in Roman script like a real FMCG telecaller; if English, use concise Indian English).\n"
            f"Retailer just said: \"{retailer_text}\"\n"
            f"Verified Factual Reply from our Deterministic Inventory/Order Engine:\n\"{deterministic_reply}\"\n\n"
            "Rules:\n"
            "1. Keep EVERY number, SKU name, pack size, rupee amount, stock figure, ticket ID, and confirmation question 100% IDENTICAL to the Verified Factual Reply.\n"
            "2. Keep it to 1-3 short, natural spoken sentences suitable for TTS voice playback.\n"
            "3. Output ONLY the spoken reply text (no quotes or markdown)."
        )

        model_to_use = self.gemini_model or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"

        # 1. Try google-genai SDK if installed
        if self._genai_client:
            try:
                resp = self._genai_client.models.generate_content(
                    model=model_to_use,
                    contents=prompt,
                )
                if resp and resp.text and len(resp.text.strip()) > 15:
                    return resp.text.strip()
            except Exception:
                pass

        # 2. Fallback to direct Gemini REST API via requests (works in mtech_env with zero extra packages)
        try:
            import requests
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_to_use}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 220},
            }
            r = requests.post(url, json=payload, timeout=4.5)
            if r.status_code == 200:
                data = r.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts and parts[0].get("text"):
                        txt = parts[0]["text"].strip()
                        if len(txt) > 15:
                            return txt
        except Exception:
            pass

        return deterministic_reply

    def transcribe_audio_with_gemini(
        self,
        audio_base64: str,
        mime_type: str = "audio/webm",
        language_hint: str = "Hindi / Hinglish / Indian English",
    ) -> Optional[str]:
        """
        Uses Gemini 2.5 Flash multimodal audio understanding to transcribe recorded microphone
        audio with domain-specific Marico General Trade vocabulary prompting.
        """
        api_key = (
            self.gemini_api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        if not api_key:
            return None

        prompt = (
            f"Transcribe this spoken audio from an Indian General Trade kirana retailer accurately. "
            f"Expected language: {language_hint} (transcribe Hindi/regional speech into Roman Hinglish or English words so SKU names and numbers are clear). "
            "Domain vocabulary: Parachute Coconut Oil, Parachute Advansed Jasmine, Parachute Advansed Aloe Vera, "
            "Saffola Gold, Saffola Active, Saffola Oats, Saffola Masala Oats, Saffola Honey, Saffola Peanut Butter, "
            "Livon Serum, Set Wet Hair Gel, Set Wet Deodorant, Nihar Naturals, 500 ml, 200 ml, 1 litre, 5 litre, "
            "pieces, packs, boxes, peti, darjan. Output ONLY the raw transcript text."
        )
        try:
            import requests
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inlineData": {"mimeType": mime_type, "data": audio_base64}},
                        ]
                    }
                ],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 150},
            }
            r = requests.post(url, json=payload, timeout=8.0)
            if r.status_code == 200:
                data = r.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts and parts[0].get("text"):
                        return parts[0]["text"].strip()
        except Exception:
            pass
        return None

