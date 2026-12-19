"""The `X-Api-Key` gate for `/v1/*`, through shared.auth."""

from shared.auth import check_api_key, require_api_key

__all__ = ["check_api_key", "require_api_key"]
