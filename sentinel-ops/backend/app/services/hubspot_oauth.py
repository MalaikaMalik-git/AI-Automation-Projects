import secrets
from urllib.parse import urlencode

import httpx

from app.config import settings

AUTHORIZE_URL = "https://app.hubspot.com/oauth/authorize"
TOKEN_URL = "https://api.hubapi.com/oauth/v1/token"
SCOPES = "oauth crm.objects.companies.read crm.objects.contacts.read"

_pending_states: set[str] = set()


class HubSpotOAuthError(Exception):
    """HubSpot refused the code exchange. The message never includes tokens."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def new_state() -> str:
    """Remember a one-time state value until HubSpot redirects back."""
    state = secrets.token_urlsafe(32)
    _pending_states.add(state)
    return state


def consume_state(state: str | None) -> bool:
    if not state or state not in _pending_states:
        return False
    _pending_states.remove(state)
    return True


def build_authorize_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": settings.hubspot_client_id,
            "redirect_uri": settings.hubspot_redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _token_request(data: dict) -> dict:
    response = httpx.post(
        TOKEN_URL,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20,
    )
    if response.status_code != 200:
        raise HubSpotOAuthError(
            f"HubSpot token request failed with HTTP {response.status_code}",
            status_code=response.status_code,
        )
    payload = response.json()
    if "access_token" not in payload:
        raise HubSpotOAuthError("HubSpot response did not include an access token")
    return payload


def exchange_code(code: str) -> dict:
    """Trade the one-time code for tokens. Caller must not log the result."""
    payload = _token_request(
        {
            "grant_type": "authorization_code",
            "client_id": settings.hubspot_client_id,
            "client_secret": settings.hubspot_client_secret,
            "redirect_uri": settings.hubspot_redirect_uri,
            "code": code,
        }
    )
    if "refresh_token" not in payload:
        raise HubSpotOAuthError("HubSpot response did not include a refresh token")
    return payload


def refresh_access_token(refresh_token: str) -> dict:
    """Ask HubSpot for a new access token. The refresh token stays on the server."""
    return _token_request(
        {
            "grant_type": "refresh_token",
            "client_id": settings.hubspot_client_id,
            "client_secret": settings.hubspot_client_secret,
            "refresh_token": refresh_token,
        }
    )