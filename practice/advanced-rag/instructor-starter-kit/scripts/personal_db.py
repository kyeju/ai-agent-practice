"""9-A 보충: 개인 DB 계정(psycopg)으로 {DB_SCHEMA}.poc_chunks에 청크를 저장한다.

공용 Supabase 프로젝트의 학생은 service_role 키 없이 본인 DB 계정과 개인 Schema만 사용한다.
설정은 .env(또는 환경변수)의 DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA.
연결 직후 current_user / current_schema()를 확인하고, 다르면 임베딩 전에 적재를 중단한다.
"""
from __future__ import annotations

import os

REQUIRED = ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SCHEMA")
TABLE = "poc_chunks"
CONNECT_TIMEOUT_S = 10


class PersonalDbError(RuntimeError):
    """설정 누락, 연결 실패, 계정/Schema 불일치. 메시지에 비밀값을 넣지 않는다."""


def _env(key: str) -> str:
    return (os.environ.get(key) or "").strip()


def personal_db_configured() -> bool:
    return all(_env(k) for k in ("DB_USER", "DB_SCHEMA"))


def ingest_db_backend() -> str:
    """postgres(개인 DB 계정) 또는 supabase(기존 REST, 독립 프로젝트에서 강사 승인 시).

    RAG_DB_BACKEND가 있으면 그 값을 따르고, 없으면 SUPABASE_URL이 비어 있고 DB_USER/DB_SCHEMA가
    설정된 경우 postgres를 고른다. 그 밖에는 기존 동작(supabase)을 유지한다."""
    explicit = _env("RAG_DB_BACKEND").lower()
    if explicit:
        if explicit not in ("postgres", "supabase"):
            raise PersonalDbError("RAG_DB_BACKEND must be postgres or supabase")
        return explicit
    if not _env("SUPABASE_URL") and personal_db_configured():
        return "postgres"
    return "supabase"


def _vector_literal(values) -> str:
    return "[" + ",".join(repr(float(x)) for x in values) + "]"


class PersonalChunkStore:
    """한 번의 적재 동안 연결 하나를 유지한다. store()는 배치 하나를 한 트랜잭션으로 저장한다."""

    def __init__(self, conn, schema: str):
        from psycopg import sql
        self.conn = conn
        self.schema = schema
        self._insert = sql.SQL(
            "INSERT INTO {} (id, source, page, content, embedding) VALUES (%s, %s, %s, %s, %s::vector) "
            "ON CONFLICT (id) DO UPDATE SET source = EXCLUDED.source, page = EXCLUDED.page, "
            "content = EXCLUDED.content, embedding = EXCLUDED.embedding"
        ).format(sql.Identifier(schema, TABLE))

    def store(self, batch: list[dict]) -> int:
        params = [(r["id"], r["source"], r["page"], r["content"], _vector_literal(r["embedding"])) for r in batch]
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.executemany(self._insert, params)
        return len(params)

    def match(self, query_embedding, match_count: int = 4) -> list[dict]:
        """{schema}.poc_match_chunks 호출 (기존 RPC와 같은 결과 형식: id, source, page, content, similarity)."""
        from psycopg import sql
        query = sql.SQL("SELECT id, source, page, content, similarity FROM {}(%s::vector, %s)").format(
            sql.Identifier(self.schema, "poc_match_chunks"))
        with self.conn.cursor() as cur:
            cur.execute(query, (_vector_literal(query_embedding), int(match_count)))
            rows = cur.fetchall()
        return [{"id": r[0], "source": r[1], "page": r[2], "content": r[3], "similarity": float(r[4])} for r in rows]

    def close(self) -> None:
        self.conn.close()


def connect_store() -> PersonalChunkStore:
    missing = [k for k in REQUIRED if not _env(k)]
    if missing:
        raise PersonalDbError(f"missing DB settings: {', '.join(missing)}")
    schema = _env("DB_SCHEMA")
    expected_user = _env("DB_USER").split(".")[0]  # pooler 계정은 user.project_ref 형식
    try:
        import psycopg
        from psycopg import sql
        conn = psycopg.connect(host=_env("DB_HOST"), port=int(_env("DB_PORT") or "5432"), dbname=_env("DB_NAME"),
                               user=_env("DB_USER"), password=_env("DB_PASSWORD"),
                               sslmode=_env("DB_SSLMODE") or "require", connect_timeout=CONNECT_TIMEOUT_S,
                               autocommit=True)
    except Exception as exc:  # noqa: BLE001 - 예외 본문에 접속 정보가 섞일 수 있어 타입만 남긴다
        raise PersonalDbError(f"DB connection failed ({type(exc).__name__})") from None
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SET search_path = {}, extensions, public").format(sql.Identifier(schema)))
            cur.execute("SELECT current_user, current_schema(), to_regclass(%s)::text",
                        (f"{schema}.{TABLE}",))
            user, current_schema, table = cur.fetchone()
    except Exception as exc:  # noqa: BLE001
        conn.close()
        raise PersonalDbError(f"DB check failed ({type(exc).__name__})") from None
    if user != expected_user or current_schema != schema:
        conn.close()
        raise PersonalDbError("DB account/schema mismatch: load stopped before embedding")
    if table is None:
        conn.close()
        raise PersonalDbError(f"table {schema}.{TABLE} not found: create it first (supabase/{schema}_schema.sql)")
    return PersonalChunkStore(conn, schema)
