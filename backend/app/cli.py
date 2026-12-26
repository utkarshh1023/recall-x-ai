"""Maintenance: python -m app.cli {migrate|warmup|reindex|make-admin EMAIL|demo EMAIL}"""
import argparse
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.db import session_factory
from app.models import Document, User


def migrate():
    from alembic import command
    from alembic.config import Config
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    command.upgrade(config, "head")


def warmup():
    from app.embeddings.engine import device, get_embedder, get_reranker
    from app.nlp.text import nlp
    nlp()
    print(f"embedder={get_embedder().version} reranker={get_reranker().version} device={device()}")


def reindex():
    """After changing EMBEDDING_MODEL: re-embed every document and memory into the new collection."""
    from app.memory.engine import index
    from app.models import Memory
    from app.services.documents import requeue
    with session_factory()() as db:
        documents = list(db.scalars(select(Document).where(Document.status.in_(["ready", "failed"]))))
        for d in documents:
            requeue(db, d)
        for m in db.scalars(select(Memory).where(Memory.status == "active")):
            index(db, m)
        db.commit()
    print(f"{len(documents)} documents queued; the worker will process them")


def make_admin(email: str):
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if not user:
            sys.exit("No such user")
        user.role = "admin"
        db.commit()
    print(f"{email} is now an administrator")


def demo(email: str):
    """Queue the sample documents for an existing account."""
    from app.services.documents import import_samples
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if not user:
            sys.exit("Register this e-mail in the app first")
        count = import_samples(db, user.id)
    print(f"{count} sample documents queued")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["migrate", "warmup", "reindex", "make-admin", "demo"])
    parser.add_argument("email", nargs="?")
    args = parser.parse_args()
    if args.command in {"make-admin", "demo"}:
        if not args.email:
            parser.error("an e-mail address is required")
        {"make-admin": make_admin, "demo": demo}[args.command](args.email)
    else:
        {"migrate": migrate, "warmup": warmup, "reindex": reindex}[args.command]()


if __name__ == "__main__":
    main()
