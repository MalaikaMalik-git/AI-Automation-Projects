import time

import httpx
from sqlalchemy.orm import Session

from app.models.hubspot_token import HubSpotToken
from app.repositories.hubspot_tokens import access_token_is_due, get_tokens, save_tokens
from app.services.hubspot_oauth import HubSpotOAuthError, refresh_access_token

API_BASE = "https://api.hubapi.com"
PAGE_SIZE = 100
MAX_PAGES = 20
MAX_RETRY_WAIT = 10


class HubSpotNotConnected(Exception):
    """No token row yet. Someone has to approve the app in the browser."""


class HubSpotAuthRevoked(Exception):
    """HubSpot refused the refresh token. Only a new browser approval fixes it."""


class HubSpotRateLimited(Exception):
    """HubSpot answered 429 on the request and on its one retry."""


class HubSpotApiError(Exception):
    """HubSpot answered with an error that is not auth and not rate limit."""


def access_token(db: Session, *, force: bool = False) -> tuple[HubSpotToken, bool]:
    """Return the token row and whether it was refreshed. Refresh happens before HubSpot rejects us."""
    row = get_tokens(db)
    if row is None or not row.refresh_token:
        raise HubSpotNotConnected("HubSpot is not connected. Open /oauth/hubspot/start.")
    if not force and not access_token_is_due(row):
        return row, False
    try:
        tokens = refresh_access_token(row.refresh_token)
    except HubSpotOAuthError as exc:
        if exc.status_code in (400, 401):
            raise HubSpotAuthRevoked("HubSpot refused the refresh token. Open /oauth/hubspot/start again.") from None
        raise HubSpotApiError(str(exc)) from None
    row = save_tokens(
        db,
        access_token=tokens["access_token"],
        refresh_token=tokens.get("refresh_token") or row.refresh_token,
        expires_in=int(tokens.get("expires_in") or 0),
    )
    return row, True


def _retry_wait(response: httpx.Response) -> float:
    try:
        seconds = float(response.headers.get("Retry-After", "1"))
    except ValueError:
        seconds = 1.0
    return min(max(seconds, 0.5), MAX_RETRY_WAIT)


def _get(db: Session, path: str, params: dict) -> dict:
    """One HubSpot GET. A 429 waits and retries once. A 401 refreshes and retries once. Never more."""
    row, _ = access_token(db)
    rate_retry_used = False
    auth_retry_used = False
    while True:
        response = httpx.get(
            f"{API_BASE}{path}",
            params=params,
            headers={"Authorization": f"Bearer {row.access_token}"},
            timeout=20,
        )
        if response.status_code == 200:
            return response.json()
        if response.status_code == 429:
            if rate_retry_used:
                raise HubSpotRateLimited("HubSpot rate limit hit twice. Try again in a minute.")
            rate_retry_used = True
            time.sleep(_retry_wait(response))
            continue
        if response.status_code == 401:
            if auth_retry_used:
                raise HubSpotAuthRevoked("HubSpot rejected a fresh access token. Open /oauth/hubspot/start again.")
            auth_retry_used = True
            row, _ = access_token(db, force=True)
            continue
        raise HubSpotApiError(f"HubSpot {path} failed with HTTP {response.status_code}")


def _list_objects(db: Session, object_type: str, params: dict) -> list[dict]:
    results: list[dict] = []
    after: str | None = None
    for _ in range(MAX_PAGES):
        page_params = {**params, "limit": PAGE_SIZE}
        if after:
            page_params["after"] = after
        payload = _get(db, f"/crm/v3/objects/{object_type}", page_params)
        results.extend(payload.get("results", []))
        after = payload.get("paging", {}).get("next", {}).get("after")
        if not after:
            break
    return results


def list_companies(db: Session) -> list[dict]:
    rows = _list_objects(db, "companies", {"properties": "name,domain", "archived": "false"})
    companies = []
    for item in rows:
        props = item.get("properties") or {}
        companies.append(
            {
                "id": str(item["id"]),
                "name": props.get("name") or "",
                "domain": props.get("domain") or "",
            }
        )
    return companies


def list_contacts(db: Session) -> list[dict]:
    rows = _list_objects(
        db,
        "contacts",
        {"properties": "firstname,lastname,email", "associations": "companies", "archived": "false"},
    )
    contacts = []
    for item in rows:
        props = item.get("properties") or {}
        name = " ".join(part for part in (props.get("firstname"), props.get("lastname")) if part)
        links = item.get("associations", {}).get("companies", {}).get("results", [])
        contacts.append(
            {
                "id": str(item["id"]),
                "name": name,
                "email": props.get("email") or "",
                "company_ids": sorted({str(link["id"]) for link in links}),
            }
        )
    return contacts