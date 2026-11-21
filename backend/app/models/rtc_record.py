from sqlalchemy import Column, String, Numeric, Integer, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import relationship
from backend.app.database import Base
from backend.app.models.base import GUID, generate_uuid

class RTCRecord(Base):
    __tablename__ = "rtc_records"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    document_id = Column(GUID(), ForeignKey("documents.id"), unique=True, nullable=False, index=True)

    survey_number = Column(String(100), nullable=True)
    hissa_number = Column(String(100), nullable=True)
    total_acres = Column(Numeric(10, 2), nullable=True)
    total_guntas = Column(Numeric(10, 2), nullable=True)
    village = Column(String(200), nullable=True)
    hobli = Column(String(200), nullable=True)
    taluk = Column(String(200), nullable=True)
    mutation_number = Column(String(100), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document = relationship("Document", back_populates="rtc_record")
    owners = relationship("RTCLandowner", back_populates="rtc_record", cascade="all, delete-orphan")
    crops = relationship("RTCCrop", back_populates="rtc_record", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_rtc_records_location", "village", "taluk"),
    )

class RTCLandowner(Base):
    __tablename__ = "rtc_landowners"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    rtc_record_id = Column(GUID(), ForeignKey("rtc_records.id"), nullable=False, index=True)
    owner_name = Column(String(255), nullable=False)
    extent_acres = Column(Numeric(10, 2), nullable=True)
    extent_guntas = Column(Numeric(10, 2), nullable=True)
    sequence_no = Column(Integer, default=1, nullable=False)

    # Relationships
    rtc_record = relationship("RTCRecord", back_populates="owners")

class RTCCrop(Base):
    __tablename__ = "rtc_crops"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    rtc_record_id = Column(GUID(), ForeignKey("rtc_records.id"), nullable=False, index=True)
    crop_name = Column(String(255), nullable=False)
    cultivated_acres = Column(Numeric(10, 2), nullable=True)
    cultivated_guntas = Column(Numeric(10, 2), nullable=True)
    season = Column(String(50), nullable=True)

    # Relationships
    rtc_record = relationship("RTCRecord", back_populates="crops")
