from __future__ import annotations

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "xhs_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    secret: Mapped[str] = mapped_column(Text, default="")
    session_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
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
    __tablename__ = "xhs_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("xhs_accounts.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(Text)
    max_notes: Mapped[int] = mapped_column(Integer, default=20)
    max_comments: Mapped[int] = mapped_column(Integer, default=100)
    replies: Mapped[bool] = mapped_column(Boolean, default=True)
    download: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    reason: Mapped[str] = mapped_column(Text, default="等待可用小红书账号")
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


class Note(Base):
    __tablename__ = "xhs_notes"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[str] = mapped_column(String(100), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    collected_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cover: Mapped[str] = mapped_column(Text, default="")
    images: Mapped[list] = mapped_column(JSON, default=list)
    source_url: Mapped[str] = mapped_column(Text)
    media: Mapped[dict] = mapped_column(JSON, default=dict)
    collected_at: Mapped[float] = mapped_column(Float)


class Comment(Base):
    __tablename__ = "xhs_comments"
    note_id: Mapped[str] = mapped_column(ForeignKey("xhs_notes.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    root_id: Mapped[str] = mapped_column(String(100), default="")
    parent_id: Mapped[str] = mapped_column(String(100), default="")
    nickname: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[str] = mapped_column(String(60), default="")
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    images: Mapped[list] = mapped_column(JSON, default=list)
    collected_at: Mapped[float] = mapped_column(Float)


class TaskNote(Base):
    __tablename__ = "xhs_task_notes"
    task_id: Mapped[str] = mapped_column(ForeignKey("xhs_tasks.id"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("xhs_notes.id"), primary_key=True)


class TaskComment(Base):
    __tablename__ = "xhs_task_comments"
    task_id: Mapped[str] = mapped_column(ForeignKey("xhs_tasks.id"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("xhs_notes.id"), primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(100), primary_key=True)


class Log(Base):
    __tablename__ = "xhs_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("xhs_tasks.id"), index=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float)


class NoteAccess(Base):
    """Account-bound access links; tokens are encrypted separately from public notes."""
    __tablename__ = "xhs_note_access"
    account_id: Mapped[str] = mapped_column(ForeignKey("xhs_accounts.id"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("xhs_notes.id"), primary_key=True)
    secret: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[float] = mapped_column(Float)


class Outbox(Base):
    __tablename__ = "xhs_outbox"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(128), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("xhs_accounts.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    note_id: Mapped[str] = mapped_column(String(24))
    target_secret: Mapped[str] = mapped_column(Text)
    comment_id: Mapped[str] = mapped_column(String(100), default="")
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    message: Mapped[str] = mapped_column(Text, default="草稿，尚未发送")
    result_comment_id: Mapped[str] = mapped_column(String(100), default="")
    inspection: Mapped[dict] = mapped_column(JSON, default=dict)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    submitted_at: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


class DMConversation(Base):
    __tablename__ = "xhs_dm_conversations"
    account_id: Mapped[str] = mapped_column(ForeignKey("xhs_accounts.id"), primary_key=True)
    peer_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    secret: Mapped[str] = mapped_column(Text)
    last_at: Mapped[float] = mapped_column(Float, default=0)
    synced_at: Mapped[float] = mapped_column(Float)


class DMMessage(Base):
    __tablename__ = "xhs_dm_messages"
    account_id: Mapped[str] = mapped_column(ForeignKey("xhs_accounts.id"), primary_key=True)
    peer_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    secret: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[float] = mapped_column(Float)
    store_id: Mapped[int] = mapped_column(BigInteger, default=0)


class DMOutbox(Base):
    __tablename__ = "xhs_dm_outbox"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(128), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("xhs_accounts.id"), index=True)
    peer_id: Mapped[str] = mapped_column(String(24))
    secret: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    message: Mapped[str] = mapped_column(Text, default="草稿，尚未发送")
    result_message_id: Mapped[str] = mapped_column(String(100), default="")
    inspection: Mapped[dict] = mapped_column(JSON, default=dict)
    owner: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    submitted_at: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)
