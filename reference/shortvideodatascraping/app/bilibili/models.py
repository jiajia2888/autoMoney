from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "bili_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    secret: Mapped[str] = mapped_column(Text, default="")
    session_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True)
    nickname: Mapped[str] = mapped_column(String(200), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    state: Mapped[str] = mapped_column(String(30), default="needs_login")
    error: Mapped[str] = mapped_column(Text, default="")
    interval: Mapped[float] = mapped_column(Float, default=5)
    checked_at: Mapped[float] = mapped_column(Float, default=0)
    next_at: Mapped[float] = mapped_column(Float, default=0)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)


class Task(Base):
    __tablename__ = "bili_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("bili_accounts.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(Text)
    max_videos: Mapped[int] = mapped_column(Integer, default=20)
    max_comments: Mapped[int] = mapped_column(Integer, default=100)
    replies: Mapped[bool] = mapped_column(Boolean, default=True)
    download: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    reason: Mapped[str] = mapped_column(Text, default="等待可用 B 站账号")
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


class Video(Base):
    __tablename__ = "bili_videos"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    aid: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[str] = mapped_column(String(30), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    duration: Mapped[int | None] = mapped_column(Integer, nullable=True)
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    coins: Mapped[int | None] = mapped_column(Integer, nullable=True)
    favorites: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    danmaku_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cover: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(Text)
    parts: Mapped[list] = mapped_column(JSON, default=list)
    media: Mapped[dict] = mapped_column(JSON, default=dict)
    collected_at: Mapped[float] = mapped_column(Float)


class Comment(Base):
    __tablename__ = "bili_comments"
    video_id: Mapped[str] = mapped_column(ForeignKey("bili_videos.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(30), primary_key=True)
    root_id: Mapped[str] = mapped_column(String(30), default="")
    parent_id: Mapped[str] = mapped_column(String(30), default="")
    user_id: Mapped[str] = mapped_column(String(30), default="")
    nickname: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    images: Mapped[list] = mapped_column(JSON, default=list)
    collected_at: Mapped[float] = mapped_column(Float)


class TaskVideo(Base):
    __tablename__ = "bili_task_videos"
    task_id: Mapped[str] = mapped_column(ForeignKey("bili_tasks.id"), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("bili_videos.id"), primary_key=True)


class TaskComment(Base):
    __tablename__ = "bili_task_comments"
    task_id: Mapped[str] = mapped_column(ForeignKey("bili_tasks.id"), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("bili_videos.id"), primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(30), primary_key=True)


class Log(Base):
    __tablename__ = "bili_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("bili_tasks.id"), index=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float)
