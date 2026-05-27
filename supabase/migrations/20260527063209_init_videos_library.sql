-- 이슈 #4 / PRD §Schema (Postgres) / ADR 0008
-- videos·chapters 는 글로벌(공개 읽기), 사용자 산출물(users_videos·indexing_jobs)만 RLS 격리.
-- 이 슬라이스는 videos·users_videos·indexing_jobs 3개만 생성. chapters 는 인덱싱 파이프라인(#5)에서.

-- ---------------------------------------------------------------------------
-- videos (글로벌): 같은 영상은 1회만 인덱싱. video_id 는 YouTube 11자 ID.
-- ---------------------------------------------------------------------------
create table videos (
    video_id     text        primary key,
    title        text        not null,
    duration_sec integer     not null check (duration_sec >= 0),
    indexed_at   timestamptz,                                  -- null = 미인덱싱(본 슬라이스 기본값)
    created_at   timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- users_videos (사용자 라이브러리): 어떤 사용자가 어떤 글로벌 영상을 담았는가.
-- ---------------------------------------------------------------------------
create table users_videos (
    user_id  uuid        not null references auth.users (id) on delete cascade,
    video_id text        not null references videos (video_id) on delete cascade,
    added_at timestamptz not null default now(),
    primary key (user_id, video_id)
);

-- ---------------------------------------------------------------------------
-- indexing_jobs: 1 영상 등록 = 1 job. 상태 전이 pending → running → completed | failed (CONTEXT).
-- updated_at 은 트리거 없이 애플리케이션(JobStore)이 상태 전이마다 갱신한다(#5).
-- ---------------------------------------------------------------------------
create table indexing_jobs (
    job_id       uuid        primary key default gen_random_uuid(),
    user_id      uuid        not null references auth.users (id) on delete cascade,
    video_id     text        not null references videos (video_id) on delete cascade,
    status       text        not null default 'pending'
                 check (status in ('pending', 'running', 'completed', 'failed')),
    stage        text,                                          -- 현재 Stage 명(transcript_fetch 등), 대기 중 null
    stage_index  integer     not null default 0,
    total_stages integer,                                       -- 애플리케이션이 등록 시 설정
    error        jsonb,
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now()
);

-- 동시 인덱싱 방지: 한 영상에 진행 중(pending|running) job 은 최대 1개.
-- 두 사용자가 동시 등록 시 두 번째 insert 는 여기서 충돌 → 애플리케이션이 기존 job 공유(202)로 변환.
create unique index indexing_jobs_active_video_uq
    on indexing_jobs (video_id)
    where status in ('pending', 'running');

-- ---------------------------------------------------------------------------
-- RLS (ADR 0008): 사용자 산출물만 user_id = auth.uid() 격리. videos 는 공개 읽기.
-- 글로벌 테이블 쓰기·타 사용자 job 조회(202 find_running_by_video)는 service_role 이 RLS 우회.
-- ---------------------------------------------------------------------------
alter table videos enable row level security;
create policy videos_public_read on videos
    for select using (true);

alter table users_videos enable row level security;
create policy users_videos_select_own on users_videos
    for select using (user_id = auth.uid());
create policy users_videos_insert_own on users_videos
    for insert with check (user_id = auth.uid());
create policy users_videos_delete_own on users_videos
    for delete using (user_id = auth.uid());

alter table indexing_jobs enable row level security;
create policy indexing_jobs_select_own on indexing_jobs
    for select using (user_id = auth.uid());
create policy indexing_jobs_insert_own on indexing_jobs
    for insert with check (user_id = auth.uid());
create policy indexing_jobs_update_own on indexing_jobs
    for update using (user_id = auth.uid()) with check (user_id = auth.uid());
