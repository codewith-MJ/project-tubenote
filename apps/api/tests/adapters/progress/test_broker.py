"""InMemoryProgressBroker 단위 테스트 — 단일 프로세스 pub/sub.

검증:
- publish 한 이벤트를 구독자가 받는다(발행 순서 보존)
- 한 job 의 여러 구독자가 모두 받는다(202 공유·새로고침, User Story 14)
- 다른 job_id 이벤트는 격리되어 안 온다
- 구독자 없는 publish 는 조용히 버려진다(예외 없음 — 스냅샷이 늦은 구독자를 커버)
- 구독 종료(context 이탈) 후엔 더 이상 전달되지 않고 레지스트리가 정리된다
"""

import queue

import pytest

from adapters.progress.broker import InMemoryProgressBroker
from ports.progress_publisher import ProgressEvent

JOB = "job-1"
OTHER = "job-2"


def _event(name: str) -> ProgressEvent:
    return ProgressEvent(name, {"n": name})


def test_subscriber_receives_published_event_in_order() -> None:
    broker = InMemoryProgressBroker()
    with broker.subscribe(JOB) as sub:
        broker.publish(JOB, _event("a"))
        broker.publish(JOB, _event("b"))

        assert sub.get(timeout=1).event == "a"
        assert sub.get(timeout=1).event == "b"


def test_all_subscribers_of_same_job_receive_event() -> None:
    broker = InMemoryProgressBroker()
    with broker.subscribe(JOB) as sub1, broker.subscribe(JOB) as sub2:
        broker.publish(JOB, _event("x"))

        assert sub1.get(timeout=1).event == "x"
        assert sub2.get(timeout=1).event == "x"


def test_event_does_not_leak_across_jobs() -> None:
    broker = InMemoryProgressBroker()
    with broker.subscribe(JOB) as sub, broker.subscribe(OTHER) as other:
        broker.publish(JOB, _event("only-job-1"))

        assert sub.get(timeout=1).event == "only-job-1"
        with pytest.raises(queue.Empty):
            other.get(timeout=0.05)


def test_publish_without_subscribers_is_silently_dropped() -> None:
    broker = InMemoryProgressBroker()
    # 구독자가 붙기 전 발행된 이벤트는 버려진다(예외 없이) — 늦은 구독자는 스냅샷으로 커버.
    broker.publish(JOB, _event("lost"))


def test_no_delivery_after_unsubscribe_and_registry_cleaned() -> None:
    broker = InMemoryProgressBroker()
    with broker.subscribe(JOB) as sub:
        pass  # context 이탈 = 구독 해제
    broker.publish(JOB, _event("after"))

    with pytest.raises(queue.Empty):
        sub.get(timeout=0.05)
    assert broker.subscriber_count(JOB) == 0
