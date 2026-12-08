from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.timeline import TimelineEvent


def create_incident(
    db:Session,
    *,
    source:str,
    external_id:str,
    title:str,
    raw_payload:dict,
)->Incident:
    """Write the case file, the first story line, and the audit row in one transaction.
    flush() sends the incident insert and fills incident.id before the other two rows
    are added. commit() writes all three, or none of them.
    """
    incident = Incident(
        source=source,
        external_id=external_id,
        title=title,
        raw_payload=raw_payload,
        dedup_key=f"{source}:{external_id}",
        status="open",
    )
    db.add(incident)
    db.flush()

    db.add(
        TimelineEvent(
            incident_id=incident.id,
            event_type="received",
            message="Incident received",
        )
    )

    db.add(
        AuditLog(
            incident_id=incident.id,
            actor="system",
            action="incident.created",
            detail={"source": source, "external_id": external_id},
        )
    )
    db.commit()
    db.refresh(incident)
    return incident

def get_incident_by_dedup_key(db:Session,dedup_key:str)->Incident|None:
    return db.query(Incident).filter(Incident.dedup_key==dedup_key).one_or_none()

def attach_slack_channel(db:Session,incident_id,slack_channel_id:str)->Incident| None:
    incident=db.get(Incident,incident_id)
    if incident is None:
        return None
    incident.slack_channel_id=slack_channel_id
    db.add(
        TimelineEvent(
            incident_id=incident.id,
            event_type="slack_channel_created",
            message=f"Slack channel {slack_channel_id}",
        )
    )
    db.add(
        AuditLog(
            incident_id=incident.id,
            actor="system",
            action="slack.channel_attached",
            detail={"slack_channel_id": slack_channel_id},
        )
    )
    db.commit()
    db.refresh(incident)
    return incident

