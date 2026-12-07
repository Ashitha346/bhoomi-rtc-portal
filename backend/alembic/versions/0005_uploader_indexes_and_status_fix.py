"""uploader_indexes_and_status_fix

Revision ID: 0005_uploader_indexes_and_status_fix
Revises: 0004_agreement_estamp_columns
Create Date: 2026-12-07 17:22:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0005_uploader_status_indexes"
down_revision: Union[str, None] = "0004_agreement_estamp_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_documents_uploader_type_date",
        "documents",
        ["uploaded_by_id", "document_type", "uploaded_at"],
    )
    op.create_index(
        "ix_documents_uploader_status_date",
        "documents",
        ["uploaded_by_id", "processing_status", "uploaded_at"],
    )
    # Fix legacy rows where failed or pre-verification documents showed PENDING_VERIFICATION
    op.execute(
        "UPDATE documents SET verification_status = 'FAILED' "
        "WHERE processing_status IN ('PROCESSING_FAILED', 'REUPLOAD_REQUIRED') "
        "AND verification_status = 'PENDING_VERIFICATION'"
    )
    op.execute(
        "UPDATE documents SET verification_status = 'NOT_STARTED' "
        "WHERE processing_status IN ('UPLOADED', 'VALIDATING', 'OCR_PENDING', 'OCR_PROCESSING', 'EXTRACTION_COMPLETED') "
        "AND verification_status = 'PENDING_VERIFICATION'"
    )


def downgrade() -> None:
    op.drop_index("ix_documents_uploader_status_date", table_name="documents")
    op.drop_index("ix_documents_uploader_type_date", table_name="documents")
