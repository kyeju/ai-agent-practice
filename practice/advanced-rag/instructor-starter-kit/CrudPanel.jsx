import React, { useState } from 'react';

// Supabase CRUD integration test panel. Every call sends the CRUD token as a Bearer header.
async function callCrud(method, path, token, body) {
  let response;
  try {
    response = await fetch('/api/crud' + path, {
      method,
      headers: {
        Authorization: 'Bearer ' + token,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    return { ok: false, status: null, body: { detail: '네트워크 연결 실패' } };
  }
  const data = await response.json().catch(() => null);
  return { ok: response.ok, status: response.status, body: data };
}

export default function CrudPanel() {
  const [token, setToken] = useState('');
  const [content, setContent] = useState('');
  const [items, setItems] = useState(null);
  const [editing, setEditing] = useState(null); // { id, content }
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  async function run(label, method, path, body) {
    if (!token.trim() || busy) return null;
    setBusy(true);
    try {
      const r = await callCrud(method, path, token, body);
      setResult({ label, ...r });
      return r;
    } finally {
      setBusy(false);
    }
  }

  async function refresh() {
    const r = await run('READ', 'GET', '');
    if (r?.ok) setItems(r.body.items);
  }

  async function create(e) {
    e.preventDefault();
    const r = await run('CREATE', 'POST', '', { content });
    if (r?.status === 201) {
      setContent('');
      setItems((prev) => [r.body, ...(prev ?? [])]);
    }
  }

  async function saveEdit() {
    const r = await run('UPDATE', 'PUT', '/' + editing.id, { content: editing.content });
    if (r?.ok) {
      setItems((prev) => prev.map((it) => (it.id === r.body.id ? r.body : it)));
      setEditing(null);
    }
  }

  async function remove(id) {
    if (!window.confirm(`ID ${id} 데이터를 삭제할까요?`)) return;
    const r = await run('DELETE', 'DELETE', '/' + id);
    if (r?.ok) setItems((prev) => prev.filter((it) => it.id !== id));
  }

  const noToken = !token.trim();
  return (
    <section id="crud-panel" style={{ marginTop: 32, borderTop: '1px solid #ddd', paddingTop: 16 }}>
      <h2>Supabase CRUD 테스트</h2>
      <p>개인 DB schema의 crud_test 테이블에 데이터를 등록·조회·수정·삭제합니다.</p>

      <p>
        <input type="password" autoComplete="off" placeholder="CRUD API Token" value={token}
               onChange={(e) => setToken(e.target.value)} style={{ width: '100%', padding: 8, boxSizing: 'border-box' }} />
      </p>

      <form onSubmit={create}>
        <textarea required maxLength={1000} rows={3} placeholder="등록할 내용" value={content}
                  onChange={(e) => setContent(e.target.value)} style={{ width: '100%', boxSizing: 'border-box' }} />
        <p>
          <button disabled={busy || noToken || !content.trim()}>등록 (CREATE)</button>{' '}
          <button type="button" disabled={busy || noToken} onClick={refresh}>목록 조회 (READ)</button>
        </p>
      </form>

      {result && (
        <p role="status" data-operation={result.label} data-http-status={result.status ?? ''}
           style={{ fontWeight: 600, color: result.ok ? '#14532d' : '#991b1b' }}>
          {result.label} {result.ok ? 'PASS' : 'FAIL'} · HTTP {result.status ?? '네트워크 오류'}
          {!result.ok && result.body?.detail ? ` · ${typeof result.body.detail === 'string' ? result.body.detail : JSON.stringify(result.body.detail)}` : ''}
        </p>
      )}

      {items && (
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid #ccc' }}>
              <th>ID</th><th>내용</th><th>등록 시각</th><th></th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 && (
              <tr><td colSpan={4}>등록된 데이터가 없습니다.</td></tr>
            )}
            {items.map((it) => (
              <tr key={it.id} style={{ borderBottom: '1px solid #eee', verticalAlign: 'top' }}>
                <td>{it.id}</td>
                <td style={{ whiteSpace: 'pre-wrap', width: '55%' }}>
                  {editing?.id === it.id ? (
                    <textarea maxLength={1000} rows={2} value={editing.content}
                              onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                              style={{ width: '100%', boxSizing: 'border-box' }} />
                  ) : it.content}
                </td>
                <td>{new Date(it.created_at).toLocaleString()}</td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  {editing?.id === it.id ? (
                    <>
                      <button disabled={busy || !editing.content.trim()} onClick={saveEdit}>저장</button>{' '}
                      <button disabled={busy} onClick={() => setEditing(null)}>취소</button>
                    </>
                  ) : (
                    <>
                      <button disabled={busy || noToken} onClick={() => setEditing({ id: it.id, content: it.content })}>수정</button>{' '}
                      <button disabled={busy || noToken} onClick={() => remove(it.id)}>삭제</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
