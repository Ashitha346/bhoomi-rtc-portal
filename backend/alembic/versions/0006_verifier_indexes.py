"""verifier_indexes

Revision ID: 0006_verifier_indexes
Revises: 0005_uploader_status_indexes
Create Date: 2026-12-08 08:25:00.000000

"""
from typing import Sequence, Union
from alembic import op

revision: str = "0006_verifier_indexes"
down_revision: Union[str, None] = "0005_uploader_status_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_documents_verifier_status",
        "documents",
        ["assigned_verifier_id", "processing_status"],
    )
    op.create_index(
        "ix_verif_hist_verifier_date",
        "verification_history",
        ["verifier_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_verif_hist_verifier_date", table_name="verification_history")
    op.drop_index("ix_documents_verifier_status", table_name="documents")
