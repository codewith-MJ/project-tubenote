"""ProgressPublisher 인메모리 구현 — 단일 프로세스 pub/sub (Phase 6: Redis pub/sub).

워커(BackgroundTasks 스레드)가 publish 하고, SSE 엔드포인트(이벤트루프)가 subscribe 해
같은 프로세스 안에서 이벤트를 주고받는다. 구독자별 큐는 thread-safe 한 queue.Queue 라
스레드 경계를 그대로 넘으며(별도 loop 결합 불필요), SSE 측이 blocking get 을
asyncio.to_thread 로 오프로드해 이벤트루프를 막지 않는다.

이벤트 이력은 보관하지 않는다 — 구독 전 발행분은 버려지고, 늦은 구독자의 현재 상태는
JobStore 스냅샷(SSE 첫 이벤트)이 채운다.
"""

import queue
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from ports.progress_publisher import ProgressEvent


class Subscription:
    """한 구독자의 이벤트 큐. get 은 timeout 초과 시 queue.Empty 를 던진다."""

    def __init__(self) -> None:
        self._queue: queue.Queue[ProgressEvent] = queue.Queue()

    def put(self, event: ProgressEvent) -> None:
        self._queue.put(event)

    def get(self, timeout: float) -> ProgressEvent:
        return self._queue.get(timeout=timeout)


class InMemoryProgressBroker:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[Subscription]] = {}
        self._lock = threading.Lock()  # 레지스트리 변경·조회 보호(워커/SSE 스레드 동시 접근)

    def publish(self, job_id: str, event: ProgressEvent) -> None:
        with self._lock:
            subs = list(self._subscribers.get(job_id, ()))
        for sub in subs:  # 락 밖에서 put — 큐 자체가 thread-safe
            sub.put(event)

    @contextmanager
    def subscribe(self, job_id: str) -> Iterator[Subscription]:
        sub = Subscription()
        with self._lock:
            self._subscribers.setdefault(job_id, []).append(sub)
        try:
            yield sub
        finally:
            with self._lock:
                subs = self._subscribers.get(job_id)
                if subs is not None:
                    subs.remove(sub)
                    if not subs:  # 마지막 구독자 이탈 시 키 제거(메모리 누수 방지)
                        del self._subscribers[job_id]

    def subscriber_count(self, job_id: str) -> int:
        with self._lock:
            return len(self._subscribers.get(job_id, ()))
