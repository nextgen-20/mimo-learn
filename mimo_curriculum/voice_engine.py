"""Provider-independent Multilingual Voice Engine (TTS + STT) with chunking and caching."""

import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from typing import Optional

MITHI_VOICES = [
    {"id": "vaidehi", "label": "Vaidehi (Mithi Hindi/Indian, Female)", "gender": "FEMALE"},
    {"id": "ahana", "label": "Ahana (Mithi Hindi/Indian, Female)", "gender": "FEMALE"},
    {"id": "charvi", "label": "Charvi (Mithi Hindi/Indian, Female)", "gender": "FEMALE"},
    {"id": "malini", "label": "Malini (Mithi Hindi/Indian, Female)", "gender": "FEMALE"},
    {"id": "jahnavi", "label": "Jahnavi (Mithi Hindi/Indian, Female)", "gender": "FEMALE"},
    {"id": "nakul", "label": "Nakul (Mithi Hindi/Indian, Male)", "gender": "MALE"},
    {"id": "satvik", "label": "Satvik (Mithi Hindi/Indian, Male)", "gender": "MALE"},
    {"id": "anirban", "label": "Anirban (Mithi Hindi/Indian, Male)", "gender": "MALE"},
    {"id": "vasant", "label": "Vasant (Mithi Hindi/Indian, Male)", "gender": "MALE"},
    {"id": "siddhant", "label": "Siddhant (Mithi Hindi/Indian, Male)", "gender": "MALE"},
]

MITHI_LANG_CODES = {
    "English (India)": "en",
    "Hindi": "hi",
    "Hinglish": "hi",
    "Bengali": "bn",
    "Gujarati": "gu",
    "Kannada": "kn",
    "Malayalam": "ml",
    "Marathi": "mr",
    "Odia": "or",
    "Punjabi": "pa",
    "Tamil": "ta",
    "Telugu": "te",
}

