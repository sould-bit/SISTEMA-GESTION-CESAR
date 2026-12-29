"""Add CRM loyalty/promotions, order discounts, and Wompi payment_config

Revision ID: c002_crm_promotions_and_wompi
Revises: c001_company_modules
Create Date: 2026-12-29 15:35:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "c002_crm_promotions_and_wompi"
down_revision: Union[str, Sequence[str], None] = "c001_company_modules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column("payment_config", sa.JSON(), nullable=True),
    )
    op.add_column(
        "customers",
        sa.Column("loyalty_points", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "customers",
        sa.Column("tags", sa.String(length=255), nullable=True),
    )
    op.create_table(
        "promotions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("discount_type", sa.String(length=20), nullable=False, server_default="percentage"),
        sa.Column("discount_value", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("min_order_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("max_discount_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("target_segment", sa.String(length=30), nullable=False, server_default="all"),
        sa.Column("min_loyalty_orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("usage_limit", sa.Integer(), nullable=True),
        sa.Column("times_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("company_id", "code", name="uq_promotion_code_company"),
    )
    op.create_index("ix_promotions_company_id", "promotions", ["company_id"])
    op.create_index("ix_promotions_code", "promotions", ["code"])
    op.create_index("idx_promotions_company_active", "promotions", ["company_id", "is_active"])

    op.add_column(
        "orders",
        sa.Column("discount_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
    )
    op.add_column(
        "orders",
        sa.Column("promotion_id", sa.Integer(), sa.ForeignKey("promotions.id"), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("discount_code", sa.String(length=50), nullable=True),
    )
    op.create_index("ix_orders_promotion_id", "orders", ["promotion_id"])


def downgrade() -> None:
    op.drop_index("ix_orders_promotion_id", table_name="orders")
    op.drop_column("orders", "discount_code")
    op.drop_column("orders", "promotion_id")
    op.drop_column("orders", "discount_total")

    op.drop_index("idx_promotions_company_active", table_name="promotions")
    op.drop_index("ix_promotions_code", table_name="promotions")
    op.drop_index("ix_promotions_company_id", table_name="promotions")
    op.drop_table("promotions")

    op.drop_column("customers", "tags")
    op.drop_column("customers", "loyalty_points")
    op.drop_column("companies", "payment_config")
