"""Relational schema. Every user-owned table carries user_id so isolation is a plain WHERE clause."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Always returns timezone-aware UTC, including on SQLite, which drops the zone."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(UTC) if value and value.tzinfo else value

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


def pk():
    return mapped_column(String(36), primary_key=True, default=new_id)


def owner():
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def created():
    return mapped_column(UTCDateTime, default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Bumped on password change; access tokens carrying an older value stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()


class AuthToken(Base):
    """Refresh and password-reset tokens. Only a SHA-256 of the token is stored."""
    __tablename__ = "auth_tokens"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    kind: Mapped[str] = mapped_column(String(10))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = created()


class UserPreference(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    use_memories_in_chat: Mapped[bool] = mapped_column(Boolean, default=True)
    save_search_history: Mapped[bool] = mapped_column(Boolean, default=True)
    history_retention_days: Mapped[int] = mapped_column(Integer, default=0)  # 0 = keep until deleted
    model_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_configurations.id", ondelete="SET NULL"))


class ModelConfiguration(Base):
    """Per-user LLM choice. API keys are deliberately NOT stored here: they stay in server env."""
    __tablename__ = "model_configurations"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = created()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", name="uq_documents_user_hash"),
        Index("ix_documents_user_created", "user_id", "created_at"),
    )
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    title: Mapped[str] = mapped_column(String(500))
    file_name: Mapped[str] = mapped_column(String(500))
    source_type: Mapped[str] = mapped_column(String(20))
    source_ref: Mapped[str] = mapped_column(Text, default="")
    storage_path: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(10), default="")
    category: Mapped[str] = mapped_column(String(50), default="")
    category_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    category_source: Mapped[str] = mapped_column(String(10), default="model")  # model | user
    tags: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    embedding_version: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = created()
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        order_by="DocumentChunk.position", passive_deletes=True, cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (Index("ix_chunks_document_position", "document_id", "position"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    heading: Mapped[str] = mapped_column(String(500), default="")
    page: Mapped[int | None] = mapped_column(Integer)
    start_seconds: Mapped[float | None] = mapped_column(Float)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    injection_flag: Mapped[bool] = mapped_column(Boolean, default=False)


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (Index("ix_memories_user_status", "user_id", "status"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    kind: Mapped[str] = mapped_column(String(20))  # episodic|semantic|procedural|project|preference
    content: Mapped[str] = mapped_column(Text)
    project: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # suggested|active|outdated
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    origin: Mapped[str] = mapped_column(String(20), default="user")  # user|agent
    superseded_by: Mapped[str | None] = mapped_column(ForeignKey("memories.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)
    sources: Mapped[list["MemorySource"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin")


class MemorySource(Base):
    """Provenance. The quote survives re-processing; it is removed with its document."""
    __tablename__ = "memory_sources"
    id: Mapped[str] = pk()
    memory_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("document_chunks.id", ondelete="SET NULL"))
    quote: Mapped[str] = mapped_column(Text)


class MemoryLink(Base):
    __tablename__ = "memory_links"
    a_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), primary_key=True)
    b_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), primary_key=True)
    similarity: Mapped[float] = mapped_column(Float)


class Entity(Base):
    __tablename__ = "entities"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_entities_user_key"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    key: Mapped[str] = mapped_column(String(300))  # normalised form used for deduplication
    name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))
    aliases: Mapped[list] = mapped_column(JSON, default=list)


class EntityMention(Base):
    __tablename__ = "entity_mentions"
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True)
    chunk_id: Mapped[str] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True, index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    count: Mapped[int] = mapped_column(Integer, default=1)


class Relationship(Base):
    """One extracted edge per supporting chunk, so every edge has evidence and dies with its source."""
    __tablename__ = "relationships"
    __table_args__ = (
        Index("ix_rel_user_source", "user_id", "source_id"),
        Index("ix_rel_user_target", "user_id", "target_id"),
    )
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    source_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    target_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    predicate: Mapped[str] = mapped_column(String(80))
    method: Mapped[str] = mapped_column(String(15))  # dependency | cooccurrence
    confidence: Mapped[float] = mapped_column(Float)
    evidence: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), index=True)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_jobs_status_run_after", "status", "run_after"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(15), default="queued")  # queued|running|done|failed
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    run_after: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = created()


class SearchHistory(Base):
    """One row per retrieval (search box or chat): powers history, analytics and monitoring."""
    __tablename__ = "search_history"
    __table_args__ = (Index("ix_search_user_created", "user_id", "created_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    query: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(10))  # search | chat
    result_count: Mapped[int] = mapped_column(Integer)
    top_score: Mapped[float | None] = mapped_column(Float)
    answered: Mapped[bool] = mapped_column(Boolean, default=True)
    retrieval_ms: Mapped[float] = mapped_column(Float, default=0)
    total_ms: Mapped[float] = mapped_column(Float, default=0)
    stages: Mapped[dict] = mapped_column(JSON, default=dict)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    model: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = created()


class Interaction(Base):
    """Explicit opens/citation clicks: the behavioural signal behind recommendations."""
    __tablename__ = "interactions"
    __table_args__ = (Index("ix_interactions_user_created", "user_id", "created_at"),)
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(15))  # open | citation
    created_at: Mapped[datetime] = created()


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), unique=True)
    rating: Mapped[int] = mapped_column(Integer)  # -1 | 1
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = owner()
    agent: Mapped[str] = mapped_column(String(20))
    input: Mapped[dict] = mapped_column(JSON, default=dict)
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = created()


class AuditLog(Base):
    """Security events. No document text, queries or secrets. Survives account deletion (user_id is not a FK)."""
    __tablename__ = "audit_logs"
    id: Mapped[str] = pk()
    user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(50))
    target: Mapped[str] = mapped_column(String(100), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = created()
