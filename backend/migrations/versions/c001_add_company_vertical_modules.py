"""Add business_type and enabled_modules to companies

Revision ID: c001_company_modules
Revises: 9ca592b555ad
Create Date: 2026-12-29 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "c001_company_modules"
down_revision: Union[str, Sequence[str], None] = "9ca592b555ad"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column(
            "business_type",
            sa.String(length=50),
            nullable=False,
            server_default="restaurant",
        ),
    )
    op.add_column(
        "companies",
        sa.Column("enabled_modules", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("companies", "enabled_modules")
    op.drop_column("companies", "business_type")
