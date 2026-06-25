-- 이슈 #10 / GET /ask/history keyset(커서) 페이지네이션
-- 정렬키가 (created_at, ask_id) 복합으로 바뀌어, ask_id 까지 커버하는 인덱스로 교체한다.
-- created_at 동률 시 ask_id 타이브레이크 비교/정렬이 인덱스로 완전 지원된다.

drop index if exists ask_history_user_video_created_idx;

create index ask_history_user_video_created_ask_idx
    on ask_history (user_id, video_id, created_at desc, ask_id desc);
