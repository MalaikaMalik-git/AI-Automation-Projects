from sqlalchemy.orm import Session
from app.models.incident import Incident
from app.services.dedup import claim,release
from app.repositories.incidents import create_incident,get_incident_by_dedup_key
import json
from sqlalchemy.exc import IntegrityError

class BadAlarm(Exception):
    """The body was signed, and it is not a usable alarm."""

class AlarmInProgress(Exception):
    """Another request already holds the lock and has not committed yet."""

def ingest(db:Session,source:str,external_id:str, title:str,payload:dict)->tuple[Incident,bool]:
    """Return (incident, created). created is False when this alarm was already stored."""
    #this is for that error when redis claims the incident , 
    #if it is duplicate then it will check db ,
    #if db does not have that incident , 
    #it means request is in progress"""

    first =claim(source,external_id)
    if not first:
        existing=get_incident_by_dedup_key(db,f"{source}:{external_id}")
        if existing is None:
            raise AlarmInProgress("This alarm is already being stored")
        return existing,False
    
    try:
        #"""try to create incident if success then return"""
        incident=create_incident(db,source=source,external_id=external_id,title=title,raw_payload=payload)
        return incident,True
        #if db contrainst error , then checks for if it is duplicate, if yes then it returns existing one 
        #if not then its some other db contraint missing , it will release the lock so caller can try again same incident and raises the error
        
    except IntegrityError:
        db.rollback()
        existing=get_incident_by_dedup_key(db,f"{source}:{external_id}")
        if existing is None:
            release(source,external_id)
            raise
        return existing,False
        #"""if db becomes unavailable , it will release the lock so caller can try again"""
    except Exception:
        release(source,external_id)
        raise

def ingest_cloudwatch(db:Session,body:bytes)->tuple[Incident,bool]:
    payload=_load(body)
    arn=payload.get("AlarmArn")
    when=payload.get("StateChangeTime")
    if not arn or not when:
        raise BadAlarm("CloudWatch alarm needs AlarmArn and StateChangeTime")
    title=str(payload.get("AlarmName") or "CloudWatch alarm")
    return ingest(db,"cloudwatch",f"{arn}|{when}",title,payload)

def ingest_datadog(db:Session,body:bytes)->tuple[Incident,bool]:
    payload=_load(body)
    external_id=payload.get("id") or payload.get("alert_id")
    if not external_id:
        raise BadAlarm("Datadog alert needs id or alert_id")
    title=str(payload.get("title") or "Datadog alert")
    return ingest(db,"datadog",str(external_id),title,payload)

def _load(body:bytes)->dict:
    try:
        payload=json.loads(body)
    except json.JSONDecodeError as exc:
        raise BadAlarm("Body is not JSON") from exc
    if not isinstance(payload,dict):
        raise BadAlarm("Body must be a JSON object")
    return payload


    

