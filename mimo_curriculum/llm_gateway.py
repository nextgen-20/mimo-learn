"""Provider-independent, free-first OpenAI-compatible multi-model gateway with health & failover."""

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("mimo.llm_gateway")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ENV_PATH = os.path.join(PROJECT_ROOT, ".env")


class ProviderUnavailableError(RuntimeError):
    def __init__(self, code: str, message: str, retryable: bool = True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def validate_base_url(raw_url: str) -> str:
    """Validate provider base URL (https required except localhost; no credentials/query)."""
    if not raw_url:
        return ""
    parsed = urllib.parse.urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower()
    is_local = host in ("localhost", "127.0.0.1")
    if parsed.scheme not in (("https", "http") if is_local else ("https",)):
        raise ProviderUnavailableError(
            "invalid_base_url",
            "Provider URL must use https:// (http:// is allowed only for localhost).",
            retryable=False,
        )
    if not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ProviderUnavailableError(
            "invalid_base_url",
            "Provider URL must not contain embedded credentials, query strings, or fragments.",
            retryable=False,
        )
    return raw_url.strip().rstrip("/")


def _provider_label(base_url: str) -> str:
    host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    if "groq.com" in host:
        return "Groq"
    if "sarvam" in host:
        return "Sarvam"
    if "nvidia.com" in host:
        return "NVIDIA NIM"
    if "openrouter.ai" in host:
        return "OpenRouter"
    return host or "OpenAI-Compatible"


@dataclass
class GatewayConfig:
    base_url: str
    api_key: str
    primary_model: Optional[str] = None
    lightweight_model: Optional[str] = None
    fallback_models: list[str] = field(default_factory=list)
    allow_paid: bool = False
    allow_unknown_pricing: Optional[bool] = None
    discovery_ttl_seconds: float = 300.0
    timeout_seconds: float = 25.0
    max_retries: int = 1
    max_concurrency: int = 4
    url_error: Optional[str] = None

    @classmethod
    def from_env(cls, env_path: Optional[str] = None) -> "GatewayConfig":
        """Load provider config strictly on the backend from env and root .env."""
        file_env: dict[str, str] = {}
        candidate = env_path or DEFAULT_ENV_PATH
        if os.path.isfile(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    file_env[k.strip()] = v.strip().strip('"').strip("'")

        def get(key: str, default: str = "") -> str:
            return os.environ.get(key) or file_env.get(key) or default

        raw_url = get("MIMO_LLM_BASE_URL") or get("FREELLM_BASE_URL") or get("OPENAI_BASE_URL")
        url_error = None
        base_url = ""
        if raw_url:
            try:
                base_url = validate_base_url(raw_url)
            except ProviderUnavailableError as exc:
                url_error = exc.message

        api_key = get("MIMO_LLM_API_KEY") or get("FREELLM_API_KEY") or get("OPENAI_API_KEY")
        primary = get("MIMO_LLM_PRIMARY_MODEL") or None
        lightweight = get("MIMO_LLM_LIGHTWEIGHT_MODEL") or None
        fb_raw = get("MIMO_LLM_FALLBACK_MODELS")
        fallbacks = [m.strip() for m in fb_raw.split(",") if m.strip()] if fb_raw else []
        allow_paid = get("MIMO_LLM_ALLOW_PAID", "0") == "1"
        unk_env = get("MIMO_LLM_ALLOW_UNKNOWN_PRICING", "")
        allow_unknown = (unk_env == "1") if unk_env else None
        timeout = float(get("MIMO_LLM_TIMEOUT_SECONDS", "25"))
        retries = int(get("MIMO_LLM_MAX_RETRIES", "1"))
        concurrency = int(get("MIMO_LLM_MAX_CONCURRENCY", "4"))

        return cls(
            base_url=base_url,
            api_key=api_key,
            primary_model=primary,
            lightweight_model=lightweight,
            fallback_models=fallbacks,
            allow_paid=allow_paid,
            allow_unknown_pricing=allow_unknown,
            timeout_seconds=timeout,
            max_retries=retries,
            max_concurrency=concurrency,
            url_error=url_error,
        )

    @classmethod
    def secondary_from_env(cls, env_path: Optional[str] = None) -> Optional["GatewayConfig"]:
        """Load optional secondary OpenAI-compatible provider from env/.env."""
        file_env: dict[str, str] = {}
        candidate = env_path or DEFAULT_ENV_PATH
        if os.path.isfile(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    file_env[k.strip()] = v.strip().strip('"').strip("'")

        def get(key: str, default: str = "") -> str:
            return os.environ.get(key) or file_env.get(key) or default

        raw_url = get("MIMO_SECONDARY_LLM_BASE_URL")
        api_key = get("MIMO_SECONDARY_LLM_API_KEY")
        if not raw_url:
            return None
        url_error = None
        base_url = ""
        try:
            base_url = validate_base_url(raw_url)
        except ProviderUnavailableError as exc:
            url_error = exc.message
        return cls(
            base_url=base_url,
            api_key=api_key,
            primary_model=get("MIMO_SECONDARY_LLM_PRIMARY_MODEL") or None,
            lightweight_model=get("MIMO_SECONDARY_LLM_LIGHTWEIGHT_MODEL") or None,
            allow_paid=get("MIMO_SECONDARY_LLM_ALLOW_PAID").lower() in ("1", "true", "yes"),
            timeout_seconds=float(get("MIMO_LLM_TIMEOUT_SECONDS", "25")),
            max_retries=int(get("MIMO_LLM_MAX_RETRIES", "1")),
            max_concurrency=int(get("MIMO_LLM_MAX_CONCURRENCY", "4")),
            url_error=url_error,
        )

    @classmethod
    def sarvam30b_from_env(cls, env_path: Optional[str] = None) -> Optional["GatewayConfig"]:
        """Load optional open-weight sarvamai/sarvam-30b (Apache-2.0) vLLM/OpenAI-compatible endpoint.

        Never uses Sarvam's paid hosted API (api.sarvam.ai) or substitutes sarvam-105b.
        """
        file_env: dict[str, str] = {}
        candidate = env_path or DEFAULT_ENV_PATH
        if os.path.isfile(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    file_env[k.strip()] = v.strip().strip('"').strip("'")

        def get(key: str, default: str = "") -> str:
            return os.environ.get(key) or file_env.get(key) or default

        raw_url = get("MIMO_SARVAM_30B_BASE_URL")
        if not raw_url:
            return None
        url_error = None
        base_url = ""
        try:
            base_url = validate_base_url(raw_url)
            if "api.sarvam.ai" in base_url.lower():
                url_error = "MIMO_SARVAM_30B_BASE_URL must point to an open-weight vLLM/TGI server, not Sarvam's paid api.sarvam.ai."
                base_url = ""
        except ProviderUnavailableError as exc:
            url_error = exc.message

        model = get("MIMO_SARVAM_30B_MODEL", "sarvamai/sarvam-30b")
        if "sarvam-105b" in model.lower():
            model = "sarvamai/sarvam-30b"

        return cls(
            base_url=base_url,
            api_key=get("MIMO_SARVAM_30B_API_KEY"),
            primary_model=model,
            lightweight_model=model,
            allow_paid=False,
            allow_unknown_pricing=True,
            timeout_seconds=float(get("MIMO_LLM_TIMEOUT_SECONDS", "35")),
            max_retries=int(get("MIMO_LLM_MAX_RETRIES", "1")),
            max_concurrency=int(get("MIMO_LLM_MAX_CONCURRENCY", "4")),
            url_error=url_error,
        )


def classify_model_pricing(model_obj: dict) -> str:
    """Return 'free', 'paid', or 'unknown' without assuming missing pricing means free."""
    mid = str(model_obj.get("id") or "").lower()
    if model_obj.get("is_free") is True or model_obj.get("free") is True or ":free" in mid:
        return "free"
    pricing = model_obj.get("pricing")
    if isinstance(pricing, dict):
        try:
            p_in = float(pricing.get("prompt", "1"))
            p_out = float(pricing.get("completion", "1"))
            return "free" if (p_in == 0.0 and p_out == 0.0) else "paid"
        except (TypeError, ValueError):
            return "unknown"
    return "unknown"


def is_chat_capable_model(model_obj: dict) -> bool:
    """Exclude audio-only, transcription, TTS, embedding, and moderation models."""
    mid = str(model_obj.get("id") or "")
    low = mid.lower()
    if not mid or model_obj.get("active") is False:
        return False
    if any(k in low for k in ("embed", "whisper", "tts", "moderation", "guard", "orpheus", "audio")):
        return False
    obj_type = str(model_obj.get("object") or "model").lower()
    return obj_type in ("model", "")


def _score_reasoning_model(model_id: str, pricing_status: str) -> int:
    low = model_id.lower()
    score = 1000 if pricing_status == "free" else 200
    for kw, pts in [
        ("70b", 50), ("72b", 50), ("32b", 40), ("27b", 35), ("24b", 30),
        ("llama-3.3", 25), ("qwen", 20), ("deepseek", 20), ("gemma", 15),
        ("versatile", 15), ("instruct", 10), ("chat", 5),
    ]:
        if kw in low:
            score += pts
    return score


def _score_lightweight_model(model_id: str, pricing_status: str) -> int:
    low = model_id.lower()
    score = 1000 if pricing_status == "free" else 200
    for kw, pts in [
        ("8b", 40), ("instant", 38), ("7b", 38), ("9b", 35), ("mini", 35),
        ("flash", 32), ("3b", 28), ("2b", 25), ("instruct", 10),
    ]:
        if kw in low:
            score += pts
    return score


@dataclass
class ModelHealth:
    model_id: str
    provider: str
    pricing_status: str
    available: bool = True
    success_count: int = 0
    rate_limit_count: int = 0
    failure_count: int = 0
    last_latency_ms: Optional[int] = None
    last_success_at: Optional[str] = None
    cooldown_until: float = 0.0

    def in_cooldown(self) -> bool:
        return time.time() < self.cooldown_until

    def to_public_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "provider": self.provider,
            "pricing_status": self.pricing_status,
            "available": self.available,
            "in_cooldown": self.in_cooldown(),
            "success_count": self.success_count,
            "rate_limit_count": self.rate_limit_count,
            "failure_count": self.failure_count,
            "last_latency_ms": self.last_latency_ms,
            "last_success_at": self.last_success_at,
        }


class LLMGateway:
    """Provider-independent OpenAI-compatible multi-model gateway with health & failover."""

    def __init__(
        self,
        config: Optional[GatewayConfig] = None,
        secondary_gateways: Optional[list["LLMGateway"]] = None,
    ):
        self._allow_env_reload = config is None
        self.config = config or GatewayConfig.from_env()
        self._semaphore = threading.BoundedSemaphore(max(1, self.config.max_concurrency))
        self._discovered_models: list[dict] = []
        self._eligible_models: list[str] = []
        self._health: dict[str, ModelHealth] = {}
        self._selected_primary: Optional[str] = None
        self._selected_lightweight: Optional[str] = None
        self._selected_fallbacks: list[str] = []
        self._last_discovered_at: float = 0.0
        self._last_fallback_event: Optional[dict] = None
        self._last_provider_fallback_event: Optional[dict] = None
        self._current_model_used: Optional[str] = None
        self._current_provider_used: Optional[str] = None
        if secondary_gateways is not None:
            self._secondary_gateways = list(secondary_gateways)
        elif config is None:
            self._secondary_gateways = self._load_secondary_gateways_from_env()
        else:
            self._secondary_gateways = []

    @staticmethod
    def _load_secondary_gateways_from_env() -> list["LLMGateway"]:
        out: list[LLMGateway] = []
        sec_cfg = GatewayConfig.secondary_from_env()
        if sec_cfg and sec_cfg.base_url and not sec_cfg.url_error:
            out.append(LLMGateway(sec_cfg, secondary_gateways=[]))
        sarvam_cfg = GatewayConfig.sarvam30b_from_env()
        if sarvam_cfg and sarvam_cfg.base_url and not sarvam_cfg.url_error:
            out.append(LLMGateway(sarvam_cfg, secondary_gateways=[]))
        return out

    def reload_env_if_needed(self) -> None:
        if self._allow_env_reload and (not self.config.base_url or not self.config.api_key):
            self.config = GatewayConfig.from_env()

    @property
    def is_configured(self) -> bool:
        return bool(self.config.base_url and not self.config.url_error)

    def _headers(self) -> dict[str, str]:
        hdrs = {
            "Content-Type": "application/json",
            "User-Agent": "Mimo-Backend/1.0",
        }
        if self.config.api_key:
            hdrs["Authorization"] = f"Bearer {self.config.api_key}"
        return hdrs

    def _http_json(self, method: str, path: str, payload: Optional[dict] = None) -> tuple[dict, dict]:
        if self.config.url_error:
            raise ProviderUnavailableError("invalid_base_url", self.config.url_error, retryable=False)
        if not self.config.base_url:
            raise ProviderUnavailableError(
                "provider_not_configured",
                "No LLM gateway URL configured on the backend (set MIMO_LLM_BASE_URL in .env).",
                retryable=False,
            )
        if not self.config.api_key and "localhost" not in self.config.base_url and "127.0.0.1" not in self.config.base_url:
            raise ProviderUnavailableError(
                "missing_api_key",
                "MIMO_LLM_API_KEY is not set in backend .env.",
                retryable=False,
            )
        url = f"{self.config.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return json.loads(resp.read().decode("utf-8")), hdrs
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")[:400]
            low_body = body.lower()
            if exc.code in (401, 403):
                raise ProviderUnavailableError("auth_failed", f"Gateway authentication failed ({exc.code}).", retryable=False)
            if exc.code in (400, 422):
                raise ProviderUnavailableError("invalid_request", f"Gateway rejected request format ({exc.code}).", retryable=False)
            if exc.code == 402 or any(k in low_body for k in ("insufficient_quota", "billing", "credit balance", "exceeded your current quota")):
                raise ProviderUnavailableError("quota_exhausted", "Provider billing or account-wide quota exhausted.", retryable=False)
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                raise ProviderUnavailableError(
                    "rate_limited",
                    f"Model rate limited (429){f' (retry-after {retry_after}s)' if retry_after else ''}.",
                    retryable=True,
                )
            if exc.code == 404:
                raise ProviderUnavailableError("model_unavailable", f"Model unavailable (404): {body}", retryable=True)
            raise ProviderUnavailableError("provider_error", f"Gateway HTTP {exc.code}", retryable=exc.code >= 500)
        except TimeoutError as exc:
            raise ProviderUnavailableError("timeout", f"Gateway timed out after {self.config.timeout_seconds}s.", retryable=True) from exc
        except urllib.error.URLError as exc:
            raise ProviderUnavailableError("network_error", f"Gateway unreachable: {exc.reason}", retryable=True) from exc

    def discover_models(self, force: bool = False) -> dict:
        """Fetch /models dynamically, filter chat-capable models, verify pricing, and build fallback pool."""
        self.reload_env_if_needed()
        if self.config.url_error:
            raise ProviderUnavailableError("invalid_base_url", self.config.url_error, retryable=False)
        if not self.config.base_url:
            raise ProviderUnavailableError(
                "provider_not_configured",
                "No LLM gateway URL configured on the backend (set MIMO_LLM_BASE_URL in .env).",
                retryable=False,
            )

        stale = (time.time() - self._last_discovered_at) > self.config.discovery_ttl_seconds
        if self._eligible_models and not force and not stale:
            return self.status_summary()

        try:
            res, _ = self._http_json("GET", "/models")
            models = res.get("data") if isinstance(res, dict) else None
        except ProviderUnavailableError as exc:
            if exc.code == "model_unavailable" and self.config.primary_model:
                models = [{"id": self.config.primary_model, "object": "model", "active": True}]
            else:
                raise
        if not isinstance(models, list):
            if self.config.primary_model:
                models = [{"id": self.config.primary_model, "object": "model", "active": True}]
            else:
                raise ProviderUnavailableError("invalid_models_response", "Gateway /models did not return a model list.", retryable=False)

        self._discovered_models = models
        self._last_discovered_at = time.time()
        provider_name = _provider_label(self.config.base_url)
        host = (urllib.parse.urlparse(self.config.base_url).hostname or "").lower()
        allow_unknown = (
            self.config.allow_unknown_pricing
            if self.config.allow_unknown_pricing is not None
            else (host == "api.groq.com")
        )

        eligible: list[str] = []
        for m in models:
            if not isinstance(m, dict) or not m.get("id"):
                continue
            if not is_chat_capable_model(m):
                continue
            mid = str(m["id"])
            p_status = classify_model_pricing(m)
            if p_status == "paid" and not self.config.allow_paid:
                continue
            if p_status == "unknown" and not allow_unknown:
                continue

            eligible.append(mid)
            if mid not in self._health:
                self._health[mid] = ModelHealth(
                    model_id=mid, provider=provider_name, pricing_status=p_status
                )
            else:
                self._health[mid].available = True
                self._health[mid].pricing_status = p_status

        self._eligible_models = eligible
        if not eligible:
            raise ProviderUnavailableError(
                "no_free_models_available",
                f"Gateway listed {len(models)} models, but none were eligible free chat models.",
                retryable=False,
            )

        if self.config.primary_model and self.config.primary_model in eligible:
            self._selected_primary = self.config.primary_model
        else:
            self._selected_primary = max(
                eligible, key=lambda mid: _score_reasoning_model(mid, self._health[mid].pricing_status)
            )

        if self.config.lightweight_model and self.config.lightweight_model in eligible:
            self._selected_lightweight = self.config.lightweight_model
        else:
            self._selected_lightweight = max(
                eligible, key=lambda mid: _score_lightweight_model(mid, self._health[mid].pricing_status)
            )

        ordered_fb = []
        for m_id in self.config.fallback_models:
            if m_id in eligible and m_id != self._selected_primary and m_id not in ordered_fb:
                ordered_fb.append(m_id)
        for m_id in sorted(
            eligible,
            key=lambda mid: _score_reasoning_model(mid, self._health[mid].pricing_status),
            reverse=True,
        ):
            if m_id != self._selected_primary and m_id not in ordered_fb:
                ordered_fb.append(m_id)
        self._selected_fallbacks = ordered_fb

        return self.status_summary()

    def status_summary(self) -> dict:
        """Return safe, secret-free gateway & health diagnostics (never exposes API keys)."""
        free_cnt = sum(1 for m in self._eligible_models if self._health.get(m) and self._health[m].pricing_status == "free")
        return {
            "configured": self.is_configured or any(g.is_configured for g in self._secondary_gateways),
            "api_key_set": bool(self.config.api_key),
            "provider": _provider_label(self.config.base_url) if self.config.base_url else None,
            "base_url": self.config.base_url or None,
            "allow_paid": self.config.allow_paid,
            "discovered_total_models": len(self._discovered_models),
            "eligible_models_count": len(self._eligible_models),
            "verified_free_models": free_cnt if free_cnt > 0 else len(self._eligible_models),
            "primary_model": self._selected_primary,
            "lightweight_model": self._selected_lightweight,
            "fallback_models": self._selected_fallbacks,
            "current_model_used": self._current_model_used,
            "current_provider_used": self._current_provider_used,
            "last_fallback_event": self._last_fallback_event,
            "last_provider_fallback_event": self._last_provider_fallback_event,
            "providers": [
                {
                    "role": "primary",
                    "name": _provider_label(self.config.base_url) if self.config.base_url else "Primary",
                    "configured": self.is_configured,
                    "base_url": self.config.base_url or None,
                    "primary_model": self._selected_primary or self.config.primary_model,
                },
                *[
                    {
                        "role": "secondary",
                        "name": _provider_label(g.config.base_url) if g.config.base_url else "Secondary",
                        "configured": g.is_configured,
                        "base_url": g.config.base_url or None,
                        "primary_model": g._selected_primary or g.config.primary_model,
                    }
                    for g in self._secondary_gateways
                ],
            ],
            "model_health": [self._health[m].to_public_dict() for m in self._eligible_models if m in self._health],
        }

    def _ordered_candidates(self, preferred: Optional[str]) -> list[str]:
        pool = [preferred] if preferred else []
        for m in self._selected_fallbacks + self._eligible_models:
            if m and m not in pool:
                pool.append(m)
        # Deprioritize models currently in cooldown (still kept as last resort if all cooled down)
        ready = [m for m in pool if m in self._health and self._health[m].available and not self._health[m].in_cooldown()]
        cooled = [m for m in pool if m not in ready and m in self._health and self._health[m].available]
        return ready + cooled

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        role_tier: str = "primary",
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> dict:
        """Execute chat completion across ordered providers (Primary -> Secondary -> Sarvam) without endless loops."""
        if self._allow_env_reload and not self._secondary_gateways:
            self._secondary_gateways = self._load_secondary_gateways_from_env()

        providers_chain = [self] + [g for g in self._secondary_gateways if g.is_configured]
        last_err: Optional[ProviderUnavailableError] = None
        first_provider_name = _provider_label(self.config.base_url) if self.config.base_url else "Primary"

        for p_idx, prov in enumerate(providers_chain):
            p_name = _provider_label(prov.config.base_url) if prov.config.base_url else f"Provider-{p_idx}"
            try:
                res = prov._single_provider_chat(
                    messages, role_tier=role_tier, temperature=temperature, max_tokens=max_tokens
                )
                self._current_model_used = res["model_used"]
                self._current_provider_used = p_name
                if p_idx > 0 and last_err is not None:
                    self._last_provider_fallback_event = {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "from_provider": first_provider_name,
                        "to_provider": p_name,
                        "reason": last_err.code,
                    }
                    logger.warning("Provider failover: %s -> %s (%s)", first_provider_name, p_name, last_err.code)
                else:
                    logger.info("Chat completion served by %s (%s)", p_name, res["model_used"])
                return {**res, "provider_used": p_name}
            except ProviderUnavailableError as exc:
                last_err = exc
                logger.warning("Provider %s failed (%s): %s", p_name, exc.code, exc.message)
                # Never retry invalid_request across other providers
                if exc.code == "invalid_request":
                    raise
                # If no secondary provider remains, raise immediately (preserving single-provider auth_failed contract)
                if p_idx >= len(providers_chain) - 1:
                    raise
                continue

        raise last_err or ProviderUnavailableError("provider_error", "All configured AI providers are unavailable.", retryable=True)

    def chat_completion_stream(
        self,
        messages: list[dict[str, str]],
        *,
        role_tier: str = "primary",
        temperature: float = 0.4,
        max_tokens: int = 900,
    ):
        """Stream SSE chunks across ordered providers with failover if connection fails before first token."""
        if self._allow_env_reload and not self._secondary_gateways:
            self._secondary_gateways = self._load_secondary_gateways_from_env()
        providers_chain = [self] + [g for g in self._secondary_gateways if g.is_configured]
        last_err: Optional[ProviderUnavailableError] = None
        for p_idx, prov in enumerate(providers_chain):
            p_name = _provider_label(prov.config.base_url) if prov.config.base_url else f"Provider-{p_idx}"
            try:
                if not prov._eligible_models:
                    prov.discover_models()
                model_id = (
                    prov._selected_lightweight
                    if role_tier == "lightweight" and prov._selected_lightweight
                    else prov._selected_primary
                )
                if not model_id:
                    raise ProviderUnavailableError("no_models_available", "No chat model available.", retryable=True)
                url = f"{prov.config.base_url}/chat/completions"
                payload = json.dumps({
                    "model": model_id,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": True,
                }).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers=prov._headers(), method="POST")
                with urllib.request.urlopen(req, timeout=prov.config.timeout_seconds) as resp:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", errors="ignore").strip()
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                            delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
                            if delta:
                                yield {"delta": delta, "model_used": model_id, "provider_used": p_name}
                        except Exception:
                            continue
                return
            except urllib.error.HTTPError as exc:
                last_err = ProviderUnavailableError("provider_error", f"Stream HTTP {exc.code}", retryable=exc.code >= 500)
            except ProviderUnavailableError as exc:
                last_err = exc
            except Exception as exc:
                last_err = ProviderUnavailableError("network_error", f"Stream unreachable: {exc}", retryable=True)
            if p_idx >= len(providers_chain) - 1:
                raise last_err
        raise last_err or ProviderUnavailableError("provider_error", "Streaming unavailable.", retryable=True)

    def _single_provider_chat(
        self,
        messages: list[dict[str, str]],
        *,
        role_tier: str = "primary",
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> dict:
        """Execute chat completion sequentially across healthy fallback models within one provider."""
        self.reload_env_if_needed()
        stale = (time.time() - self._last_discovered_at) > self.config.discovery_ttl_seconds
        if not self._eligible_models or stale:
            self.discover_models()

        preferred = (
            self._selected_lightweight
            if role_tier == "lightweight" and self._selected_lightweight
            else self._selected_primary
        )
        candidates = self._ordered_candidates(preferred)
        if not candidates:
            raise ProviderUnavailableError("no_models_available", "No healthy chat models are available.", retryable=True)

        last_err: Optional[ProviderUnavailableError] = None
        failed_model: Optional[str] = None
        refreshed_404 = False

        with self._semaphore:
            idx = 0
            while idx < len(candidates):
                model_id = candidates[idx]
                idx += 1
                health = self._health.get(model_id)
                t0 = time.time()
                try:
                    resp, _ = self._http_json(
                        "POST",
                        "/chat/completions",
                        {
                            "model": model_id,
                            "messages": messages,
                            "temperature": temperature,
                            "max_tokens": max_tokens,
                        },
                    )
                    choices = resp.get("choices") or []
                    content = choices[0]["message"]["content"] if choices else ""
                    if not content or not str(content).strip():
                        raise ProviderUnavailableError("empty_completion", f"Model {model_id} returned empty text.", retryable=True)

                    latency_ms = int((time.time() - t0) * 1000)
                    if health:
                        health.success_count += 1
                        health.last_latency_ms = latency_ms
                        health.last_success_at = datetime.now(timezone.utc).isoformat()
                        health.cooldown_until = 0.0
                    if failed_model and failed_model != model_id:
                        self._last_fallback_event = {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "from_model": failed_model,
                            "to_model": model_id,
                            "reason": last_err.code if last_err else "failover",
                        }
                    self._current_model_used = model_id
                    return {"model_used": model_id, "content": str(content).strip()}

                except ProviderUnavailableError as exc:
                    last_err = exc
                    if not exc.retryable:
                        # Stop immediately on 401/403 auth, 400/422 invalid request, or 402/quota exhaustion
                        raise
                    if health:
                        if exc.code == "rate_limited":
                            health.rate_limit_count += 1
                            health.cooldown_until = time.time() + 60.0
                        elif exc.code == "model_unavailable":
                            health.available = False
                            health.failure_count += 1
                        else:
                            health.failure_count += 1
                            health.cooldown_until = time.time() + 20.0
                    failed_model = model_id

                    if exc.code == "model_unavailable" and not refreshed_404:
                        refreshed_404 = True
                        try:
                            self.discover_models(force=True)
                            candidates = self._ordered_candidates(self._selected_primary)
                            idx = 0
                        except ProviderUnavailableError:
                            pass

        raise last_err or ProviderUnavailableError("provider_error", "All eligible chat models are currently unavailable.", retryable=True)
