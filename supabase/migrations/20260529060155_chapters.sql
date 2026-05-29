-- 이슈 #5 / 인덱싱 파이프라인 Stage 2(chapter_split) 산출물 저장.
-- chapters 는 videos 와 같은 글로벌 테이블(공개 읽기). 쓰기는 service_role 이 RLS 우회.
-- 한 영상을 의미/시간 구간으로 나눈 결과이며, Chunk·요약·노트의 상위 기준 단위(CONTEXT Chapter).

-- ---------------------------------------------------------------------------
-- chapters (글로벌): video 1개 = chapter N개. chapter_index 는 영상 내 0-based 순서.
-- title 은 native 챕터일 때만 채워지고, 10분 윈도우 fallback 은 null(표시용 라벨은 UI 책임).
-- ---------------------------------------------------------------------------
create table chapters (
    chapter_id    uuid        primary key default gen_random_uuid(),
    video_id      text        not null references videos (video_id) on delete cascade,
    chapter_index integer     not null,
    title         text,                                          -- null = 윈도우 fallback(제목 없음)
    start_sec     integer     not null check (start_sec >= 0),
    end_sec       integer     not null check (end_sec >= start_sec),
    unique (video_id, chapter_index)
);

-- ---------------------------------------------------------------------------
-- RLS (ADR 0008): videos 와 동일하게 공개 읽기. 쓰기(upsert)는 ChapterStore 가 service_role 로 수행.
-- ---------------------------------------------------------------------------
alter table chapters enable row level security;
create policy chapters_public_read on chapters
    for select using (true);
