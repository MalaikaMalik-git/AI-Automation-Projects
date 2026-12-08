from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.repositories.company_services import services_by_company
from app.repositories.hubspot_tokens import save_tokens
from app.services.hubspot_crm import (
    HubSpotApiError,
    HubSpotAuthRevoked,
    HubSpotNotConnected,
    HubSpotRateLimited,
    access_token,
    list_companies,
    list_contacts,
)
from app.services.hubspot_oauth import (
    HubSpotOAuthError,
    build_authorize_url,
    consume_state,
    exchange_code,
    new_state,
)

router = APIRouter()

HUBSPOT_ERRORS = (HubSpotNotConnected, HubSpotAuthRevoked, HubSpotRateLimited, HubSpotApiError)


def _configured() -> None:
    if not settings.hubspot_client_id or not settings.hubspot_client_secret:
        raise HTTPException(status_code=500, detail="HubSpot client ID or secret not configured")


def _http_error(exc: Exception) -> HTTPException:
    status = {
        HubSpotNotConnected: 404,
        HubSpotAuthRevoked: 401,
        HubSpotRateLimited: 503,
    }.get(type(exc), 502)
    return HTTPException(status_code=status, detail=str(exc))


@router.get("/oauth/hubspot/start")
def hubspot_start() -> RedirectResponse:
    _configured()
    state = new_state()
    return RedirectResponse(build_authorize_url(state))


@router.get("/oauth/hubspot/callback")
def hubspot_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    if error:
        raise HTTPException(status_code=400, detail=f"HubSpot returned {error}")
    if not consume_state(state):
        raise HTTPException(status_code=400, detail="OAuth state did not match. Open /oauth/hubspot/start again.")
    if not code:
        raise HTTPException(status_code=400, detail="HubSpot did not send a code")
    try:
        tokens = exchange_code(code)
    except HubSpotOAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    save_tokens(
        db,
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        expires_in=int(tokens.get("expires_in") or 0),
    )
    return {
        "connected": True,
        "expires_in": tokens.get("expires_in"),
        "has_refresh_token": bool(tokens.get("refresh_token")),
    }


@router.get("/hubspot/token")
def hubspot_token(db: Session = Depends(get_db)) -> dict:
    """Return whether a usable access token exists. Never return the token itself."""
    try:
        row, refreshed = access_token(db)
    except HUBSPOT_ERRORS as exc:
        raise _http_error(exc) from None
    return {
        "connected": True,
        "refreshed": refreshed,
        "expires_at": row.expires_at.isoformat(),
    }


@router.get("/hubspot/companies")
def hubspot_companies(db: Session = Depends(get_db)) -> dict:
    """Each HubSpot company with its contacts and the service names we mapped to it."""
    try:
        _, refreshed = access_token(db)
        companies = list_companies(db)
        contacts = list_contacts(db)
    except HUBSPOT_ERRORS as exc:
        raise _http_error(exc) from None

    services = services_by_company(db, [company["id"] for company in companies])
    people: dict[str, list[dict]] = {company["id"]: [] for company in companies}
    for contact in contacts:
        for company_id in contact["company_ids"]:
            if company_id in people:
                people[company_id].append(
                    {"id": contact["id"], "name": contact["name"], "email": contact["email"]}
                )

    return {
        "refreshed": refreshed,
        "count": len(companies),
        "companies": [
            {
                **company,
                "services": services.get(company["id"], []),
                "contacts": people[company["id"]],
            }
            for company in companies
        ],
    }