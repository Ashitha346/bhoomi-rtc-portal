from sqlalchemy import Column, String, Numeric, Integer, Float, Boolean, Text, DateTime, ForeignKey, Index, JSON, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid


class CadastralMap(Base):
    __tablename__ = "cadastral_maps"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), unique=True, nullable=False, index=True)

    # Administrative hierarchy
    district = Column(String(200), nullable=True)
    taluk = Column(String(200), nullable=True)
    hobli = Column(String(200), nullable=True)
    village = Column(String(200), nullable=True)

    # Map orientation, scale, and canvas metadata
    scale_text = Column(String(120), nullable=True)
    north_arrow_detected = Column(Boolean, default=False, nullable=False)
    north_orientation_deg = Column(Float, nullable=True)
    coordinate_system = Column(String(50), default="IMAGE_LOCAL", nullable=False)
    image_width = Column(Integer, nullable=True)
    image_height = Column(Integer, nullable=True)
    page_number = Column(Integer, default=1, nullable=False)

    # Extraction quality & boundary summary
    parcel_count = Column(Integer, default=0, nullable=False)
    overall_confidence = Column(Float, nullable=True)
    ocr_confidence = Column(Float, nullable=True)
    geometry_confidence = Column(Float, nullable=True)
    boundary_extraction_status = Column(String(40), default="UNRELIABLE", nullable=False)

    # Spatial collections & annotations
    geojson_feature_collection = Column(JSON, nullable=True)
    roads = Column(JSON, nullable=True)
    water_bodies = Column(JSON, nullable=True)
    annotations = Column(JSON, nullable=True)
    warnings = Column(JSON, nullable=True)
    processing_metrics = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="cadastral_map")
    parcels = relationship(
        "CadastralParcel",
        back_populates="cadastral_map",
        cascade="all, delete-orphan",
        order_by="CadastralParcel.parcel_index",
    )

    __table_args__ = (
        Index("ix_cadastral_maps_location", "village", "taluk"),
    )


class CadastralParcel(Base):
    __tablename__ = "cadastral_parcels"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    cadastral_map_id = Column(GUID(), ForeignKey("cadastral_maps.id"), nullable=False, index=True)
    parcel_index = Column(Integer, default=1, nullable=False)

    survey_number = Column(String(100), nullable=True, index=True)
    hissa_number = Column(String(100), nullable=True)
    label_text = Column(String(255), nullable=True)

    area_text = Column(String(120), nullable=True)
    area_acres = Column(Numeric(10, 2), nullable=True)
    area_guntas = Column(Numeric(10, 2), nullable=True)
    pixel_area = Column(Float, nullable=True)
    perimeter_px = Column(Float, nullable=True)

    # GeoJSON geometry in image coordinates & WKT representation
    geometry_geojson = Column(JSON, nullable=True)
    geometry_wkt = Column(Text, nullable=True)
    centroid = Column(JSON, nullable=True)
    bbox = Column(JSON, nullable=True)

    # Separate OCR and geometric validation metrics
    ocr_confidence = Column(Float, default=0.0, nullable=False)
    geometry_confidence = Column(Float, default=0.0, nullable=False)
    is_valid_geometry = Column(Boolean, default=False, nullable=False)
    validation_notes = Column(Text, nullable=True)
    requires_human_review = Column(Boolean, default=False, nullable=False, index=True)
    is_verified = Column(Boolean, default=False, nullable=False)

    adjacent_features = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    cadastral_map = relationship("CadastralMap", back_populates="parcels")

    __table_args__ = (
        Index("ix_cadastral_parcels_survey", "cadastral_map_id", "survey_number"),
    )


class RTCCadastralLink(Base):
    __tablename__ = "rtc_cadastral_links"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    rtc_document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    cadastral_document_id = Column(GUID(), ForeignKey("documents.id"), nullable=False, index=True)
    matched_parcel_id = Column(GUID(), ForeignKey("cadastral_parcels.id"), nullable=True)

    match_status = Column(String(40), nullable=False)
    match_confidence = Column(Float, default=0.0, nullable=False)
    comparison_summary = Column(JSON, nullable=True)
    created_by_id = Column(GUID(), ForeignKey("employees.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_rtc_cadastral_pair", "rtc_document_id", "cadastral_document_id"),
    )
