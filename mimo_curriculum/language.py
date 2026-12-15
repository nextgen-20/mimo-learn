"""Language detection, prompt enforcement, and script validation for Mimo."""

import re
from typing import Optional

ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")

SUPPORTED_LANGUAGE_ALIASES = {
    "hindi": "Hindi",
    "हिन्दी": "Hindi",
    "हिंदी": "Hindi",
    "english": "English",
    "spanish": "Spanish",
    "french": "French",
    "tamil": "Tamil",
    "telugu": "Telugu",
    "marathi": "Marathi",
    "bengali": "Bengali",
    "kannada": "Kannada",
    "gujarati": "Gujarati",
}


def detect_language_request(text: str) -> Optional[str]:
    """Detect explicit student language switch requests (e.g. 'in Hindi', 'Hindi mein', 'speak English')."""
    s = (text or "").strip().lower()
    if not s:
        return None

    # Direct single-word / short switch like "hindi" or "in hindi" or "english"
    cleaned = re.sub(r"[.!?,]+$", "", s).strip()
    if cleaned in SUPPORTED_LANGUAGE_ALIASES:
        return SUPPORTED_LANGUAGE_ALIASES[cleaned]

    patterns = [
        r"\b(?:in|speak|reply in|answer in|explain in|teach in|switch to|results in|use)\s+([a-z\u0900-\u097F]+)\b",
        r"\b([a-z]+)\s+(?:mein|me|main|please)\b",
        r"(हिंदी|हिन्दी)\s*में",
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if m:
            cand = m.group(1).strip().lower()
            if cand in SUPPORTED_LANGUAGE_ALIASES:
                return SUPPORTED_LANGUAGE_ALIASES[cand]
    return None


def is_pure_language_switch(text: str) -> bool:
    """True if the student message is solely requesting a language switch (e.g. 'in hindi')."""
    s = re.sub(r"[.!?,]+$", "", (text or "").strip().lower())
    return bool(
        detect_language_request(s)
        and len(s.split()) <= 5
        and any(
            k in s
            for k in ("hindi", "english", "spanish", "french", "tamil", "telugu", "marathi", "bengali", "हिंदी", "हिन्दी")
        )
        and not any(k in s for k in ("explain", "what", "how", "why", "chapter", "question", "solve", "results"))
    )


def build_language_system_instruction(language: str, stronger: bool = False) -> str:
    lang = (language or "English").strip()
    if lang in ("Hindi", "Hinglish"):
        base = (
            "MANDATORY LANGUAGE RULE: You MUST reply ONLY in natural, grammatically correct Indian Hindi written in Devanagari script (हिंदी). "
            "Keep standard English scientific and mathematical terms in brackets when helpful, e.g. घातांक (Exponent) or प्रकाश संश्लेषण (Photosynthesis), without mistranslating technical terms. "
            "Explain directly and clearly—avoid repetitive filler greetings. "
            "NEVER reply in Arabic script. Do NOT claim you cannot speak Hindi."
        )
        if stronger:
            base += " CRITICAL RETRY: Your previous reply was rejected because it was not in Devanagari Hindi. Output ONLY Devanagari Hindi (देवनागरी) now."
        return base
    if lang == "English":
        base = "MANDATORY LANGUAGE RULE: Reply in clear, age-appropriate English only."
        if stronger:
            base += " CRITICAL RETRY: Reply strictly in English only."
        return base
    base = f"MANDATORY LANGUAGE RULE: Reply strictly in {lang} only."
    if stronger:
        base += f" CRITICAL RETRY: Your previous reply was in the wrong language. Reply strictly in {lang} only."
    return base


def validate_response_language(text: str, target_language: str) -> tuple[bool, str]:
    """Verify the LLM output actually matches the requested language/script."""
    if not text or not text.strip():
        return False, "empty_response"

    has_arabic = bool(ARABIC_RE.search(text))
    has_devanagari = bool(DEVANAGARI_RE.search(text))
    latin_count = len(LATIN_LETTER_RE.findall(text))
    dev_count = len(DEVANAGARI_RE.findall(text))

    if target_language == "Hindi":
        if has_arabic:
            return False, "arabic_script_detected"
        if not has_devanagari or dev_count < 8:
            return False, "missing_devanagari_hindi"
        # Reject if model refused in English
        low = text.lower()
        if ("cannot speak hindi" in low or "don't speak hindi" in low or "unable to respond in hindi" in low) and dev_count < 20:
            return False, "model_refused_hindi"
        return True, "ok"

    if target_language == "English":
        if has_arabic:
            return False, "arabic_script_detected"
        if latin_count < 3:
            return False, "missing_english_text"
        return True, "ok"

    # Other requested languages: reject obvious Arabic fallback unless Arabic was requested
    if target_language != "Arabic" and has_arabic:
        return False, "arabic_script_detected"
    return True, "ok"
