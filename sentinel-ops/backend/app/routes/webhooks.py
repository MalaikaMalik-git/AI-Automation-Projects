from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.security.hmac import verify_signature
from app.services.ingestion import AlarmInProgress, BadAlarm, ingest_cloudwatch, ingest_datadog
from app.models.incident import Incident


router=APIRouter()

def _result(incident:Incident , created:bool)->JSONResponse:
    return JSONResponse(
        status_code=201 if created else 200,
        content={
            "created":created,
            "id":str(incident.id),
            "dedup_key":incident.dedup_key,
            "title":incident.title,
            "slack_channel_id":incident.slack_channel_id,

        },
    )


async def _receive(request:Request, secret:str, signature:str|None , db:Session,ingest):
    body=await request.body()
    if not verify_signature(secret,body,signature):
        raise HTTPException(status_code=401, detail="Invalid signature")
    try:
        incident,created=ingest(db,body)
    except BadAlarm as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except AlarmInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return _result(incident,created)


@router.post("/webhook/cloudwatch")
async def cloudwatch_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_sentinel_signature: str | None = Header(default=None),
):
    return await _receive(
        request,
        settings.cloudwatch_webhook_secret,
        x_sentinel_signature,
        db,
        ingest_cloudwatch,
    )

@router.post("/webhook/datadog")
async def datadog_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_sentinel_signature: str | None = Header(default=None),
):
    return await _receive(
        request,
        settings.datadog_webhook_secret,
        x_sentinel_signature,
        db,
        ingest_datadog,
    )