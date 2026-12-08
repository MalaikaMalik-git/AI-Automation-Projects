from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CompanyService(Base):
    """One HubSpot company depends on one of our services. A company can have many rows."""

    __tablename__ = "company_services"
    __table_args__ = (
        UniqueConstraint("hubspot_company_id", "service_name", name="uq_company_services_company_service"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hubspot_company_id: Mapped[str] = mapped_column(String(32), index=True)
    company_name: Mapped[str] = mapped_column(String(255))
    service_name: Mapped[str] = mapped_column(String(128))