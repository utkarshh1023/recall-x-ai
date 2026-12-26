import app.models  # noqa: F401 - registers the tables
from alembic import context
from app.core.db import Base, get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True,
                      include_object=lambda o, name, kind, reflected, other: "chunk_fts" not in name and name != "ix_chunks_fts",
                      render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()
