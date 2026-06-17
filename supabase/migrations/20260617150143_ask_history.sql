-- 이슈 #10 / PRD §Schema (Postgres) / ADR 0008
-- ask_history (사용자 산출물): 모든 Ask 결과(성공·근거부족·인프라오류)를 보존. 디버깅·Phase 2 평가 재현.
-- RLS 로 본인 row 만 조회. 쓰기는 service_role 어댑터(AskHistoryStore)가 RLS 우회.

-- ---------------------------------------------------------------------------
-- ask_history: Ask 1회 = 1 row. video_id 는 videos.video_id(YouTube 11자 text)를 참조.
-- 라이브러리 제거(users_videos 행 삭제)는 videos 를 지우지 않으므로 ask_history 는 유지된다.
-- ---------------------------------------------------------------------------
create table ask_history (
    ask_id     uuid        primary key,
    user_id    uuid        not null references auth.users (id) on delete cascade,
    video_id   text        not null references videos (video_id) on delete cascade,
    query      text        not null,
    answer     text,                                   -- null = 인프라오류(답변 생성 전 실패)
    citations  jsonb,
    route      text,
    latency_ms integer,
    error_code text,                                   -- null = 성공, 그 외 no_grounding / internal_error 등
    created_at timestamptz not null default now()
);

-- 목록 조회(GET /ask/history?video_id=, created_at desc)용 인덱스.
create index ask_history_user_video_created_idx
    on ask_history (user_id, video_id, created_at desc);

-- ---------------------------------------------------------------------------
-- RLS (ADR 0008): 본인 row 만 조회. insert 정책 없음 — 저장은 service_role 어댑터가 RLS 를 우회하며,
-- 클라이언트는 읽기만 한다. RLS 는 직접/anon 접근에 대한 방어선.
-- ---------------------------------------------------------------------------
alter table ask_history enable row level security;
create policy ask_history_owner on ask_history
    for select using (user_id = auth.uid());
