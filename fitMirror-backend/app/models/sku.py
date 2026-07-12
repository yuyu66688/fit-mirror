import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Sku(Base):
    __tablename__ = "skus"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    sku_code: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    category: Mapped[str] = mapped_column(String(255), default="")
    style: Mapped[str] = mapped_column(String(255), default="")
    platform: Mapped[str] = mapped_column(String(64), default="淘宝")
    language: Mapped[str] = mapped_column(String(32), default="中文")
    model_attrs: Mapped[str] = mapped_column(Text, default="")
    additional_requirements: Mapped[str] = mapped_column(Text, default="")
    model_scene: Mapped[str] = mapped_column(String(64), default="居家")
    shooting_style: Mapped[str] = mapped_column(String(64), default="棚拍")
    face_visible: Mapped[str] = mapped_column(String(16), default="show")
    source_image_path: Mapped[str] = mapped_column(String(512), default="")
    status: Mapped[str] = mapped_column(String(32), default="draft")
    metadata_: Mapped[dict | None] = mapped_column(JSON, name="metadata", default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    artifacts = relationship("SkuArtifact", back_populates="sku", cascade="all, delete-orphan")
    jobs = relationship("GenerationJob", back_populates="sku", cascade="all, delete-orphan")


class SkuArtifact(Base):
    __tablename__ = "sku_artifacts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sku_id: Mapped[str] = mapped_column(String(64), ForeignKey("skus.id"), index=True)
    stage: Mapped[int] = mapped_column()
    file_path: Mapped[str] = mapped_column(String(512))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    sku = relationship("Sku", back_populates="artifacts")


class GenerationJob(Base):
    __tablename__ = "generation_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    sku_id: Mapped[str] = mapped_column(String(64), ForeignKey("skus.id"), index=True)
    job_type: Mapped[str] = mapped_column(String(16), default="ops")
    mode: Mapped[str] = mapped_column(String(32), default="hero")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    graph_thread_id: Mapped[str] = mapped_column(String(64), default="")
    current_node: Mapped[str] = mapped_column(String(64), default="")
    progress_json: Mapped[dict | None] = mapped_column(JSON, default=dict)
    error_msg: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    sku = relationship("Sku", back_populates="jobs")
    images = relationship("GeneratedImage", back_populates="job", cascade="all, delete-orphan")


class GeneratedImage(Base):
    __tablename__ = "generated_images"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), ForeignKey("generation_jobs.id"), index=True)
    sku_id: Mapped[str] = mapped_column(String(64), index=True)
    image_code: Mapped[str] = mapped_column(String(16))
    file_path: Mapped[str] = mapped_column(String(512))
    prompt_snapshot: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job = relationship("GenerationJob", back_populates="images")
