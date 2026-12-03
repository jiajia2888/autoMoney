from __future__ import annotations

import os
from pathlib import Path
from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Node(Base):
    __tablename__ = "nodes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    account_label: Mapped[str] = mapped_column(String(100), default="")
    base_url: Mapped[str] = mapped_column(String(500), unique=True)
    secret: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    state: Mapped[str] = mapped_column(String(30), default="unchecked")
    last_error: Mapped[str] = mapped_column(Text, default="")
    checked_at: Mapped[float] = mapped_column(Float, default=0)
    capabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    interval: Mapped[float] = mapped_column(Float, default=1.5)
    next_request_at: Mapped[float] = mapped_column(Float, default=0)
    lease_owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(Text)
    node_id: Mapped[str | None] = mapped_column(ForeignKey("nodes.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    max_videos: Mapped[int] = mapped_column(Integer, default=20)
    max_comments: Mapped[int] = mapped_column(Integer, default=200)
    replies: Mapped[bool] = mapped_column(Boolean, default=True)
    download: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text, default="等待调度")
    incomplete: Mapped[bool] = mapped_column(Boolean, default=False)
    completion_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


class Work(Base):
    __tablename__ = "work"
    __table_args__ = (UniqueConstraint("task_id", "kind", "subject", "cursor_hash"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(200), default="")
    cursor: Mapped[str] = mapped_column(Text, default="")
    cursor_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float)


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    nonce_id: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[str] = mapped_column(String(200), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    cover: Mapped[str] = mapped_column(Text, default="")
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[dict] = mapped_column(JSON)
    collected_at: Mapped[float] = mapped_column(Float)
    download_state: Mapped[str] = mapped_column(String(30), default="none")
    download_error: Mapped[str] = mapped_column(Text, default="")
    download_result: Mapped[dict] = mapped_column(JSON, default=dict)


class TaskVideo(Base):
    __tablename__ = "task_videos"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id"), primary_key=True)


class Comment(Base):
    __tablename__ = "comments"
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    parent_id: Mapped[str] = mapped_column(String(200), default="")
    root_id: Mapped[str] = mapped_column(String(200), default="")
    nickname: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[dict] = mapped_column(JSON)
    collected_at: Mapped[float] = mapped_column(Float)


class TaskComment(Base):
    __tablename__ = "task_comments"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(200), primary_key=True)


class Log(Base):
    __tablename__ = "logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36), index=True)
    level: Mapped[str] = mapped_column(String(20), default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float)


class CommentPublication(Base):
    __tablename__ = "comment_publications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("nodes.id"), index=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id"), index=True)
    state: Mapped[str] = mapped_column(String(20), default="preview")
    payload: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


def database(url: str | None = None):
    Path("data").mkdir(exist_ok=True)
    url = url or os.getenv("DATABASE_URL", "sqlite:///data/channels.db")
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}, pool_pre_ping=True)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)

