"""API key checking (constant-time comparison)."""

import hmac


def check_api_key(headers: dict, valid_keys) -> bool:
    supplied = headers.get("X-API-Key", "")
    return any(hmac.compare_digest(supplied, key) for key in valid_keys)
