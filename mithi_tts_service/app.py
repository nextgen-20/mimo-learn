"""Standalone Cloud TTS Service for Oomni/mithi-v2-flash (Apache-2.0).

Designed for Hugging Face Spaces (Docker SDK, CPU basic free tier) or any container host.
Downloads Oomni/mithi-v2-flash weights automatically at startup and exposes /health & /synthesize.
"""

import base64
import io
import os
import sys
import threading
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf
import torch
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import Response
from huggingface_hub import snapshot_download
from pydantic import BaseModel, Field

MODEL_ID = os.environ.get("MITHI_MODEL_ID", "Oomni/mithi-v2-flash")
MODEL_DIR = Path(os.environ.get("MITHI_MODEL_DIR", "/app/mithi-v2-flash"))
SERVICE_TOKEN = os.environ.get("MITHI_SERVICE_TOKEN", "").strip()
CPU_THREADS = int(os.environ.get("MITHI_CPU_THREADS", "4"))

SUPPORTED_LANGS = {"hi", "en", "bn", "gu", "kn", "ml", "mr", "or", "pa", "ta", "te"}
AVAILABLE_VOICES = [
    "vaidehi",
    "ahana",
    "charvi",
    "malini",
    "jahnavi",
    "nakul",
    "satvik",
    "anirban",
    "vasant",
    "siddhant",
]

app = FastAPI(title="Mimo Mithi V2 Flash TTS Service", version="1.0.0")

_tts_lock = threading.Lock()
_tts_instance = None
_load_error: Optional[str] = None


def _get_tts():
    global _tts_instance, _load_error
    if _tts_instance is not None:
        return _tts_instance
    with _tts_lock:
        if _tts_instance is not None:
            return _tts_instance
        try:
            torch.set_num_threads(CPU_THREADS)
            if not (MODEL_DIR / "run.py").exists():
                MODEL_DIR.mkdir(parents=True, exist_ok=True)
                snapshot_download(
                    repo_id=MODEL_ID,
                    local_dir=str(MODEL_DIR),
                    token=os.environ.get("HF_TOKEN") or None,
                )
            if str(MODEL_DIR) not in sys.path:
                sys.path.insert(0, str(MODEL_DIR))
            prev_cwd = os.getcwd()
            os.chdir(str(MODEL_DIR))
            try:
                from run import Mithi  # type: ignore

                _tts_instance = Mithi(device="cpu")
            finally:
                os.chdir(prev_cwd)
            _load_error = None
            return _tts_instance
        except Exception as exc:
            _load_error = f"{type(exc).__name__}: {exc}"
            raise


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1200)
    lang: str = Field(default="hi")
    voice: str = Field(default="vaidehi")


@app.get("/health")
def health():
    return {
        "ok": _load_error is None,
        "loaded": _tts_instance is not None,
        "model": MODEL_ID,
        "license": "Apache-2.0",
        "languages": sorted(SUPPORTED_LANGS),
        "voices": AVAILABLE_VOICES,
        "error": _load_error,
    }


@app.post("/synthesize")
def synthesize(
    req: SynthesizeRequest,
    authorization: Optional[str] = Header(default=None),
    format: str = Query(default="wav", pattern="^(wav|json)$"),
):
    if SERVICE_TOKEN:
        expected = f"Bearer {SERVICE_TOKEN}"
        if authorization != expected:
            raise HTTPException(status_code=401, detail="Unauthorized")

    lang = req.lang.strip().lower()
    if lang not in SUPPORTED_LANGS:
        raise HTTPException(status_code=400, detail=f"Unsupported language '{lang}'.")

    voice = req.voice.strip().lower() or "vaidehi"
    if voice not in AVAILABLE_VOICES:
        voice = "vaidehi"

    try:
        tts = _get_tts()
        with _tts_lock:
            prev_cwd = os.getcwd()
            os.chdir(str(MODEL_DIR))
            try:
                audio = tts.synthesize(req.text.strip(), lang=lang, voice=voice)
            finally:
                os.chdir(prev_cwd)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Mithi inference failed: {exc}")

    arr = np.asarray(audio, dtype=np.float32)
    buf = io.BytesIO()
    sf.write(buf, arr, 24000, format="WAV", subtype="PCM_16")
    wav_bytes = buf.getvalue()

    if format == "json":
        return {
            "audio_base64": base64.b64encode(wav_bytes).decode("ascii"),
            "mime_type": "audio/wav",
            "sample_rate": 24000,
            "voice": voice,
            "lang": lang,
        }
    return Response(content=wav_bytes, media_type="audio/wav")
