"""Database pool and schema."""
import os
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS users(
  id bigserial PRIMARY KEY, email text UNIQUE NOT NULL, password_hash text NOT NULL,
  totp_enc bytea, totp_on boolean NOT NULL DEFAULT false, totp_last bigint NOT NULL DEFAULT 0,
  profile jsonb NOT NULL DEFAULT '{}', avatar bytea);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash text PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  expires timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS docs(
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  title text NOT NULL, kind text NOT NULL, body text NOT NULL, updated timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS chunks(
  id bigserial PRIMARY KEY, doc_id bigint NOT NULL REFERENCES docs ON DELETE CASCADE,
  user_id bigint NOT NULL, body text NOT NULL, embedding vector(384),
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED);
CREATE INDEX IF NOT EXISTS chunks_user ON chunks(user_id);
CREATE TABLE IF NOT EXISTS providers(
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  type text NOT NULL, label text NOT NULL, key_enc bytea NOT NULL, key_hint text NOT NULL,
  model text NOT NULL DEFAULT '', base_url text NOT NULL DEFAULT '',
  priority int NOT NULL DEFAULT 1, enabled boolean NOT NULL DEFAULT true);
CREATE TABLE IF NOT EXISTS apps(
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  data jsonb NOT NULL DEFAULT '{}', updated timestamptz NOT NULL DEFAULT now());
"""

pool: ConnectionPool | None = None


def init():
    global pool
    pool = ConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=10,
                          kwargs={"row_factory": dict_row}, open=True)
    pool.wait(timeout=60)
    with pool.connection() as c:
        c.execute(SCHEMA)


def q(sql, *args):
    """Run one statement and return all rows (empty for statements with none)."""
    with pool.connection() as c:
        cur = c.execute(sql, args)
        return cur.fetchall() if cur.description else []


def one(sql, *args):
    rows = q(sql, *args)
    return rows[0] if rows else None
