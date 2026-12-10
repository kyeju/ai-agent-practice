-- 개인 스키마(ax2_kyeju)용 RAG 테이블·검색 함수
-- 원본 supabase/schema.sql(public 기준)을 개인 DB 계정용으로 옮긴 버전.
--  * vector 확장은 이미 extensions 스키마에 있으므로 create extension은 생략
--  * service_role / anon / authenticated 권한 줄은 개인 계정 방식에서 불필요하여 제외
--  * 테이블 소유자는 본인 계정(ax2_kyeju_user)이므로 RLS를 켜도 본인 접근은 유지됨
set search_path = ax2_kyeju, extensions;

create table if not exists ax2_kyeju.poc_chunks (
  id text primary key,
  source text not null,
  page integer not null,
  content text not null,
  embedding extensions.vector(1536) not null
);
alter table ax2_kyeju.poc_chunks enable row level security;
revoke all on ax2_kyeju.poc_chunks from public;

create or replace function ax2_kyeju.poc_match_chunks(
  query_embedding extensions.vector(1536),
  match_count integer default 4
)
returns table(id text, source text, page integer, content text, similarity double precision)
language sql stable security invoker
set search_path = ax2_kyeju, extensions
as $$
  select c.id, c.source, c.page, c.content, 1 - (c.embedding <=> query_embedding)
  from ax2_kyeju.poc_chunks c
  order by c.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 10)
$$;
revoke execute on function ax2_kyeju.poc_match_chunks(extensions.vector, integer) from public;
