-- 이슈 #5 / ADR 0011 (Chapter는 LLM 의미 분할로 생성, native·시간 윈도우 미사용)
-- 직전 chapters 마이그레이션은 native 챕터·10분 윈도우 fallback 모델을 전제로 title 을
-- nullable 로 두었으나, 확정 모델에서 Chapter 는 LLM 분할로만 생성되어 항상 제목을 가진다
-- (domain Chapter.title 도 non-optional). title 을 NOT NULL 로 올려 DB 를 모델에 맞춘다.
alter table chapters
    alter column title set not null;

comment on column chapters.title is
    'Chapter(목차) 제목. LLM 의미 분할이 항상 부여 (native·윈도우 fallback 없음, ADR 0011).';
