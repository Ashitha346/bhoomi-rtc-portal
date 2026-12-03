from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, String, func
from sqlalchemy.orm import relationship

from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid


class AgreementOfSaleRecord(Base):
    """Normalized Agreement of Sale (e-Stamp) record storing strictly the 12 e-Stamp fields + 2 Agreement fields."""

    __tablename__ = "agreement_of_sale_records"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), unique=True, nullable=False, index=True)

    # 1. e-Stamp Details (12 exact fields; First Party -> seller_name, Second Party -> buyer_name)
    certificate_number = Column(String(120), nullable=True, index=True)
    certificate_issue_date = Column(String(80), nullable=True)
    account_reference = Column(String(200), nullable=True)
    unique_document_reference = Column(String(200), nullable=True)
    purchased_by = Column(String(255), nullable=True)
    description_of_document = Column(String(255), nullable=True)
    description = Column(String(255), nullable=True)
    consideration_price = Column(String(120), nullable=True)
    seller_name = Column(String(255), nullable=True, index=True)
    buyer_name = Column(String(255), nullable=True, index=True)
    stamp_duty_paid_by = Column(String(255), nullable=True)
    stamp_duty_amount = Column(String(80), nullable=True)

    # 2. Agreement Details (2 exact fields)
    agreement_type = Column(String(150), nullable=True)
    agreement_date = Column(String(80), nullable=True)

    # Optional legacy nullable columns preserved for non-destructive DB compatibility
    village = Column(String(200), nullable=True, index=True)
    survey_number = Column(String(100), nullable=True, index=True)
    hissa_number = Column(String(100), nullable=True)
    property_extent = Column(String(150), nullable=True)
    total_sale_consideration = Column(String(120), nullable=True)

    # Extraction quality & verification state
    overall_confidence = Column(Float, nullable=True)
    is_verified = Column(Boolean, default=False, nullable=False)

    # Optional associations with existing PostgreSQL landowner & parcel records
    matched_rtc_record_id = Column(
        GUID(), ForeignKey("rtc_records.id", ondelete="SET NULL"), nullable=True, index=True
    )
    matched_cadastral_parcel_id = Column(
        GUID(), ForeignKey("cadastral_parcels.id", ondelete="SET NULL"), nullable=True, index=True
    )
    matched_landowner_id = Column(
        GUID(), ForeignKey("rtc_landowners.id", ondelete="SET NULL"), nullable=True, index=True
    )
    match_notes = Column(String(500), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="agreement_of_sale")
    matched_rtc_record = relationship("RTCRecord", foreign_keys=[matched_rtc_record_id])
    matched_cadastral_parcel = relationship("CadastralParcel", foreign_keys=[matched_cadastral_parcel_id])
    matched_landowner = relationship("RTCLandowner", foreign_keys=[matched_landowner_id])

    __table_args__ = (
        Index("ix_agreement_village_survey", "village", "survey_number"),
    )
