-- 이슈 #62 U4 / overview→factual fallback 기록
-- overview 인용 검증 0건 → factual 재검색 fallback 발동 시, 라우터 원 분류(original_route)와
-- 발동 여부(fallback_used)를 기록한다. route 컬럼은 fallback 으로 factual 로 교정돼 저장되므로,
-- original_route 없이는 "원래 overview 오분류였다"는 정보가 소실된다.
alter table ask_history
    add column original_route text,
    add column fallback_used  boolean not null default false;
