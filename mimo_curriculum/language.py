"""Language detection, prompt enforcement, and script validation for Mimo."""

import re
from typing import Optional

ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
URDU_DISTINCT_CHAR_RE = re.compile(r"[ٹڈڑںےپچژگ]")
URDU_WORD_RE = re.compile(r"(?:مجھے|ہیں|اور|آسان|الفاظ|سمجھائیں|ہوتا|کرتے|کیا|کیسے|ہے)")
ARABIC_ONLY_RE = re.compile(r"(?:مرحبا|طلابي|أهلا|أنا مساعد|ذكاء اصطناعي|للمساعدة|بأسهل|العزيز)")
MARATHI_MARKER_RE = re.compile(r"(?:आहे|आहेत|नाही|सांगा|समजावून|सोप्या|भाषेत|मध्ये|तुम्ही|आपण|काय|कसे|म्हणजे)")
HINDI_MARKER_RE = re.compile(r"(?:है|हैं|नहीं|बताओ|समझाओ|आसान|भाषा|में|तुम|क्या|कैसे|होता|हैं)")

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
    # Auto-detect Marathi vs Hindi when student writes directly in Devanagari script
    if len(DEVANAGARI_RE.findall(text or "")) >= 5:
        mr_hits = len(MARATHI_MARKER_RE.findall(text or ""))
        hi_hits = len(HINDI_MARKER_RE.findall(text or ""))
        if mr_hits > hi_hits:
            return "Marathi"
        return "Hindi"
    # Auto-detect Urdu (distinctive Urdu letters/words)
    if URDU_DISTINCT_CHAR_RE.search(text or "") or len(URDU_WORD_RE.findall(text or "")) >= 2:
        return "Urdu"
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
            "MANDATORY LANGUAGE & STYLE RULE: You MUST reply ONLY in natural, conversational, grammatically correct Indian Hindi written in Devanagari script (हिंदी), like a warm 1-on-1 teacher.\n"
            "- Use simple, age-appropriate Hindi and keep helpful English technical terms in brackets or naturally inline (e.g., घातांक (Exponent), कोशिका (Cell), कॉन्सेप्ट).\n"
            "- Answer the student's actual question directly with a clear step-by-step explanation and an everyday example or analogy.\n"
            "- STRICTLY AVOID repetitive filler or meta-talk such as 'मैंने तुम्हें कहा था...', 'मैं तुम्हारी सहायता करूं', or repeatedly asking if the student wants help. Never repeat the same sentence twice.\n"
            "- NEVER reply in Arabic script. Do NOT claim you cannot speak Hindi."
        )
        if stronger:
            base += (
                "\nCRITICAL RETRY: Your previous reply was rejected (wrong script or excessive repetition). "
                "Output fresh, non-repetitive, helpful Devanagari Hindi (देवनागरी) that directly teaches the concept."
            )
        return base
    if lang == "Marathi":
        base = (
            "MANDATORY LANGUAGE & STYLE RULE: You MUST reply ONLY in natural, grammatically correct Marathi (मराठी) written in Devanagari script. "
            "Do NOT reply in Hindi. Keep helpful English scientific terms in brackets when useful. "
            "Answer directly with a clear explanation and everyday example."
        )
        if stronger:
            base += " CRITICAL RETRY: Reply strictly in Marathi (मराठी), NOT Hindi."
        return base
    if lang == "Urdu":
        base = (
            "MANDATORY LANGUAGE & STYLE RULE: You MUST reply ONLY in natural, conversational Urdu (اردو). "
            "Do NOT reply in Arabic! Use proper Urdu grammar and vocabulary with helpful English technical terms in brackets when useful."
        )
        if stronger:
            base += " CRITICAL RETRY: Your previous reply was in Arabic or the wrong language. Reply strictly in Urdu (اردو) only."
        return base
    if lang == "English":
        base = "MANDATORY LANGUAGE RULE: Reply in clear, age-appropriate English only. Avoid repetitive filler."
        if stronger:
            base += " CRITICAL RETRY: Reply strictly in clear, non-repetitive English only."
        return base
    base = f"MANDATORY LANGUAGE RULE: Reply strictly in {lang} only."
    if stronger:
        base += f" CRITICAL RETRY: Your previous reply was in the wrong language. Reply strictly in {lang} only."
    return base


_META_FILLER_PATTERNS = (
    "मैंने तुम्हें कहा था",
    "मैंने आपको कहा था",
    "विषय के बारे में सहायता करूं",
    "मैं आपकी सहायता करने के लिए यहाँ हूँ",
    "क्या आप चाहते हैं कि मैं आपकी मदद करूं",
)


def _norm_sentence(s: str) -> str:
    s = re.sub(r"[\s।.!?,;:\"'()\[\]-]+", " ", (s or "").strip().lower())
    return s.strip()


def check_and_clean_repetition(text: str) -> tuple[str, bool, str]:
    """Remove duplicate/meta-filler sentences while preserving valid educational emphasis."""
    raw = (text or "").strip()
    if not raw:
        return "", True, "empty_response"

    # Split into sentences across punctuation or newlines
    parts = [p.strip() for p in re.split(r"(?<=[.!?।])\s+|\n+", raw) if p.strip()]
    if len(parts) <= 1:
        for pat in _META_FILLER_PATTERNS:
            if pat in raw:
                return raw, True, "meta_filler_only"
        return raw, False, "ok"

    kept: list[str] = []
    seen_norms: list[str] = []
    seen_token_sets: list[set[str]] = []
    dup_count = 0
    meta_count = 0

    for sent in parts:
        if any(pat in sent for pat in _META_FILLER_PATTERNS):
            meta_count += 1
            continue

        norm = _norm_sentence(sent)
        if not norm:
            continue
        words = norm.split()

        # Preserve short educational emphasis (e.g. "ध्यान दो!", "Step 1:") unless exact repeat
        if len(words) < 5:
            if norm in seen_norms:
                dup_count += 1
                continue
            kept.append(sent)
            seen_norms.append(norm)
            seen_token_sets.append(set(words))
            continue

        tok_set = set(words)
        is_dup = norm in seen_norms
        if not is_dup:
            for prev_set in seen_token_sets:
                union = tok_set | prev_set
                if union and (len(tok_set & prev_set) / len(union)) >= 0.85:
                    is_dup = True
                    break

        if is_dup:
            dup_count += 1
            continue

        kept.append(sent)
        seen_norms.append(norm)
        seen_token_sets.append(tok_set)

    cleaned = " ".join(kept).strip()
    if not cleaned or len(cleaned) < 15:
        return raw, True, "excessive_repetition"
    if dup_count >= 2 or meta_count >= 2:
        return cleaned, True, "excessive_repetition"
    return cleaned, False, "ok"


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

    if target_language == "Marathi":
        if has_arabic:
            return False, "arabic_script_detected"
        if not has_devanagari or dev_count < 8:
            return False, "missing_devanagari_marathi"
        return True, "ok"

    if target_language == "Urdu":
        if not has_arabic:
            return False, "missing_urdu_script"
        has_urdu_markers = bool(URDU_DISTINCT_CHAR_RE.search(text) or URDU_WORD_RE.search(text))
        has_arabic_only = bool(ARABIC_ONLY_RE.search(text))
        if has_arabic_only and not has_urdu_markers:
            return False, "arabic_instead_of_urdu"
        return True, "ok"

    # Other requested languages: reject obvious Arabic fallback unless Arabic or Urdu was requested
    if target_language not in ("Arabic", "Urdu") and has_arabic:
        return False, "arabic_script_detected"
    return True, "ok"
