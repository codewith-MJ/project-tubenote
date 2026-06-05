# Single Qdrant Collection with Source Payload

Multi-indexing RAG에서 Source(caption / summary / ocr / vision / note)별로 Qdrant collection을 분리하는 것이 직관적이지만, 단일 collection + payload `source` 필드로 구분하는 방식을 선택했다. 동일 임베딩 차원(bge-m3 1024d)을 공유하고, Specialist가 `source` 필터로 검색 범위를 좁히는 패턴이 더 단순하다.

이 결정은 되돌리기 비용이 크다(collection 분리로 마이그레이션 시 데이터 재적재 필요). 그럼에도 단일 collection을 택한 이유: (1) 향후 cross-source 검색(예: caption + note 동시 매칭) 시 추가 작업 없이 가능, (2) 컬렉션 관리·백업·모니터링 단일화, (3) 사용자 격리는 payload `user_id`로 충분(영상은 글로벌 공유, 노트만 사용자별).

이 단일 collection을 운영할 벡터 저장소로 Qdrant를 사용한다. `source`(caption/summary/note/ocr/vision)·`video_id`·`user_id` payload 필터가 검색마다 겹치고, source 종류는 Phase 3(note)·Phase 5(ocr/vision 멀티모달)에서 늘어난다. Qdrant는 payload 인덱스 기반 filtered ANN(필터 선택도가 높아도 top-k를 온전히 채움)과 한 point에 텍스트·이미지 벡터를 함께 두는 named vector를 네이티브로 지원해 이 다중 source·멀티모달 워크로드에 부합한다.

## Considered Options

- Source별 collection 분리: 격리 강하지만 cross-source 검색 어려움, 운영 복잡
- 사용자별 collection: 인덱스 폭증, 글로벌 공유 영상과 모순
- Supabase pgvector: 기존 Postgres에 통합돼 인프라가 단순(추가 컨테이너 없음)하나, HNSW+`WHERE`의 filtered-ANN 약점(필터 선택도가 높으면 top-k under-return)과 멀티모달 named vector의 수동 구성이 다중 source·멀티모달 확장에서 부담
