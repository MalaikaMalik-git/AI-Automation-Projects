"""map HubSpot companies to our services

Revision ID: 003_company_services
Revises: 002_hubspot_tokens
Create Date: 2026-11-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003_company_services"
down_revision: str | None = "002_hubspot_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_services",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hubspot_company_id", sa.String(length=32), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("service_name", sa.String(length=128), nullable=False),
        sa.UniqueConstraint("hubspot_company_id", "service_name", name="uq_company_services_company_service"),
    )
    op.create_index(
        "ix_company_services_hubspot_company_id",
        "company_services",
        ["hubspot_company_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_company_services_hubspot_company_id", table_name="company_services")
    op.drop_table("company_services")