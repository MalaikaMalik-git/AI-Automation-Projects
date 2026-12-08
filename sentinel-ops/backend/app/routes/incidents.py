
import uuid
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db import get_db
from app.repositories.incidents import create_incident,attach_slack_channel
from app.models.incident import Incident


router=APIRouter()

class IncidentCreate(BaseModel):
    source:Literal["cloudwatch","datadog"]
    external_id:str
    title:str
    raw_payload:dict

class IncidentRead(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:uuid.UUID
    source:str
    external_id:str
    title:str
    status:str
    dedup_key:str
    slack_channel_id:str|None

class SlackAttach(BaseModel):
    slack_channel_id: str

@router.post("/incidents",response_model=IncidentRead,status_code=201)
def post_incident(payload:IncidentCreate,db:Session=Depends(get_db))->Incident:
    try:
        return create_incident(
            db,
            source=payload.source,
            external_id=payload.external_id,
            title=payload.title,
            raw_payload=payload.raw_payload
            )
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint != "uq_incidents_dedup_key":
            raise
        raise HTTPException(
            status_code=409,
            detail="An incident with this source and external id already exists",
        ) from None

@router.patch("/incidents/{incident_id}/slack",response_model=IncidentRead)
def patch_slack(incident_id:uuid.UUID,payload:SlackAttach,db:Session=Depends(get_db))->Incident:
    incident=attach_slack_channel(db,incident_id,payload.slack_channel_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident
