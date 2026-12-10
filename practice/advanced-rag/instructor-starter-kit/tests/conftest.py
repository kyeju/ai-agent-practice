"""모든 테스트 공통 안전장치: 테스트는 실제 DB에 절대 연결하지 않는다.

로컬 .env에 RAG_DB_BACKEND=postgres와 개인 DB 계정이 있어도, ingest.main()의 load_dotenv()가 그 값을
os.environ에 올려 이후 테스트가 실제 개인 DB(poc_chunks)에 쓰는 일을 막는다.
"""
import pytest

DB_KEYS = ("RAG_DB_BACKEND", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SSLMODE", "DB_SCHEMA")


@pytest.fixture(autouse=True)
def _never_touch_real_db(monkeypatch):
    for key in DB_KEYS:
        monkeypatch.delenv(key, raising=False)
    import dotenv
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    import psycopg

    def refuse(*a, **k):
        raise AssertionError("tests must never open a real database connection")
    monkeypatch.setattr(psycopg, "connect", refuse)
