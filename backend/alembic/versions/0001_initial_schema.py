"""initial_schema

Revision ID: 0001_initial_schema
Revises: 
Create Date: 2026-11-21 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '0001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    # 1. employees
    op.create_table(
        'employees',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('employee_id', sa.String(length=50), nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='ACTIVE'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id')
    )
    op.create_index('ix_employees_employee_id', 'employees', ['employee_id'])

    # 2. documents
    op.create_table(
        'documents',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_type', sa.String(length=50), nullable=False, server_default='RTC'),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('storage_path', sa.String(length=500), nullable=False),
        sa.Column('file_hash', sa.String(length=64), nullable=False),
        sa.Column('mime_type', sa.String(length=100), nullable=False),
        sa.Column('file_size', sa.BigInteger(), nullable=False),
        sa.Column('uploaded_by_id', sa.String(length=36), nullable=False),
        sa.Column('assigned_verifier_id', sa.String(length=36), nullable=True),
        sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('processing_status', sa.String(length=50), nullable=False, server_default='UPLOADED'),
        sa.Column('verification_status', sa.String(length=50), nullable=False, server_default='PENDING_VERIFICATION'),
        sa.Column('uploaded_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['uploaded_by_id'], ['employees.id']),
        sa.ForeignKeyConstraint(['assigned_verifier_id'], ['employees.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_documents_uploaded_by_id', 'documents', ['uploaded_by_id'])
    op.create_index('ix_documents_assigned_verifier_id', 'documents', ['assigned_verifier_id'])
    op.create_index('ix_documents_processing_status', 'documents', ['processing_status'])
    op.create_index('ix_documents_verification_status', 'documents', ['verification_status'])
    op.create_index('ix_documents_uploader_date', 'documents', ['uploaded_by_id', 'uploaded_at'])
    op.create_index('ix_documents_status_composite', 'documents', ['processing_status', 'verification_status'])

    # 3. processing_jobs
    op.create_table(
        'processing_jobs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING'),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('max_attempts', sa.Integer(), nullable=False, server_default='3'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('scheduled_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_processing_jobs_document_id', 'processing_jobs', ['document_id'])
    op.create_index('ix_processing_jobs_status', 'processing_jobs', ['status'])
    op.create_index('ix_processing_jobs_queue', 'processing_jobs', ['status', 'scheduled_at'])

    # 4. ocr_results
    op.create_table(
        'ocr_results',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('page_number', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('raw_text', sa.Text(), nullable=False),
        sa.Column('bounding_boxes', sa.JSON(), nullable=True),
        sa.Column('detected_language', sa.String(length=20), nullable=True),
        sa.Column('overall_confidence', sa.Float(), nullable=True),
        sa.Column('ocr_engine', sa.String(length=50), nullable=False, server_default='PaddleOCR'),
        sa.Column('processed_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ocr_results_document_id', 'ocr_results', ['document_id'])
    op.create_index('ix_ocr_results_doc_page', 'ocr_results', ['document_id', 'page_number'])

    # 5. rtc_records
    op.create_table(
        'rtc_records',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('survey_number', sa.String(length=100), nullable=True),
        sa.Column('hissa_number', sa.String(length=100), nullable=True),
        sa.Column('total_acres', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('total_guntas', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('village', sa.String(length=200), nullable=True),
        sa.Column('hobli', sa.String(length=200), nullable=True),
        sa.Column('taluk', sa.String(length=200), nullable=True),
        sa.Column('mutation_number', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id')
    )
    op.create_index('ix_rtc_records_document_id', 'rtc_records', ['document_id'])
    op.create_index('ix_rtc_records_location', 'rtc_records', ['village', 'taluk'])

    # 6. rtc_landowners
    op.create_table(
        'rtc_landowners',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('rtc_record_id', sa.String(length=36), nullable=False),
        sa.Column('owner_name', sa.String(length=255), nullable=False),
        sa.Column('extent_acres', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('extent_guntas', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('sequence_no', sa.Integer(), nullable=False, server_default='1'),
        sa.ForeignKeyConstraint(['rtc_record_id'], ['rtc_records.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_rtc_landowners_rtc_record_id', 'rtc_landowners', ['rtc_record_id'])

    # 7. rtc_crops
    op.create_table(
        'rtc_crops',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('rtc_record_id', sa.String(length=36), nullable=False),
        sa.Column('crop_name', sa.String(length=255), nullable=False),
        sa.Column('cultivated_acres', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('cultivated_guntas', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('season', sa.String(length=50), nullable=True),
        sa.ForeignKeyConstraint(['rtc_record_id'], ['rtc_records.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_rtc_crops_rtc_record_id', 'rtc_crops', ['rtc_record_id'])

    # 8. document_fields
    op.create_table(
        'document_fields',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('field_key', sa.String(length=100), nullable=False),
        sa.Column('extracted_value', sa.Text(), nullable=True),
        sa.Column('normalized_value', sa.Text(), nullable=True),
        sa.Column('corrected_value', sa.Text(), nullable=True),
        sa.Column('ocr_confidence', sa.Float(), nullable=True),
        sa.Column('validation_confidence', sa.Float(), nullable=True),
        sa.Column('requires_human_review', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('bbox', sa.JSON(), nullable=True),
        sa.Column('page_number', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_document_fields_document_id', 'document_fields', ['document_id'])
    op.create_index('ix_document_fields_requires_human_review', 'document_fields', ['requires_human_review'])
    op.create_index('ix_doc_fields_doc_key', 'document_fields', ['document_id', 'field_key'])

    # 9. verification_history
    op.create_table(
        'verification_history',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.String(length=36), nullable=False),
        sa.Column('verifier_id', sa.String(length=36), nullable=False),
        sa.Column('field_key', sa.String(length=100), nullable=True),
        sa.Column('previous_value', sa.Text(), nullable=True),
        sa.Column('new_value', sa.Text(), nullable=True),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id']),
        sa.ForeignKeyConstraint(['verifier_id'], ['employees.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_verification_history_document_id', 'verification_history', ['document_id'])
    op.create_index('ix_verification_history_verifier_id', 'verification_history', ['verifier_id'])
    op.create_index('ix_verif_hist_doc_date', 'verification_history', ['document_id', 'created_at'])

    # 10. audit_logs
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('employee_id', sa.String(length=36), nullable=True),
        sa.Column('employee_code_attempted', sa.String(length=50), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('ip_address', sa.String(length=100), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_audit_logs_employee_id', 'audit_logs', ['employee_id'])
    op.create_index('ix_audit_logs_employee_code_attempted', 'audit_logs', ['employee_code_attempted'])
    op.create_index('ix_audit_logs_action', 'audit_logs', ['action'])
    op.create_index('ix_audit_logs_action_date', 'audit_logs', ['action', 'created_at'])


def downgrade() -> None:
    op.drop_table('audit_logs')
    op.drop_table('verification_history')
    op.drop_table('document_fields')
    op.drop_table('rtc_crops')
    op.drop_table('rtc_landowners')
    op.drop_table('rtc_records')
    op.drop_table('ocr_results')
    op.drop_table('processing_jobs')
    op.drop_table('documents')
    op.drop_table('employees')
