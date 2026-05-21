# Arq over Celery for Async Jobs

비동기 작업 큐로 업계 표준인 Celery 대신 Arq를 선택한다. Arq는 Redis 단일 의존성, asyncio 네이티브, 설정·운영 코드가 가볍다는 장점이 있다. FastAPI + asyncio 일관성과 정합하고, 캐시·세션·rate limit으로 이미 도입된 Redis를 그대로 broker로 재사용해 인프라 1개로 통합된다.

Celery는 더 큰 생태계(Flower, beat, 풍부한 모니터링)와 검증된 대규모 사례를 가지지만, 본 시점 워크로드(IndexingJob 단위 작업, 동시 수십 건 수준)는 Arq로 충분하며 추가 복잡도가 ROI를 넘는다. 트래픽 증가로 모니터링 도구·정교한 라우팅이 필요해지면 작업 함수 인터페이스를 유지한 채 Celery로 마이그레이션 가능하다.

MVP는 더 가벼운 `FastAPI BackgroundTasks`로 시작하고, Phase 6에 Arq 워커로 전환한다.

## Considered Options

- Celery: 업계 표준이지만 async 통합 어색, 설정·운영 무거움
- FastAPI BackgroundTasks 유지: 재시작 시 작업 손실, 재시도·스케줄 미지원 → 운영 환경 부적합
- Temporal/Prefect: 워크플로 엔진, 본 규모엔 과한 인프라
