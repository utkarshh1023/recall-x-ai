# PostgreSQL indexing cheat sheet

B-tree indexes serve equality and range filters. A composite index on (user_id, created_at) supports a filter on user_id alone but not on created_at alone. GIN indexes suit full-text search and JSONB containment. Use EXPLAIN ANALYZE to see whether the planner chose the index. Every extra index slows down writes, so drop the ones that pg_stat_user_indexes reports as unused.
