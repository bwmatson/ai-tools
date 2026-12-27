"""Stand-ins for shared-infra's `shared` package, for a checkout without access to it.

It is a private repository, so CI installs everything but it and needs no key.
Where the real package is installed (a normal `uv sync`), this does nothing.
Only what asr-svc imports is here, behaving as the real one does.
"""

import hmac
import importlib.util
import sys
from types import ModuleType

from fastapi import HTTPException, Request
from pydantic_settings import BaseSettings, SettingsConfigDict


class _AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    api_key: str = ""


def _module(name: str, **members: object) -> ModuleType:
    module = ModuleType(name)
    module.__dict__.update(members)
    sys.modules[name] = module
    parent, _, child = name.rpartition(".")
    if parent:
        setattr(sys.modules[parent], child, module)
    return module


def _stand_in() -> None:
    settings = _AuthSettings()
    _module("shared", __path__=[])
    auth = _module("shared.auth", __path__=[])
    _module("shared.auth.settings", settings=settings)

    def check_api_key(headers, *, header_name: str = "X-Api-Key") -> bool:
        if not settings.api_key:
            return False
        return hmac.compare_digest(headers.get(header_name, ""), settings.api_key)

    def require_api_key(request: Request) -> None:
        # Looked up on the module, as the real one does, so a test can replace it.
        if not auth.check_api_key(request.headers):
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

    auth.check_api_key = check_api_key
    auth.require_api_key = require_api_key
    _module("shared.logging_config", configure_logging=lambda *args, **kwargs: None)
    _module("shared.otel", init_tracer_provider=lambda *args, **kwargs: None)


def _installed() -> bool:
    # Not just "shared": this repo's own shared/ folder imports as an empty one.
    try:
        return importlib.util.find_spec("shared.auth") is not None
    except ModuleNotFoundError:
        return False


if not _installed():
    _stand_in()
