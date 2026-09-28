# server/models/db.py
from datetime import datetime

from sqlalchemy import Column, String, DateTime, JSON, ForeignKey, Text, Boolean
from sqlalchemy.orm import relationship

from server.database import Base


class Site(Base):
    """Стройка (объект, который отслеживаем)."""
    __tablename__ = "sites"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    address = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    # --- Профиль объекта (ObjectProfile) ---
    profile_json = Column(JSON, nullable=True)                # ObjectProfile.model_dump()
    profile_source = Column(String, default="manual")         # "manual" | "vlm" | "mixed"
    profile_ready = Column(Boolean, default=False)

    ppr = relationship(
        "PPRRecord",
        back_populates="site",
        uselist=False,
        cascade="all, delete-orphan",
    )


class PPRRecord(Base):
    """Внутреннее представление ППР для стройки."""
    __tablename__ = "ppr_records"

    id = Column(String, primary_key=True)
    site_id = Column(String, ForeignKey("sites.id"), unique=True, nullable=False)

    name = Column(String, nullable=True)
    document_type = Column(String, nullable=True)
    object_name = Column(String, nullable=True)
    object_type = Column(String, nullable=True)
    start_datetime = Column(DateTime, nullable=True)
    stop_datetime = Column(DateTime, nullable=True)

    jobs_json = Column(JSON, nullable=False, default=list)

    ppr_file_path = Column(String, nullable=True)
    calendar_file_path = Column(String, nullable=True)
    frames_paths = Column(JSON, nullable=False, default=list)

    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    site = relationship("Site", back_populates="ppr")