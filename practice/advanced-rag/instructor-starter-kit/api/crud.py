"""CRUD integration test API (Supabase PostgreSQL, personal schema).

All endpoints require CRUD_ENABLED=1 and `Authorization: Bearer <CRUD_API_TOKEN>`.
Settings come from real environment variables first (Vercel), then from the
starter kit's .env (local). The .env values are read into a private dict only,
so loading them never changes the environment of the existing RAG/Agent APIs.
"""
import os
import secrets
from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix="/api/crud", tags=["CRUD"])

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
_file_values = dotenv_values(_ENV_FILE) if _ENV_FILE.is_file() else {}
TABLE = "crud_test"
LIST_LIMIT = 100


def _cfg(key: str) -> str:
    value = os.environ.get(key)
    if value is None:
        value = _file_values.get(key)
    return (value or "").strip()


class CrudBody(BaseModel):
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("content must contain visible characters")
        return v


def check_authorization(authorization: str) -> None:
    if _cfg("CRUD_ENABLED") != "1":
        raise HTTPException(403, "CRUD is disabled")
    token = _cfg("CRUD_API_TOKEN")
    if not token or not secrets.compare_digest(
        authorization.encode("utf-8"), ("Bearer " + token).encode("utf-8")
    ):
        raise HTTPException(403, "Unauthorized CRUD request")


def get_connection():
    """Open a connection and verify it is the expected personal account and schema."""
    import psycopg  # lazy: a missing driver must not break the RAG API import

    try:
        conn = psycopg.connect(
            host=_cfg("DB_HOST"),
            port=int(_cfg("DB_PORT") or "5432"),
            dbname=_cfg("DB_NAME"),
            user=_cfg("DB_USER"),
            password=_cfg("DB_PASSWORD"),
            sslmode=_cfg("DB_SSLMODE") or "require",
            connect_timeout=10,
        )
    except Exception:
        raise HTTPException(503, "Database connection failed")

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_user, current_schema()")
            db_user, db_schema = cur.fetchone()
        if db_user != _cfg("DB_USER").split(".")[0]:
            raise HTTPException(403, "DB account mismatch")
        if db_schema != _cfg("DB_SCHEMA"):
            raise HTTPException(403, "DB schema mismatch")
        return conn
    except HTTPException:
        conn.close()
        raise
    except Exception:
        conn.close()
        raise HTTPException(503, "Database connection failed")


def _run(sql_text: str, params: tuple, fetch: str, error: str):
    """Execute one statement on the personal schema's test table and commit."""
    from psycopg import sql

    conn = get_connection()
    try:
        with conn:  # commits on success, rolls back on error, then closes
            with conn.cursor() as cur:
                table = sql.Identifier(_cfg("DB_SCHEMA"), TABLE)
                cur.execute(sql.SQL(sql_text).format(table), params)
                return cur.fetchall() if fetch == "all" else cur.fetchone()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, error)


def _item(row) -> dict:
    return {"id": row[0], "content": row[1], "created_at": row[2]}


@router.get("/health")
def crud_health(authorization: str = Header(default="")):
    check_authorization(authorization)
    get_connection().close()
    return {"status": "ok", "module": "crud", "database_connected": True}


@router.get("")
def list_items(authorization: str = Header(default="")):
    check_authorization(authorization)
    rows = _run(
        "SELECT id, content, created_at FROM {} ORDER BY id DESC LIMIT %s",
        (LIST_LIMIT,), "all", "Data read failed",
    )
    return {"status": "success", "operation": "READ", "count": len(rows), "items": [_item(r) for r in rows]}


@router.post("", status_code=201)
def create_item(body: CrudBody, authorization: str = Header(default="")):
    check_authorization(authorization)
    row = _run(
        "INSERT INTO {} (content) VALUES (%s) RETURNING id, content, created_at",
        (body.content,), "one", "Data creation failed",
    )
    return {"status": "success", "operation": "CREATE", **_item(row)}


@router.put("/{item_id}")
def update_item(item_id: int, body: CrudBody, authorization: str = Header(default="")):
    check_authorization(authorization)
    row = _run(
        "UPDATE {} SET content = %s WHERE id = %s RETURNING id, content, created_at",
        (body.content, item_id), "one", "Data update failed",
    )
    if row is None:
        raise HTTPException(404, "Item not found")
    return {"status": "success", "operation": "UPDATE", **_item(row)}


@router.delete("/{item_id}")
def delete_item(item_id: int, authorization: str = Header(default="")):
    check_authorization(authorization)
    row = _run(
        "DELETE FROM {} WHERE id = %s RETURNING id",
        (item_id,), "one", "Data deletion failed",
    )
    if row is None:
        raise HTTPException(404, "Item not found")
    return {"status": "success", "operation": "DELETE", "id": row[0]}
