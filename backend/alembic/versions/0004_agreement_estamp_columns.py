"""agreement_estamp_columns

Revision ID: 0004_agreement_estamp_columns
Revises: 0003_agreement_of_sale
Create Date: 2026-12-03 23:21:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0004_agreement_estamp_columns"
down_revision: Union[str, None] = "0003_agreement_of_sale"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agreement_of_sale_records", sa.Column("account_reference", sa.String(length=200), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("unique_document_reference", sa.String(length=200), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("purchased_by", sa.String(length=255), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("description_of_document", sa.String(length=255), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("description", sa.String(length=255), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("consideration_price", sa.String(length=120), nullable=True))
    op.add_column("agreement_of_sale_records", sa.Column("stamp_duty_paid_by", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("agreement_of_sale_records", "stamp_duty_paid_by")
    op.drop_column("agreement_of_sale_records", "consideration_price")
    op.drop_column("agreement_of_sale_records", "description")
    op.drop_column("agreement_of_sale_records", "description_of_document")
    op.drop_column("agreement_of_sale_records", "purchased_by")
    op.drop_column("agreement_of_sale_records", "unique_document_reference")
    op.drop_column("agreement_of_sale_records", "account_reference")
