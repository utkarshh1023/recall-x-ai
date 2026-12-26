"""full-text search: GIN index on PostgreSQL, FTS5 table with triggers on SQLite"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE INDEX ix_chunks_fts ON document_chunks "
                   "USING GIN (to_tsvector('english', heading || ' ' || text))")
        return
    op.execute("CREATE VIRTUAL TABLE chunk_fts USING fts5(chunk_id UNINDEXED, user_id UNINDEXED, body, "
               "tokenize='porter unicode61')")
    op.execute("CREATE TRIGGER chunk_fts_insert AFTER INSERT ON document_chunks BEGIN "
               "INSERT INTO chunk_fts(rowid, chunk_id, user_id, body) "
               "VALUES (new.rowid, new.id, new.user_id, new.heading || ' ' || new.text); END")
    op.execute("CREATE TRIGGER chunk_fts_delete AFTER DELETE ON document_chunks BEGIN "
               "DELETE FROM chunk_fts WHERE rowid = old.rowid; END")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX ix_chunks_fts")
    else:
        op.execute("DROP TRIGGER chunk_fts_insert")
        op.execute("DROP TRIGGER chunk_fts_delete")
        op.execute("DROP TABLE chunk_fts")
