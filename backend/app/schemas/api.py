from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Password = Annotated[str, Field(min_length=10, max_length=200)]
MemoryKind = Literal["episodic", "semantic", "procedural", "project", "preference"]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Register(BaseModel):
    email: EmailStr
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    password: Password


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class ResetRequest(BaseModel):
    email: EmailStr


class ResetConfirm(BaseModel):
    token: str = Field(max_length=200)
    password: Password


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: Password


class PasswordConfirm(BaseModel):
    password: str = Field(max_length=200)


class UserOut(Out):
    id: str
    email: str
    name: str
    role: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    user: UserOut


class ProfileUpdate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class NoteIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500_000)]


class UrlIn(BaseModel):
    url: HttpUrl


class DocumentOut(Out):
    id: str
    title: str
    file_name: str
    source_type: str
    source_ref: str
    size_bytes: int
    status: str
    error: str
    language: str
    category: str
    category_confidence: float
    category_source: str
    tags: list[str]
    keywords: list[str]
    meta: dict
    content_hash: str
    embedding_version: str
    created_at: datetime
    processed_at: datetime | None
    stage: str | None = None
    progress: int | None = None
    duplicate: bool = False
    excerpt: str = ""


class DocumentUpdate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None
    tags: list[Tag] | None = Field(None, max_length=20)


class ChunkOut(Out):
    id: str
    position: int
    text: str
    heading: str
    page: int | None
    start_seconds: float | None
    injection_flag: bool


class SearchIn(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    source_types: list[str] = Field([], max_length=20)
    categories: list[str] = Field([], max_length=20)
    since: datetime | None = None
    until: datetime | None = None
    limit: int = Field(10, ge=1, le=30)


class ChatIn(BaseModel):
    message: Text
    conversation_id: str | None = None
    document_ids: list[str] = Field([], max_length=20)


class ConversationOut(Out):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(Out):
    id: str
    role: str
    content: str
    citations: list
    meta: dict
    created_at: datetime


class Rename(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class FeedbackIn(BaseModel):
    rating: Literal[-1, 1]
    comment: str = Field("", max_length=2000)


class MemoryIn(BaseModel):
    kind: MemoryKind
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    project: str = Field("", max_length=200)
    chunk_id: str | None = None


class MemoryUpdate(BaseModel):
    kind: MemoryKind | None = None
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None
    project: str | None = Field(None, max_length=200)
    status: Literal["active", "outdated"] | None = None


class SupersedeIn(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class MergeIn(BaseModel):
    keep_id: str
    other_ids: list[str] = Field(min_length=1, max_length=20)
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None


class MemoryOut(Out):
    id: str
    kind: str
    content: str
    project: str
    status: str
    confidence: float
    origin: str
    superseded_by: str | None
    created_at: datetime
    updated_at: datetime
    sources: list[dict] = []
    links: list[dict] = []
    duplicates: list[str] = []


class PreferencesIn(BaseModel):
    use_memories_in_chat: bool | None = None
    save_search_history: bool | None = None
    history_retention_days: int | None = Field(None, ge=0, le=3650)


class ModelIn(BaseModel):
    provider: Literal["extractive", "ollama", "openai_compatible"]
    model: str = Field("", max_length=200, pattern=r"^[\w.:/@-]*$")


class AgentIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)] | None = None
    document_id: str | None = None
    document_ids: list[str] | None = Field(None, max_length=30)
