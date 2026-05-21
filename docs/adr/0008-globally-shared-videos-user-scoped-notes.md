# Globally Shared Videos, User-scoped Notes

YouTube 영상은 공개 자원이므로 같은 영상을 여러 사용자가 등록해도 인덱싱은 1회만 수행한다(`videos`, `chapters`, `chunks` 테이블은 글로벌, `video_id` PK). 사용자별 격리는 `notes`, `ask_history`, `bookmarks` 등 사용자 산출물에만 적용한다(`user_id` FK).

이 결정은 (1) 동일 영상 재인덱싱(STT·Vision API 호출) 비용을 사용자 수만큼 절감, (2) 다른 사용자가 이미 인덱싱한 영상은 즉시 Ask 가능 → 첫 사용자 경험 단축, (3) Supabase Row Level Security 정책이 사용자 산출물 테이블에만 적용되어 정책 단순화. Qdrant 인덱스도 영상 chunk는 글로벌, Note chunk만 `user_id` payload로 격리한다.

## Considered Options

- 사용자별 모든 데이터 격리: 동일 영상 재인덱싱으로 비용·시간 낭비, Qdrant 인덱스 폭증
- 영상도 사용자 소유 모델: YouTube 영상의 공개 특성과 불일치, 데이터 모델 부자연