SUPPORTED_LANGUAGES = {
    "English (India)": {
        "code": "en-IN",
        "tier": "primary",
        "google_voices": [
            {"id": "en-IN-Neural2-A", "label": "Ananya (English India, Female)", "gender": "FEMALE"},
            {"id": "en-IN-Neural2-B", "label": "Arjun (English India, Male)", "gender": "MALE"},
        ],
        "azure_voices": [
            {"id": "en-IN-NeerjaNeural", "label": "Neerja (English India, Female)", "gender": "FEMALE"},
            {"id": "en-IN-PrabhatNeural", "label": "Prabhat (English India, Male)", "gender": "MALE"},
        ],
    },
    "Hindi": {
        "code": "hi-IN",
        "tier": "primary",
        "google_voices": [
            {"id": "hi-IN-Neural2-A", "label": "Kavya (Hindi, Female)", "gender": "FEMALE"},
            {"id": "hi-IN-Neural2-B", "label": "Kabir (Hindi, Male)", "gender": "MALE"},
        ],
        "azure_voices": [
            {"id": "hi-IN-SwaraNeural", "label": "Swara (Hindi, Female)", "gender": "FEMALE"},
            {"id": "hi-IN-MadhurNeural", "label": "Madhur (Hindi, Male)", "gender": "MALE"},
        ],
    },
    "Hinglish": {
        "code": "hi-IN",
        "tier": "primary",
        "google_voices": [
            {"id": "hi-IN-Neural2-A", "label": "Kavya (Hinglish Code-Switch, Female)", "gender": "FEMALE"},
            {"id": "hi-IN-Neural2-D", "label": "Rohan (Hinglish Code-Switch, Male)", "gender": "MALE"},
        ],
        "azure_voices": [
            {"id": "hi-IN-SwaraNeural", "label": "Swara (Hinglish Code-Switch, Female)", "gender": "FEMALE"},
        ],
    },
    # Expandable Indian languages (explicitly marked expandable / not yet verified with live cloud audio)
    "Bengali": {"code": "bn-IN", "tier": "expandable", "google_voices": [{"id": "bn-IN-Wavenet-A", "label": "Bengali", "gender": "FEMALE"}], "azure_voices": [{"id": "bn-IN-TanishaaNeural", "label": "Tanishaa (Bengali)", "gender": "FEMALE"}]},
    "Marathi": {"code": "mr-IN", "tier": "expandable", "google_voices": [{"id": "mr-IN-Wavenet-A", "label": "Marathi", "gender": "FEMALE"}], "azure_voices": [{"id": "mr-IN-AarohiNeural", "label": "Aarohi (Marathi)", "gender": "FEMALE"}]},
    "Tamil": {"code": "ta-IN", "tier": "expandable", "google_voices": [{"id": "ta-IN-Wavenet-A", "label": "Tamil", "gender": "FEMALE"}], "azure_voices": [{"id": "ta-IN-PallaviNeural", "label": "Pallavi (Tamil)", "gender": "FEMALE"}]},
    "Telugu": {"code": "te-IN", "tier": "expandable", "google_voices": [{"id": "te-IN-Standard-A", "label": "Telugu", "gender": "FEMALE"}], "azure_voices": [{"id": "te-IN-ShrutiNeural", "label": "Shruti (Telugu)", "gender": "FEMALE"}]},
    "Kannada": {"code": "kn-IN", "tier": "expandable", "google_voices": [{"id": "kn-IN-Wavenet-A", "label": "Kannada", "gender": "FEMALE"}], "azure_voices": [{"id": "kn-IN-SapnaNeural", "label": "Sapna (Kannada)", "gender": "FEMALE"}]},
    "Malayalam": {"code": "ml-IN", "tier": "expandable", "google_voices": [{"id": "ml-IN-Wavenet-A", "label": "Malayalam", "gender": "FEMALE"}], "azure_voices": [{"id": "ml-IN-SobhanaNeural", "label": "Sobhana (Malayalam)", "gender": "FEMALE"}]},
    "Gujarati": {"code": "gu-IN", "tier": "expandable", "google_voices": [{"id": "gu-IN-Wavenet-A", "label": "Gujarati", "gender": "FEMALE"}], "azure_voices": [{"id": "gu-IN-DhwaniNeural", "label": "Dhwani (Gujarati)", "gender": "FEMALE"}]},
    "Punjabi": {"code": "pa-IN", "tier": "expandable", "google_voices": [{"id": "pa-IN-Wavenet-A", "label": "Punjabi", "gender": "FEMALE"}], "azure_voices": [{"id": "pa-IN-GurpreetNeural", "label": "Gurpreet (Punjabi)", "gender": "MALE"}]},
    "Odia": {"code": "or-IN", "tier": "expandable", "google_voices": [], "azure_voices": [{"id": "or-IN-SubhasiniNeural", "label": "Subhasini (Odia)", "gender": "FEMALE"}]},
    "Urdu": {"code": "ur-IN", "tier": "expandable", "google_voices": [], "azure_voices": [{"id": "ur-IN-GulNeural", "label": "Gul (Urdu)", "gender": "FEMALE"}]},
}

LANGUAGE_ALIASES = {
    "en": "English (India)",
    "english": "English (India)",
    "en-in": "English (India)",
    "english (india)": "English (India)",
    "hi": "Hindi",
    "hindi": "Hindi",
    "hi-in": "Hindi",
    "hinglish": "Hinglish",
    "bn": "Bengali",
    "bengali": "Bengali",
    "mr": "Marathi",
    "marathi": "Marathi",
    "ta": "Tamil",
    "tamil": "Tamil",
    "te": "Telugu",
    "telugu": "Telugu",
    "kn": "Kannada",
    "kannada": "Kannada",
    "ml": "Malayalam",
    "malayalam": "Malayalam",
    "gu": "Gujarati",
    "gujarati": "Gujarati",
    "pa": "Punjabi",
    "punjabi": "Punjabi",
    "or": "Odia",
    "odia": "Odia",
    "ur": "Urdu",
    "urdu": "Urdu",
}


def normalize_voice_language(language: str) -> Optional[str]:
    key = (language or "English (India)").strip().lower()
    return LANGUAGE_ALIASES.get(key)


