"""Explicit provider configuration; no key discovery or implicit model requests."""
import os
from urllib.parse import urlparse

from .core import EnvironmentFault
from .harness import OpenAICompatible


def backend(provider, model_id, base_url=None, key_env=None):
    if provider not in ("modelscope", "openai"):
        raise ValueError("provider must be modelscope or openai")
    base_url = base_url or ("https://api-inference.modelscope.cn/v1" if provider == "modelscope" else "https://api.openai.com/v1")
    if not base_url.rstrip("/").endswith("/v1"):
        raise ValueError("base URL must end in /v1")
    key_env = key_env or ("MODELSCOPE_API_TOKEN" if provider == "modelscope" else "W2B_API_KEY")
    key = os.environ.get(key_env)
    if not key and urlparse(base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise EnvironmentFault("required API key environment variable is not configured; no request was sent")
    return OpenAICompatible(base_url.rstrip("/") + "/chat/completions", model_id, key)
