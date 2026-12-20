from datetime import datetime,timezone
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Boolean, Float, Index
from database import Base

class Monitor(Base):
    __tablename__="monitors"

    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    id=Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    url = Column(String, nullable=False)
    interval_check_time = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class CheckLog(Base):
    __tablename__ = "checklogs"

    id=Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False, index=True)
    is_up=Column(Boolean, nullable=False)
    status_code=Column(Integer, nullable=True)
    response_time_ms=Column(Float, nullable=True) 
    error_type=Column(String, nullable=True)
    checked_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        Index("ix_check_logs_monitor_id_checked_at", "monitor_id", "checked_at"),
    )

class Incident(Base):
    __tablename__ = "incidents"

    id=Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False, index=True)
    checklog_id = Column(Integer, ForeignKey("checklogs.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_time = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    incident_rectified_time = Column(DateTime(timezone=True), nullable=True)
    incident_total_time = Column(Float, nullable=True)