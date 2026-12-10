"""9-A 보충: 개인 DB 계정(psycopg) 적재 경로. 실제 DB/임베딩 호출 없이 fake로 검증한다."""
import pytest

import scripts.ingest as ingest
import scripts.personal_db as pdb
from tests.test_ingest_pipeline import Spy, ko_pdf  # noqa: F401  (fixture)

DB_ENV = {"DB_HOST": "db.test", "DB_PORT": "5432", "DB_NAME": "postgres", "DB_USER": "ax2_test_user.ref",
          "DB_PASSWORD": "placeholder", "DB_SSLMODE": "require", "DB_SCHEMA": "ax2_test"}


@pytest.fixture
def db_env(monkeypatch):
    for k, v in DB_ENV.items():
        monkeypatch.setenv(k, v)
    for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "RAG_DB_BACKEND"):
        monkeypatch.delenv(k, raising=False)


class FakeStore:
    def __init__(self):
        self.batches, self.closed = [], False

    def store(self, batch):
        self.batches.append([dict(r) for r in batch])
        return len(batch)

    def close(self):
        self.closed = True


def test_backend_auto_selects_postgres_without_supabase_url(db_env):
    assert pdb.ingest_db_backend() == "postgres"


def test_backend_keeps_supabase_when_url_is_set(db_env, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://db.test")
    assert pdb.ingest_db_backend() == "supabase"


def test_backend_explicit_and_invalid(db_env, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://db.test")
    monkeypatch.setenv("RAG_DB_BACKEND", "postgres")
    assert pdb.ingest_db_backend() == "postgres"
    monkeypatch.setenv("RAG_DB_BACKEND", "mysql")
    with pytest.raises(pdb.PersonalDbError):
        pdb.ingest_db_backend()


def test_postgres_path_stores_every_chunk_and_closes(db_env, monkeypatch, ko_pdf):  # noqa: F811
    spy, fake = Spy(), FakeStore()
    monkeypatch.setattr(ingest, "connect_store", lambda: fake)
    code, rep = ingest.run(ko_pdf, approved=True, embedder_factory=spy.embedder)
    stored = [r for b in fake.batches for r in b]
    assert code == 0 and rep.stage == "done"
    assert [r["id"] for r in stored] == rep.chunk_ids
    assert all(len(r["embedding"]) == 4 for r in stored)
    assert rep.db_writes == len(fake.batches) and fake.closed
    assert rep.db_http_requests is None  # REST client not used


def test_account_or_schema_mismatch_stops_before_embedding(db_env, monkeypatch, ko_pdf):  # noqa: F811
    spy = Spy()

    def mismatch():
        raise pdb.PersonalDbError("DB account/schema mismatch: load stopped before embedding")
    monkeypatch.setattr(ingest, "connect_store", mismatch)
    code, rep = ingest.run(ko_pdf, approved=True, embedder_factory=spy.embedder)
    assert code == 2 and rep.stage == "db_check" and rep.error["kind"] == "DB_SETUP"
    assert rep.embedding_calls == 0 and rep.db_writes == 0
    assert not any(e.startswith("embed:") for e in spy.events)


def test_dry_run_never_touches_db(db_env, monkeypatch, ko_pdf):  # noqa: F811
    def boom():
        raise AssertionError("dry-run must not connect")
    monkeypatch.setattr(ingest, "connect_store", boom)
    code, rep = ingest.run(ko_pdf, approved=False, dry_run=True)
    assert code == 0 and rep.embedding_calls == 0 and rep.db_writes == 0


def test_store_failure_is_exit_4_and_still_closes(db_env, monkeypatch, ko_pdf):  # noqa: F811
    spy, fake = Spy(), FakeStore()

    def fail(batch):
        raise RuntimeError("insert failed")
    fake.store = fail
    monkeypatch.setattr(ingest, "connect_store", lambda: fake)
    code, rep = ingest.run(ko_pdf, approved=True, embedder_factory=spy.embedder)
    assert code == 4 and rep.db_writes == 1 and fake.closed


def test_connect_store_requires_settings(monkeypatch):
    for k in DB_ENV:
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(pdb.PersonalDbError, match="missing DB settings"):
        pdb.connect_store()


def test_chunk_store_uses_schema_table_and_on_conflict():
    class Cur:
        def __init__(self, log):
            self.log = log

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def executemany(self, query, params):
            self.log.append((query, params))

    class Tx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Conn:
        def __init__(self):
            self.log = []

        def transaction(self):
            return Tx()

        def cursor(self):
            return Cur(self.log)

    conn = Conn()
    store = pdb.PersonalChunkStore(conn, "ax2_test")
    assert store.store([{"id": "h:1:0", "source": "a.pdf", "page": 1, "content": "x", "embedding": [0.5, 1]}]) == 1
    query, params = conn.log[0]
    text = query.as_string(None)
    assert '"ax2_test"."poc_chunks"' in text and "ON CONFLICT (id) DO UPDATE" in text
    assert params == [("h:1:0", "a.pdf", 1, "x", "[0.5,1.0]")]


# ---- 검색(retrieve) 경로와 안전장치 ----

class FakeEmbeddings:
    calls = 0

    def __init__(self, *a, **k):
        pass

    def embed_query(self, text):
        FakeEmbeddings.calls += 1
        return [0.25, 0.5]


class FakeSearchStore(FakeStore):
    schema = "ax2_test"

    def match(self, vector, count):
        self.asked = (vector, count)
        return [{"id": "h:1:0", "source": "a.pdf", "page": 1, "content": "근거", "similarity": 0.9}]


@pytest.fixture
def live_env(db_env, monkeypatch):
    import langchain_openai
    monkeypatch.setattr(langchain_openai, "OpenAIEmbeddings", FakeEmbeddings)
    monkeypatch.setenv("RAG_DB_BACKEND", "postgres")
    for k in ("RAG_DATA_MODE", "RETRIEVAL_RPC", "ONLINE_INGEST_MODE"):
        monkeypatch.delenv(k, raising=False)
    FakeEmbeddings.calls = 0


def test_retrieve_uses_personal_schema_function(live_env, monkeypatch):
    from api import index
    fake = FakeSearchStore()
    monkeypatch.setattr(pdb, "connect_store", lambda: fake)
    out = index.retrieve({"question": "안전대 점검", "live": True})
    assert out["evidence"][0]["id"] == "h:1:0" and fake.asked == ([0.25, 0.5], 4)
    assert out["usage"]["retrieval"] == {"backend": "postgres", "schema": "ax2_test"} and fake.closed


def test_retrieve_postgres_rejects_hybrid_before_any_call(live_env, monkeypatch):
    from api import index
    monkeypatch.setenv("RAG_DATA_MODE", "hybrid")
    monkeypatch.setattr(pdb, "connect_store", lambda: pytest.fail("must not connect"))
    with pytest.raises(ValueError, match="RAG_DB_BACKEND=postgres"):
        index.retrieve({"question": "안전대", "live": True})
    assert FakeEmbeddings.calls == 0


def test_retrieve_mismatch_fails_before_embedding(live_env, monkeypatch):
    from api import index

    def mismatch():
        raise pdb.PersonalDbError("DB account/schema mismatch: load stopped before embedding")
    monkeypatch.setattr(pdb, "connect_store", mismatch)
    with pytest.raises(pdb.PersonalDbError):
        index.retrieve({"question": "안전대", "live": True})
    assert FakeEmbeddings.calls == 0


def test_mock_query_never_touches_db(live_env, monkeypatch):
    from api import index
    monkeypatch.setattr(pdb, "connect_store", lambda: pytest.fail("MOCK must not connect"))
    assert index.retrieve({"question": "안전대", "live": False}) == {"evidence": []}


def test_safety_net_blocks_real_db_connection(db_env):
    import psycopg
    with pytest.raises(AssertionError, match="never open a real database"):
        psycopg.connect(host="x")
    with pytest.raises(pdb.PersonalDbError, match="connection failed"):
        pdb.connect_store()


def test_safety_net_ignores_local_env_file():
    import os

    import dotenv
    dotenv.load_dotenv()  # conftest가 no-op으로 바꿔 두었으므로 로컬 .env가 올라오지 않는다
    assert not os.environ.get("RAG_DB_BACKEND") and not os.environ.get("DB_PASSWORD")
