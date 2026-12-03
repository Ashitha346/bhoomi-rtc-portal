"""agreement_of_sale

Revision ID: 0003_agreement_of_sale
Revises: 0002_cadastral_maps
Create Date: 2026-12-03 22:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0003_agreement_of_sale"
down_revision: Union[str, None] = "0002_cadastral_maps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agreement_of_sale_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("certificate_number", sa.String(length=120), nullable=True),
        sa.Column("certificate_issue_date", sa.String(length=80), nullable=True),
        sa.Column("stamp_duty_amount", sa.String(length=80), nullable=True),
        sa.Column("seller_name", sa.String(length=255), nullable=True),
        sa.Column("buyer_name", sa.String(length=255), nullable=True),
        sa.Column("agreement_date", sa.String(length=80), nullable=True),
        sa.Column("agreement_type", sa.String(length=150), nullable=True),
        sa.Column("village", sa.String(length=200), nullable=True),
        sa.Column("survey_number", sa.String(length=100), nullable=True),
        sa.Column("hissa_number", sa.String(length=100), nullable=True),
        sa.Column("property_extent", sa.String(length=150), nullable=True),
        sa.Column("total_sale_consideration", sa.String(length=120), nullable=True),
        sa.Column("overall_confidence", sa.Float(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("matched_rtc_record_id", sa.String(length=36), nullable=True),
        sa.Column("matched_cadastral_parcel_id", sa.String(length=36), nullable=True),
        sa.Column("matched_landowner_id", sa.String(length=36), nullable=True),
        sa.Column("match_notes", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["matched_rtc_record_id"], ["rtc_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["matched_cadastral_parcel_id"], ["cadastral_parcels.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["matched_landowner_id"], ["rtc_landowners.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id"),
    )
    op.create_index(op.f("ix_agreement_of_sale_records_document_id"), "agreement_of_sale_records", ["document_id"], unique=True)
    op.create_index(op.f("ix_agreement_of_sale_records_certificate_number"), "agreement_of_sale_records", ["certificate_number"], unique=False)
    op.create_index(op.f("ix_agreement_of_sale_records_seller_name"), "agreement_of_sale_records", ["seller_name"], unique=False)
    op.create_index(op.f("ix_agreement_of_sale_records_buyer_name"), "agreement_of_sale_records", ["buyer_name"], unique=False)
    op.create_index(op.f("ix_agreement_of_sale_records_village"), "agreement_of_sale_records", ["village"], unique=False)
    op.create_index(op.f("ix_agreement_of_sale_records_survey_number"), "agreement_of_sale_records", ["survey_number"], unique=False)
    op.create_index("ix_agreement_village_survey", "agreement_of_sale_records", ["village", "survey_number"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_agreement_village_survey", table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_survey_number"), table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_village"), table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_buyer_name"), table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_seller_name"), table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_certificate_number"), table_name="agreement_of_sale_records")
    op.drop_index(op.f("ix_agreement_of_sale_records_document_id"), table_name="agreement_of_sale_records")
    op.drop_table("agreement_of_sale_records")
