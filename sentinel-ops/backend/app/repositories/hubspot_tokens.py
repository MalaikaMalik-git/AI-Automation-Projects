from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models.hubspot_token import HubSpotToken

ROW_ID =1
REFRESH_EARLY=timedelta(seconds=60)

def save_tokens(db:Session,*,access_token:str,refresh_token:str,expires_in:int)->HubSpotToken:
    """Write the one token row. A second login updates that same row."""
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
    row = db.get(HubSpotToken,ROW_ID)
    if row is None:
        row=HubSpotToken(
            id=ROW_ID,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
        )
        db.add(row)
    else:
        row.access_token=access_token
        row.refresh_token=refresh_token
        row.expires_at=expires_at
    db.commit()
    db.refresh(row)
    return row

def get_tokens(db:Session)->HubSpotToken | None:
    """Get the one token row."""
    return db.get(HubSpotToken,ROW_ID)

def access_token_is_due(row:HubSpotToken)->bool:
    """True when the access token is missing or inside the last minute of its life."""
    if not row.access_token:
        return True
    return row.expires_at <= datetime.now(timezone.utc) + REFRESH_EARLY