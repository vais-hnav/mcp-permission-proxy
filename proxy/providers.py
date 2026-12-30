"""Model endpoints and credential handling for the proxy client and lab."""

import getpass
import json
import os
import sys
import warnings
from dataclasses import dataclass, field

import httpx2

# Prefixes are explicit so a model name never selects a different provider's secret.
PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "deepseek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY"),
    "ollama": ("http://127.0.0.1:11434/v1", None),
}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class ProviderError(Exception):
    """Only fixed, user-safe diagnostics belong here. Never include a response body."""


class ConsentRequired(ProviderError):
    """A real input would leave the host without explicit permission."""


@dataclass(frozen=True)
class Endpoint:
    provider: str
    model: str
    base: str
    key_env: str | None

    @property
    def anthropic(self) -> bool:
        return self.provider == "anthropic"

    @property
    def url(self) -> str:
        return self.base + ("/messages" if self.anthropic else "/chat/completions")


def endpoint(model: str, base_url: str | None) -> Endpoint:
    if base_url is not None:
        try:
            url = httpx2.URL(base_url)
        except (ValueError, httpx2.InvalidURL):
            raise ProviderError("Invalid API base URL.") from None
        if (
            not url.host
            or url.userinfo
            or "?" in base_url
            or "#" in base_url
            or any(c.isspace() or c == "\\" for c in base_url)
            or not (url.scheme == "https" or (url.scheme == "http" and url.host in LOOPBACK))
        ):
            raise ProviderError(
                "Use an HTTPS API base without credentials, query or fragment. "
                "HTTP is allowed only on loopback."
            )
        # Custom servers may require model IDs containing slashes. Preserve the full ID.
        provider, base, env = "custom", str(url).rstrip("/"), "MCP_LAB_API_KEY"
    else:
        provider, sep, identifier = model.partition("/")
        if not sep:
            provider, identifier = "openai", model
        if provider not in PROVIDERS:
            raise ProviderError("Unknown provider prefix. See --help or supply --base-url.")
        base, env = PROVIDERS[provider]
        model = identifier
    if not model or len(model) > 256 or not model.isprintable() or model.strip() != model:
        raise ProviderError("Supply a valid model ID.")
    return Endpoint(provider, model, base, env)


def read_key(target: Endpoint, stdin: bool, file_key: str = "", *, use_shell: bool = True) -> str:
    if stdin:
        if sys.stdin.isatty():
            raise ProviderError("Pipe a key to --api-key-stdin or omit it for the hidden prompt.")
        key = sys.stdin.readline().rstrip("\r\n")
    else:
        key = file_key
        if use_shell and target.key_env:
            key = os.environ.get(target.key_env, key)
        if not key and httpx2.URL(target.base).host in LOOPBACK:
            return ""
        if not key:
            if not sys.stdin.isatty():
                raise ProviderError(f"Set {target.key_env} or use --api-key-stdin.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                try:
                    key = getpass.getpass(f"API key for {httpx2.URL(target.base).host}: ")
                except (getpass.GetPassWarning, EOFError, OSError):
                    raise ProviderError(
                        "Cannot read a hidden API key. Use --api-key-stdin."
                    ) from None
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise ProviderError("Expected a non-empty API key without whitespace.")
    return key


@dataclass(frozen=True)
class API:
    target: Endpoint
    key: str = field(repr=False)

    async def post(self, client: httpx2.AsyncClient, payload: dict) -> dict:
        if self.target.anthropic:
            headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
        else:
            headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            async with client.stream(
                "POST", self.target.url, json=payload, headers=headers, follow_redirects=False
            ) as response:
                if not response.is_success:
                    hint = {
                        401: "Check the API key.",
                        403: "Check model access.",
                        404: "Check the model ID and API base URL.",
                        429: "Check the provider's rate and usage limits.",
                    }.get(response.status_code, "Check the model and tool support.")
                    raise ProviderError(f"Provider returned HTTP {response.status_code}. {hint}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > 1_048_576:
                        raise ProviderError("Provider response exceeded 1 MiB.")
                    body.extend(chunk)
            data = json.loads(body)
        except httpx2.HTTPError:
            raise ProviderError(
                "Could not reach the model API. Check the URL, TLS and network."
            ) from None
        except (ValueError, RecursionError):
            raise ProviderError("Expected a JSON response from the model API.") from None
        if not isinstance(data, dict) or data.get("error"):
            raise ProviderError("The provider returned an error or an invalid response.")
        if self.key and self.key in json.dumps(data, ensure_ascii=False):
            raise ProviderError("Provider echoed the API key. Response discarded.")
        return data
