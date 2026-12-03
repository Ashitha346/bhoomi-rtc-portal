"""cadastral_maps

Revision ID: 0002_cadastral_maps
Revises: 0001_initial_schema
Create Date: 2026-12-03 19:50:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_cadastral_maps"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cadastral_maps",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("district", sa.String(length=200), nullable=True),
        sa.Column("taluk", sa.String(length=200), nullable=True),
        sa.Column("hobli", sa.String(length=200), nullable=True),
        sa.Column("village", sa.String(length=200), nullable=True),
        sa.Column("scale_text", sa.String(length=120), nullable=True),
        sa.Column("north_arrow_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("north_orientation_deg", sa.Float(), nullable=True),
        sa.Column("coordinate_system", sa.String(length=50), nullable=False, server_default="IMAGE_LOCAL"),
        sa.Column("image_width", sa.Integer(), nullable=True),
        sa.Column("image_height", sa.Integer(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parcel_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("overall_confidence", sa.Float(), nullable=True),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.Column("geometry_confidence", sa.Float(), nullable=True),
        sa.Column("boundary_extraction_status", sa.String(length=40), nullable=False, server_default="UNRELIABLE"),
        sa.Column("geojson_feature_collection", sa.JSON(), nullable=True),
        sa.Column("roads", sa.JSON(), nullable=True),
        sa.Column("water_bodies", sa.JSON(), nullable=True),
        sa.Column("annotations", sa.JSON(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=True),
        sa.Column("processing_metrics", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id"),
    )
    op.create_index("ix_cadastral_maps_document_id", "cadastral_maps", ["document_id"])
    op.create_index("ix_cadastral_maps_location", "cadastral_maps", ["village", "taluk"])

    op.create_table(
        "cadastral_parcels",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("cadastral_map_id", sa.String(length=36), nullable=False),
        sa.Column("parcel_index", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("survey_number", sa.String(length=100), nullable=True),
        sa.Column("hissa_number", sa.String(length=100), nullable=True),
        sa.Column("label_text", sa.String(length=255), nullable=True),
        sa.Column("area_text", sa.String(length=120), nullable=True),
        sa.Column("area_acres", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("area_guntas", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("pixel_area", sa.Float(), nullable=True),
        sa.Column("perimeter_px", sa.Float(), nullable=True),
        sa.Column("geometry_geojson", sa.JSON(), nullable=True),
        sa.Column("geometry_wkt", sa.Text(), nullable=True),
        sa.Column("centroid", sa.JSON(), nullable=True),
        sa.Column("bbox", sa.JSON(), nullable=True),
        sa.Column("ocr_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("geometry_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("is_valid_geometry", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("validation_notes", sa.Text(), nullable=True),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("adjacent_features", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["cadastral_map_id"], ["cadastral_maps.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cadastral_parcels_cadastral_map_id", "cadastral_parcels", ["cadastral_map_id"])
    op.create_index("ix_cadastral_parcels_survey_number", "cadastral_parcels", ["survey_number"])
    op.create_index("ix_cadastral_parcels_requires_human_review", "cadastral_parcels", ["requires_human_review"])
    op.create_index("ix_cadastral_parcels_survey", "cadastral_parcels", ["cadastral_map_id", "survey_number"])

    op.create_table(
        "rtc_cadastral_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("rtc_document_id", sa.String(length=36), nullable=False),
        sa.Column("cadastral_document_id", sa.String(length=36), nullable=False),
        sa.Column("matched_parcel_id", sa.String(length=36), nullable=True),
        sa.Column("match_status", sa.String(length=40), nullable=False),
        sa.Column("match_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("comparison_summary", sa.JSON(), nullable=True),
        sa.Column("created_by_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["rtc_document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["cadastral_document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["matched_parcel_id"], ["cadastral_parcels.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["employees.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rtc_cadastral_links_rtc_document_id", "rtc_cadastral_links", ["rtc_document_id"])
    op.create_index("ix_rtc_cadastral_links_cadastral_document_id", "rtc_cadastral_links", ["cadastral_document_id"])
    op.create_index("ix_rtc_cadastral_pair", "rtc_cadastral_links", ["rtc_document_id", "cadastral_document_id"])


def downgrade() -> None:
    op.drop_index("ix_rtc_cadastral_pair", table_name="rtc_cadastral_links")
    op.drop_index("ix_rtc_cadastral_links_cadastral_document_id", table_name="rtc_cadastral_links")
    op.drop_index("ix_rtc_cadastral_links_rtc_document_id", table_name="rtc_cadastral_links")
    op.drop_table("rtc_cadastral_links")

    op.drop_index("ix_cadastral_parcels_survey", table_name="cadastral_parcels")
    op.drop_index("ix_cadastral_parcels_requires_human_review", table_name="cadastral_parcels")
    op.drop_index("ix_cadastral_parcels_survey_number", table_name="cadastral_parcels")
    op.drop_index("ix_cadastral_parcels_cadastral_map_id", table_name="cadastral_parcels")
    op.drop_table("cadastral_parcels")

    op.drop_index("ix_cadastral_maps_location", table_name="cadastral_maps")
    op.drop_index("ix_cadastral_maps_document_id", table_name="cadastral_maps")
    op.drop_table("cadastral_maps")