def prepare_pronunciation_text(text: str, language: str) -> str:
    """Normalize math symbols and Hinglish tokens for clearer TTS pronunciation."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    cleaned = (
        cleaned.replace("×", " times ")
        .replace("÷", " divided by ")
        .replace("²", " squared ")
        .replace("³", " cubed ")
        .replace("→", " gives ")
    )
    if language == "Hinglish":
        # Smooth common Hinglish abbreviations without altering meaning
        cleaned = re.sub(r"\be\.g\.\b", "jaise", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def chunk_narration_text(text: str, *, max_chars: int = 240, rate: float = 1.0) -> list[dict]:
    """Split long lesson narration into ordered sentence-aligned chunks with timing metadata."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", cleaned) if s.strip()]
    if not sentences:
        sentences = [cleaned]

    raw_chunks: list[str] = []
    buf = ""
    for sent in sentences:
        if len(buf) + len(sent) + 1 <= max_chars:
            buf = f"{buf} {sent}".strip() if buf else sent
        else:
            if buf:
                raw_chunks.append(buf)
            if len(sent) <= max_chars:
                buf = sent
            else:
                # Split very long sentence on commas/spaces
                words = sent.split(" ")
                sub = ""
                for w in words:
                    if len(sub) + len(w) + 1 <= max_chars:
                        sub = f"{sub} {w}".strip() if sub else w
                    else:
                        if sub:
                            raw_chunks.append(sub)
                        sub = w
                buf = sub
    if buf:
        raw_chunks.append(buf)

    safe_rate = min(1.5, max(0.7, float(rate or 1.0)))
    cursor_ms = 0
    chunks = []
    for idx, ch in enumerate(raw_chunks):
        words = max(1, len(ch.split()))
        dur_ms = max(900, int((words / (2.3 * safe_rate)) * 1000))
        chunks.append({
            "chunk_index": idx,
            "text": ch,
            "start_ms": cursor_ms,
            "end_ms": cursor_ms + dur_ms,
            "duration_ms": dur_ms,
        })
        cursor_ms += dur_ms
    return chunks


@dataclass
class TTSResult:
    provider: str
    language: str
    bcp47: str
    voice_id: str
    audio_base64: str
    mime_type: str
    duration_ms: int
    chunks: list[dict]
    fallback_to_browser: bool
    fallback_message: str = ""
    cached: bool = False


class BaseTTSProvider:
    name = "base"

    def is_configured(self) -> bool:
        return False

    def supports_language(self, language: str) -> bool:
        return language in SUPPORTED_LANGUAGES

    def synthesize_chunk(self, text: str, *, language: str, bcp47: str, voice_id: str, rate: float) -> tuple[bytes, str]:
        raise NotImplementedError


