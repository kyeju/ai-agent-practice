# My Safety RAG Portfolio

## Chapter 01 — Basic RAG baseline

- 서비스 목적과 대상 사용자: 현장 작업자·안전관리자가 안전대 사용 지침을 질문하면 공개 안전자료(KOSHA 안전대 OPL)를 근거로 답하는 교육용 파일럿. 현장 안전 판단을 대체하지 않는다.
- 전체 아키텍처와 오늘 구현한 빌딩블록: PDF 파싱 → 품질 게이트 → 청킹(1000자, step 800) → 임베딩 → Supabase Postgres(pgvector) 개인 스키마 저장 → 벡터 검색(Top-K) → LLM 답변(LangGraph) → React UI. LangSmith로 Trace 기록.
- 직접 수정한 기능 및 파일:
  - `src.jsx`: 제목·배경색 개인화, 응답의 검색 후보 근거(문서명·페이지) 목록 표시. sources가 없으면 "표시할 검색 후보가 없습니다" 문구.
  - `scripts/ingest.py`, `scripts/personal_db.py`, `api/index.py`: 개인 DB 스키마로 적재·검색하도록 `RAG_DB_BACKEND=postgres` 경로 추가(계정·스키마 불일치 시 임베딩 전에 중단).
  - `tests/`: 개인 DB 경로 테스트 15개와 실제 DB·`.env` 접근 차단 안전망.
- 데이터셋 버전 / 모델 / 임베딩 / Top-K: KOSHA 안전대 OPL 웹용 PDF 1건(3페이지, 3청크) / 채팅 모델 `.env` 설정값 / text-embedding-3-small(1536차원) / Top-K 4(문서상 3청크 반환).
- 실제 측정한 지표와 한계 (LIVE 부분 기준선, 3문항):
  - 관련 질문: 기대 페이지(3쪽) 1위, 유사도 0.55, 약 9.8초.
  - 복합 질문: 2·1쪽 상위, 두 개념 구분 답변, 약 8.8초.
  - 무관 질문: 최고 유사도 0.09, 답변 보류 적절. 단, 보류 답변에도 근거 표기가 붙는 점은 개선 필요.
  - 한계: 문서 1건·3문항의 부분 기준선이며 공식 개발셋 전체 평가는 미실행(HOLD).
- 테스트/빌드 결과: `pytest tests` 365 passed, `npm run build` 성공, MOCK 회귀 M01(regulation·보류·sources=[]), M02(prevention), M03(빈/공백 질문 422), M04(승인 없는 LIVE 403) 통과. LIVE UI 근거 목록 확인은 NOT_RUN(API LIVE 응답에서는 3·1·2쪽 후보 확인).
- Preview URL (공개 가능할 때): https://ax2-kyeju-git-day1-ui-kant-01.vercel.app (Vercel 로그인 필요한 보호 Preview, `day1-ui` 브랜치)
  - 확인 커밋 `f86fb57`, 상태 Ready, 2026-12-10 확인.
  - `/api/health` → status=ok, mode=instructor-poc.
  - MOCK `안전대 예방` → HTTP 200, mode=MOCK, route=prevention, sources=[], 보류 답변. 화면에 개인화 제목과 "표시할 검색 후보가 없습니다" 표시.
  - 토큰 없는 live=true → HTTP 403.
- 다음 Chapter에서 개선할 점: 보류 시 근거 표기 제거, 문서 수 확대와 공식 개발셋 평가, 유사도 임계값 기반 보류 기준, 근거 원문 링크.
