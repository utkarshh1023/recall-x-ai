import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, owned, preferences, user_llm
from app.core.db import session_factory
from app.llm.providers import LLMError
from app.models import Conversation, Document, DocumentChunk, Feedback, Interaction, Message, SearchHistory, now
from app.rag.assistant import TurnResult, answer
from app.rag.retrieval import Filters
from app.schemas.api import ChatIn, ConversationOut, FeedbackIn, MessageOut, Rename

router = APIRouter(tags=["chat"])
log = logging.getLogger("recallx.chat")


@router.post("/chat")
def chat(body: ChatIn, user: CurrentUser, db: DB) -> StreamingResponse:
    """Server-sent events. The question is saved first, the answer after its citations are checked."""
    llm = user_llm(db, user)
    prefs = preferences(db, user)
    for document_id in body.document_ids:
        owned(db, Document, document_id, user)
    if body.conversation_id:
        conversation = owned(db, Conversation, body.conversation_id, user)
        rows = db.scalars(select(Message).where(Message.conversation_id == conversation.id)
                          .order_by(Message.created_at.desc()).limit(12))
        history = [{"role": m.role, "content": m.content} for m in reversed(list(rows))]
    else:
        conversation = Conversation(user_id=user.id, title=body.message[:80])
        db.add(conversation)
        db.flush()
        history = []
    db.add(Message(user_id=user.id, conversation_id=conversation.id, role="user", content=body.message))
    conversation.updated_at = now()
    db.commit()
    user_id, conversation_id = user.id, conversation.id
    use_memories, save_history = prefs.use_memories_in_chat, prefs.save_search_history

    def events() -> Iterator[str]:
        def send(event: dict) -> str:
            return f"data: {json.dumps(event)}\n\n"

        yield send({"type": "start", "conversation_id": conversation_id})
        # The request's session closes when the handler returns, so the stream owns its own.
        with session_factory()() as session:
            turn = TurnResult()
            try:
                for event in answer(session, user_id, body.message, history, llm, use_memories=use_memories,
                                    filters=Filters(document_ids=body.document_ids), result=turn):
                    yield send(event)
            except LLMError as e:
                yield send({"type": "error", "message": str(e)})
                return
            except Exception:
                log.exception("Chat failed")
                yield send({"type": "error", "message": "Something went wrong while answering. Try again."})
                return
            message = Message(
                user_id=user_id, conversation_id=conversation_id, role="assistant", content=turn.answer,
                citations=[s.public() for s in turn.sources],
                meta={"mode": turn.mode, "notice": turn.notice, "closest": turn.closest, "validation": turn.validation, "answered": turn.answered,
                      "retrieval_ms": round(turn.retrieval_ms), "total_ms": round(turn.total_ms),
                      "tokens": turn.usage.input_tokens + turn.usage.output_tokens, "cost_usd": turn.usage.cost_usd})
            session.add(message)
            if save_history:
                session.add(SearchHistory(
                    user_id=user_id, query=body.message, origin="chat", result_count=len(turn.sources),
                    top_score=turn.top_score, answered=turn.answered, retrieval_ms=turn.retrieval_ms, total_ms=turn.total_ms,
                    stages={k: round(v, 1) for k, v in turn.stages.items()}, input_tokens=turn.usage.input_tokens,
                    output_tokens=turn.usage.output_tokens, cost_usd=turn.usage.cost_usd, model=turn.mode))
            for document_id in {s.document_id for s in turn.sources if s.document_id and s.number in turn.validation["cited"]}:
                session.add(Interaction(user_id=user_id, document_id=document_id, kind="citation"))
            session.commit()
            yield send({"type": "done", "message": MessageOut.model_validate(message).model_dump(mode="json")})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/chat/suggestions")
def suggestions(user: CurrentUser, db: DB, document_id: str | None = None) -> list[str]:
    """Questions the library can answer, built from what is actually in it."""
    query = select(Document).where(Document.user_id == user.id, Document.status == "ready")
    if document_id:
        query = query.where(Document.id == owned(db, Document, document_id, user).id)
    documents = list(db.scalars(query.order_by(Document.created_at.desc()).limit(4)))
    out = [f"Summarize {documents[0].title}"] if documents else []
    for d in documents:
        headings = db.scalars(select(DocumentChunk.heading).where(DocumentChunk.document_id == d.id, DocumentChunk.heading != "")
                              .order_by(DocumentChunk.position))
        names = [h.split(" > ")[-1] for h in dict.fromkeys(headings)]
        names = [n for n in names if n.lower() != d.title.lower() and len(n.split()) <= 5][: 3 if len(documents) == 1 else 1]
        out += [f"What does {d.title} say about {n.lower()}?" for n in names]
        if not names and d.keywords:
            out.append(f"What does {d.title} say about {d.keywords[0]}?")
    if len(documents) > 1:
        out.append("Compare my two latest documents")
    return list(dict.fromkeys(out))[:5]


@router.get("/conversations")
def conversations(user: CurrentUser, db: DB) -> list[ConversationOut]:
    return list(db.scalars(select(Conversation).where(Conversation.user_id == user.id)
                           .order_by(Conversation.updated_at.desc()).limit(100)))


@router.get("/conversations/{conversation_id}")
def messages(conversation_id: str, user: CurrentUser, db: DB) -> list[MessageOut]:
    owned(db, Conversation, conversation_id, user)
    return list(db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)))


@router.patch("/conversations/{conversation_id}")
def rename(conversation_id: str, body: Rename, user: CurrentUser, db: DB) -> ConversationOut:
    conversation = owned(db, Conversation, conversation_id, user)
    conversation.title = body.title
    db.commit()
    return conversation


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, user: CurrentUser, db: DB):
    db.delete(owned(db, Conversation, conversation_id, user))
    db.commit()


@router.post("/messages/{message_id}/feedback", status_code=204)
def feedback(message_id: str, body: FeedbackIn, user: CurrentUser, db: DB):
    message = owned(db, Message, message_id, user)
    if message.role != "assistant":
        raise HTTPException(400, "Only answers can be rated")
    row = db.scalar(select(Feedback).where(Feedback.message_id == message.id))
    if row:
        row.rating, row.comment = body.rating, body.comment
    else:
        db.add(Feedback(user_id=user.id, message_id=message.id, rating=body.rating, comment=body.comment))
    db.commit()