class GoogleCloudTTSProvider(BaseTTSProvider):
    """Google Cloud Text-to-Speech REST v1 provider (selected for wide Indian language Neural2/Wavenet coverage)."""
    name = "google_cloud_tts"

    def __init__(self, api_key: Optional[str] = None, endpoint: Optional[str] = None):
        self.api_key = api_key if api_key is not None else (
            os.environ.get("MIMO_GOOGLE_TTS_API_KEY") or os.environ.get("GOOGLE_TTS_API_KEY") or ""
        ).strip()
        self.endpoint = (endpoint or os.environ.get("MIMO_GOOGLE_TTS_URL") or "https://texttospeech.googleapis.com/v1/text:synthesize").strip()

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def supports_language(self, language: str) -> bool:
        meta = SUPPORTED_LANGUAGES.get(language)
        return bool(meta and meta.get("google_voices"))

    def synthesize_chunk(self, text: str, *, language: str, bcp47: str, voice_id: str, rate: float) -> tuple[bytes, str]:
        if not self.is_configured():
            raise RuntimeError("Google Cloud TTS API key is not configured.")
        url = f"{self.endpoint}?key={self.api_key}" if "?" not in self.endpoint else self.endpoint
        payload = {
            "input": {"text": text},
            "voice": {"languageCode": bcp47, "name": voice_id} if voice_id else {"languageCode": bcp47},
            "audioConfig": {
                "audioEncoding": "MP3",
                "speakingRate": min(1.5, max(0.7, float(rate or 1.0))),
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        b64 = data.get("audioContent") or ""
        if not b64:
            raise RuntimeError("Google TTS returned empty audioContent.")
        return base64.b64decode(b64), "audio/mpeg"


class AzureSpeechTTSProvider(BaseTTSProvider):
    """Azure AI Speech REST TTS provider (supports Hindi, English India, and 10 Indian languages via Neural voices)."""
    name = "azure_speech_tts"

    def __init__(self, api_key: Optional[str] = None, region: Optional[str] = None):
        self.api_key = (api_key if api_key is not None else (os.environ.get("MIMO_AZURE_SPEECH_KEY") or "")).strip()
        self.region = (region if region is not None else (os.environ.get("MIMO_AZURE_SPEECH_REGION") or "")).strip()

    def is_configured(self) -> bool:
        return bool(self.api_key and self.region)

    def supports_language(self, language: str) -> bool:
        meta = SUPPORTED_LANGUAGES.get(language)
        return bool(meta and meta.get("azure_voices"))

    def synthesize_chunk(self, text: str, *, language: str, bcp47: str, voice_id: str, rate: float) -> tuple[bytes, str]:
        if not self.is_configured():
            raise RuntimeError("Azure Speech key/region are not configured.")
        pct = int(round((min(1.5, max(0.7, float(rate or 1.0))) - 1.0) * 100))
        rate_str = f"{pct:+d}%"
        safe_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        ssml = (
            f"<speak version='1.0' xml:lang='{bcp47}'>"
            f"<voice name='{voice_id}'>"
            f"<prosody rate='{rate_str}'>{safe_text}</prosody>"
            f"</voice></speak>"
        )
        url = f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1"
        req = urllib.request.Request(
            url,
            data=ssml.encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": self.api_key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-16khz-128kbitrate-mono-mp3",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read(), "audio/mpeg"


def _merge_wav_chunks(parts: list[bytes]) -> bytes:
    """Merge multiple 24kHz mono WAV byte payloads into a single valid WAV stream."""
    if not parts:
        return b""
    if len(parts) == 1:
        return parts[0]
    out_buf = io.BytesIO()
    params = None
    with wave.open(out_buf, "wb") as w_out:
        for idx, p in enumerate(parts):
            with wave.open(io.BytesIO(p), "rb") as w_in:
                if idx == 0:
                    params = w_in.getparams()
                    w_out.setparams(params)
                w_out.writeframes(w_in.readframes(w_in.getnframes()))
    return out_buf.getvalue()


class MithiTTSProvider(BaseTTSProvider):
    """Cloud-hosted Oomni/mithi-v2-flash TTS provider (Apache-2.0, 11 Indian languages, 10 voices)."""

    name = "mithi_v2_flash"

    def __init__(self, endpoint: Optional[str] = None, token: Optional[str] = None):
        raw_url = endpoint if endpoint is not None else (
            os.environ.get("MIMO_MITHI_TTS_URL") or os.environ.get("MITHI_TTS_URL") or ""
        )
        self.endpoint = raw_url.strip().rstrip("/")
        if self.endpoint and not self.endpoint.endswith("/synthesize"):
            self.endpoint = f"{self.endpoint}/synthesize"
        self.token = (
            token
            if token is not None
            else (
                os.environ.get("MIMO_MITHI_TTS_TOKEN")
                or os.environ.get("MITHI_TTS_TOKEN")
                or os.environ.get("HF_TOKEN")
                or ""
            )
        ).strip()

    def is_configured(self) -> bool:
        return bool(self.endpoint)

    def supports_language(self, language: str) -> bool:
        return language in MITHI_LANG_CODES

    def synthesize_chunk(self, text: str, *, language: str, bcp47: str, voice_id: str, rate: float) -> tuple[bytes, str]:
        if not self.is_configured():
            raise RuntimeError("Mithi TTS URL is not configured.")
        mithi_lang = MITHI_LANG_CODES.get(language, "hi")
        chosen_voice = (voice_id or "vaidehi").strip().lower()
        valid_ids = {v["id"] for v in MITHI_VOICES}
        if chosen_voice not in valid_ids:
            chosen_voice = "vaidehi"
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = {"text": text, "lang": mithi_lang, "voice": chosen_voice}
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read()
        if "application/json" in ctype:
            data = json.loads(raw.decode("utf-8"))
            b64 = data.get("audio_base64") or ""
            if not b64:
                raise RuntimeError("Mithi TTS returned empty audio_base64.")
            return base64.b64decode(b64), data.get("mime_type") or "audio/wav"
        if not raw:
            raise RuntimeError("Mithi TTS returned empty WAV audio.")
        return raw, "audio/wav"


class VoiceEngine:
    """Coordinates provider selection, chunked synthesis, caching, and browser fallback."""

    def __init__(self, providers: Optional[list[BaseTTSProvider]] = None):
        if providers is not None:
            self.providers = providers
        else:
            pref = (os.environ.get("MIMO_TTS_PROVIDER") or "mithi").strip().lower()
            m = MithiTTSProvider()
            g = GoogleCloudTTSProvider()
            a = AzureSpeechTTSProvider()
            if pref == "azure":
                self.providers = [m, a, g]
            else:
                self.providers = [m, g, a]

    def status_summary(self) -> dict:
        configured = [p.name for p in self.providers if p.is_configured()]
        return {
            "cloud_configured": len(configured) > 0,
            "mithi_configured": any(p.name == "mithi_v2_flash" and p.is_configured() for p in self.providers),
            "active_providers": configured,
            "fallback_provider": "browser_speech_synthesis",
            "languages": {
                name: {
                    "code": info["code"],
                    "tier": info["tier"],
                    "voices": (MITHI_VOICES if name in MITHI_LANG_CODES else [])
                    + (info.get("google_voices") or [])
                    + (info.get("azure_voices") or []),
                }
                for name, info in SUPPORTED_LANGUAGES.items()
            },
        }

    def synthesize(
        self,
        conn: sqlite3.Connection,
        *,
        text: str,
        language: str = "English (India)",
        voice_id: str = "",
        rate: float = 1.0,
        lesson_version: int = 1,
        is_personalized: bool = False,
        session_id: Optional[int] = None,
    ) -> dict:
        norm_lang = normalize_voice_language(language)
        if not norm_lang or norm_lang not in SUPPORTED_LANGUAGES:
            return {
                "provider": "unsupported",
                "language": language,
                "bcp47": "",
                "voice_id": "",
                "audio_base64": "",
                "mime_type": "",
                "duration_ms": 0,
                "chunks": [],
                "fallback_to_browser": False,
                "unsupported_language": True,
                "fallback_message": f"Voice narration is not available for '{language}' yet. Text explanations remain available.",
                "cached": False,
            }

        meta = SUPPORTED_LANGUAGES[norm_lang]
        bcp47 = meta["code"]
        spoken_text = prepare_pronunciation_text(text, norm_lang)
        chunks = chunk_narration_text(spoken_text, rate=rate)
        if not chunks:
            return {
                "provider": "none",
                "language": norm_lang,
                "bcp47": bcp47,
                "voice_id": voice_id,
                "audio_base64": "",
                "mime_type": "",
                "duration_ms": 0,
                "chunks": [],
                "fallback_to_browser": False,
                "fallback_message": "",
                "cached": False,
            }

        text_hash = hashlib.sha256(f"{spoken_text}|{rate:.2f}".encode("utf-8")).hexdigest()[:32]

        # 1. Check appropriate cache (master_audio_cache vs session-scoped personalized_audio_cache)
        if is_personalized and session_id is not None:
            cached_row = conn.execute(
                "SELECT * FROM personalized_audio_cache "
                "WHERE session_id = ? AND language = ? AND voice_id = ? AND text_hash = ?",
                (session_id, norm_lang, voice_id, text_hash),
            ).fetchone()
        elif not is_personalized:
            cached_row = conn.execute(
                "SELECT * FROM master_audio_cache "
                "WHERE lesson_version = ? AND language = ? AND voice_id = ? AND text_hash = ?",
                (lesson_version, norm_lang, voice_id, text_hash),
            ).fetchone()
        else:
            cached_row = None

        if cached_row and cached_row["audio_base64"]:
            return {
                "provider": cached_row["provider"],
                "language": norm_lang,
                "bcp47": bcp47,
                "voice_id": cached_row["voice_id"],
                "audio_base64": cached_row["audio_base64"],
                "mime_type": cached_row["mime_type"],
                "duration_ms": cached_row["duration_ms"],
                "chunks": json.loads(cached_row["chunks_json"] or "[]"),
                "fallback_to_browser": False,
                "fallback_message": "",
                "cached": True,
            }

        # 2. Try configured cloud TTS providers in order
        last_error = ""
        for prov in self.providers:
            if not prov.is_configured():
                continue
            if not prov.supports_language(norm_lang):
                last_error = f"{prov.name} does not support {norm_lang}."
                continue
            chosen_voice = voice_id
            if not chosen_voice:
                if prov.name == "mithi_v2_flash":
                    chosen_voice = "vaidehi"
                else:
                    vlist = meta.get("azure_voices") if prov.name == "azure_speech_tts" else meta.get("google_voices")
                    chosen_voice = vlist[0]["id"] if vlist else ""
            try:
                audio_parts: list[bytes] = []
                mime = "audio/mpeg"
                for ch in chunks:
                    part_bytes, mime = prov.synthesize_chunk(
                        ch["text"], language=norm_lang, bcp47=bcp47, voice_id=chosen_voice, rate=rate
                    )
                    ch["audio_base64"] = base64.b64encode(part_bytes).decode("ascii")
                    audio_parts.append(part_bytes)
                merged_bytes = _merge_wav_chunks(audio_parts) if mime == "audio/wav" else b"".join(audio_parts)
                full_b64 = base64.b64encode(merged_bytes).decode("ascii")
                total_dur = chunks[-1]["end_ms"] if chunks else 0

                if is_personalized and session_id is not None:
                    conn.execute(
                        "INSERT OR REPLACE INTO personalized_audio_cache "
                        "(session_id, language, voice_id, text_hash, provider, audio_base64, mime_type, duration_ms, chunks_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (session_id, norm_lang, voice_id, text_hash, prov.name, full_b64, mime, total_dur, json.dumps(chunks)),
                    )
                elif not is_personalized:
                    conn.execute(
                        "INSERT OR REPLACE INTO master_audio_cache "
                        "(lesson_version, language, voice_id, text_hash, provider, audio_base64, mime_type, duration_ms, chunks_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (lesson_version, norm_lang, voice_id, text_hash, prov.name, full_b64, mime, total_dur, json.dumps(chunks)),
                    )
                conn.commit()
                return {
                    "provider": prov.name,
                    "language": norm_lang,
                    "bcp47": bcp47,
                    "voice_id": chosen_voice,
                    "audio_base64": full_b64,
                    "mime_type": mime,
                    "duration_ms": total_dur,
                    "chunks": chunks,
                    "fallback_to_browser": False,
                    "fallback_message": "",
                    "cached": False,
                }
            except Exception as exc:
                last_error = f"{prov.name} failed ({type(exc).__name__})"
                continue

        # 3. No cloud TTS available or all failed -> honest browser fallback (never silently switch language!)
        total_dur = chunks[-1]["end_ms"] if chunks else 0
        msg = (
            f"Cloud voice provider unavailable ({last_error}); using browser speech fallback for {norm_lang}."
            if last_error
            else f"Cloud voice provider not configured; using browser speech fallback for {norm_lang}."
        )
        return {
            "provider": "browser_fallback",
            "language": norm_lang,
            "bcp47": bcp47,
            "voice_id": voice_id,
            "audio_base64": "",
            "mime_type": "",
            "duration_ms": total_dur,
            "chunks": chunks,
            "fallback_to_browser": True,
            "fallback_message": msg,
            "cached": False,
        }


class BaseSTTProvider:
    name = "base_stt"

    def is_configured(self) -> bool:
        return False

    def transcribe(self, audio_bytes: bytes, *, filename: str, language: str) -> dict:
        raise NotImplementedError


class OpenAICompatibleSTTProvider(BaseSTTProvider):
    """Speech-to-Text provider using OpenAI-compatible /audio/transcriptions when configured."""
    name = "openai_compatible_stt"

    def __init__(self):
        self.base_url = (os.environ.get("MIMO_STT_BASE_URL") or "").strip().rstrip("/")
        self.api_key = (os.environ.get("MIMO_STT_API_KEY") or "").strip()
        self.model = (os.environ.get("MIMO_STT_MODEL") or "whisper-large-v3-turbo").strip()

    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def transcribe(self, audio_bytes: bytes, *, filename: str, language: str) -> dict:
        if not self.is_configured():
            raise RuntimeError("Server-side STT provider is not configured.")
        norm_lang = normalize_voice_language(language) or "English (India)"
        lang_code = SUPPORTED_LANGUAGES.get(norm_lang, {}).get("code", "en-IN").split("-")[0]
        boundary = "----MimoSttBoundary7d9a"
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{self.model}\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\n{lang_code}\r\n".encode("utf-8"),
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8") + audio_bytes + b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
        body = b"".join(parts)
        req = urllib.request.Request(
            f"{self.base_url}/audio/transcriptions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"text": (data.get("text") or "").strip(), "language": norm_lang, "provider": self.name}
