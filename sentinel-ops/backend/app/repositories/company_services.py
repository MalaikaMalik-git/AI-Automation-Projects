from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.company_service import CompanyService

def services_by_company(db:Session, company_ids:list[str])->dict[str,list[str]]:
    """Service names for each company id. A company with no rows is simply absent."""
    if not company_ids:
        return {}
    rows=db.scalars(
        select(CompanyService)
        .where(CompanyService.hubspot_company_id.in_(company_ids))
        .order_by(CompanyService.service_name)
    ).all()
    mapped:dict[str,list[str]]={}
    for row in rows:
        mapped.setdefault(row.hubspot_company_id,[]).append(row.service_name)
    return mapped