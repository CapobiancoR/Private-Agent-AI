"""Which model answers: the local one or an external provider chosen by the user.

They all speak the OpenAI format (/chat/completions), Anthropic and Gemini too through their
compatibility addresses. Keys stay on the computer, encrypted, and never go back to the client.
"""

import ctypes
import ipaddress
import json
import os
import secrets
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import localenv  # noqa: F401  (loads .env.local before the defaults below)

STORE = Path(os.environ.get("PRIVATE_AGENT_PROVIDERS") or Path(__file__).resolve().parent.parent / "coding-state" / "providers.bin")
LOCAL = {
    "id": "locale",
    "kind": "local",
    "name": "Model on this computer",
    "base_url": os.environ.get("PA_MODEL_URL", "http://127.0.0.1:8080/v1"),
    "model": os.environ.get("PA_MODEL_NAME", "qwen4-local"),
}
PRESETS = {
    "local": "http://127.0.0.1:8080/v1",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "perplexity": "https://api.perplexity.ai",
    "openrouter": "https://openrouter.ai/api/v1",
    "custom": "",
}
_lock = threading.Lock()


class ProviderError(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    # A redirect would send the key to another address.
    def redirect_request(self, *args, **kwargs):
        return None


_opener = build_opener(_NoRedirect)


def _protect(data, reveal=False):
    """DPAPI on Windows; elsewhere the file is readable only by its owner."""
    if os.name != "nt":
        return data
    from vault import _dpapi

    crypt = ctypes.windll.crypt32
    return _dpapi(crypt.CryptUnprotectData if reveal else crypt.CryptProtectData, data)


def _load():
    if not STORE.exists():
        return {"active": LOCAL["id"], "providers": [dict(LOCAL)]}
    return json.loads(_protect(STORE.read_bytes(), reveal=True).decode("utf-8"))


def _save(config):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STORE.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(_protect(json.dumps(config).encode("utf-8")))
    os.replace(temporary, STORE)


def _private_host(host):
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address in ipaddress.ip_network("100.64.0.0/10")


def check_url(url):
    url = str(url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ProviderError("Invalid model address.")
    if parts.scheme == "http" and not _private_host(parts.hostname):
        raise ProviderError("Outside your own network an https address is required.")
    return url


def public():
    with _lock:
        config = _load()
    return {
        "active": config["active"],
        "presets": PRESETS,
        "providers": [{**{k: v for k, v in p.items() if k != "key"}, "has_key": bool(p.get("key"))} for p in config["providers"]],
    }


def save(entry):
    kind = entry.get("kind")
    if kind not in PRESETS:
        raise ProviderError("Unrecognized model type.")
    url = check_url(entry.get("base_url") or PRESETS[kind])
    model = str(entry.get("model") or "").strip()[:120]
    if not model:
        raise ProviderError("The model name is missing.")
    key = str(entry.get("key") or "").strip()[:500]
    if any(c in key for c in "\r\n"):
        raise ProviderError("Invalid key.")
    with _lock:
        config = _load()
        old = next((p for p in config["providers"] if p["id"] == entry.get("id")), None)
        if old and old["id"] == LOCAL["id"] and kind != "local":
            raise ProviderError("The local model entry cannot be turned into something else: add a new one.")
        # The key is valid only for the address it was entered for.
        if not key and old and old.get("base_url") == url:
            key = old.get("key", "")
        item = {
            "id": old["id"] if old else secrets.token_hex(6),
            "kind": kind,
            "base_url": url,
            "model": model,
            "name": str(entry.get("name") or model).strip()[:60],
            "key": key,
        }
        config["providers"] = [item if p["id"] == item["id"] else p for p in config["providers"]] if old else config["providers"] + [item]
        _save(config)
    return item["id"]


def activate(provider_id):
    with _lock:
        config = _load()
        if not any(p["id"] == provider_id for p in config["providers"]):
            raise ProviderError("Model not found.")
        config["active"] = provider_id
        _save(config)


def delete(provider_id):
    if provider_id == LOCAL["id"]:
        raise ProviderError("The local model stays in the list.")
    with _lock:
        config = _load()
        config["providers"] = [p for p in config["providers"] if p["id"] != provider_id]
        if config["active"] == provider_id:
            config["active"] = LOCAL["id"]
        _save(config)


def active(provider_id=None):
    with _lock:
        config = _load()
    wanted = provider_id or config["active"]
    return next((p for p in config["providers"] if p["id"] == wanted), dict(LOCAL))


def adapt(payload, provider):
    """Adatta la richiesta al fornitore."""
    payload = {**payload, "model": provider["model"]}
    if provider["kind"] != "local":
        payload.pop("chat_template_kwargs", None)  # solo llama.cpp lo capisce
        payload.pop("parallel_tool_calls", None)
    if provider["kind"] == "openai" and "max_tokens" in payload:
        payload["max_completion_tokens"] = payload.pop("max_tokens")
    return payload


def open_chat(payload, timeout=120, provider=None):
    """Opens /chat/completions on the active model and returns the HTTP response."""
    provider = provider or active()
    body = adapt(payload, provider)
    headers = {"Content-Type": "application/json"}
    if provider.get("key"):
        headers["Authorization"] = "Bearer " + provider["key"]
    for attempt in range(2):
        request = Request(
            provider["base_url"] + "/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            return _opener.open(request, timeout=timeout)
        except HTTPError as exc:
            detail = exc.read(2000).decode("utf-8", "replace")
            # Some reasoning models reject the temperature: retry without it.
            if attempt == 0 and exc.code == 400 and "temperature" in detail:
                body.pop("temperature", None)
                continue
            if provider.get("key"):
                detail = detail.replace(provider["key"], "***")
            raise ProviderError(f"{provider['name']}: error {exc.code}. {detail[:300]}") from None
        except OSError as exc:
            raise ProviderError(f"{provider['name']} is not responding ({getattr(exc, 'reason', exc)}).") from None


def chat(payload, timeout=120, provider=None):
    with open_chat(payload, timeout, provider) as response:
        return json.loads(response.read())


def test(provider_id):
    reply = chat(
        {
            "messages": [{"role": "user", "content": "Rispondi solo: ok"}],
            "max_tokens": 200,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=60,
        provider=active(provider_id),
    )
    return str(((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or "")[:200]


def handle(body):
    action = body.get("action")
    result = {}
    if action == "save":
        result["id"] = save(body.get("provider") or {})
    elif action == "activate":
        activate(body.get("id"))
    elif action == "delete":
        delete(body.get("id"))
    elif action == "test":
        result["reply"] = test(body.get("id"))
    return {**public(), **result}
