# Notes Indexed as RAG Source

사용자가 작성·누적한 Note도 RAG 인덱스에 포함한다(`source: note`). Note 3필드(transcript_distilled, learner_questions, learner_insights)를 통합 텍스트로 묶어 Chunk로 변환하고, 다른 Source와 동일 Qdrant collection에 적재한다(ADR 0003).

이 결정은 두 가지 사용 케이스를 가능하게 한다: (1) "내가 정리한 부분 다시 찾기" — `note_recall` Route가 `source: note` + `user_id` 필터로 검색, (2) 단일 영상 학습 단계에서 누적된 Note가 다중 영상 cross-search 단계(Phase 7)로 확장될 때 사용자별 지식베이스의 1차 검색 대상이 됨. Note를 인덱스에 포함하지 않으면 사용자의 학습 자산이 검색 흐름과 분리되어, 코넬노트의 "능동 학습 누적" 가치가 단순 메모 저장 수준으로 축소된다.

## Considered Options

- Note는 DB에만 저장, 검색 시 미포함: 사용자 학습 자산을 RAG에서 활용 불가
- Note 전용 별도 collection: 단일 collection 결정(ADR 0003)과 충돌, cross-source 검색 불가
