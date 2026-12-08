"""store the one HubSpot token row
Revision ID: 002_hubspot_tokens
Revises: 001_incidents
Create Date: 2026-11-18
"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "002_hubspot_tokens"
down_revision: str | None = "001_incidents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade()->None:
    op.create_table(
        "hubspot_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )

def downgrade()->None:
    op.drop_table("hubspot_tokens")