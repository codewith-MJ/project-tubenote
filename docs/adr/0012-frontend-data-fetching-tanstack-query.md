# 프론트 서버 상태 페칭은 TanStack Query로 한다

프론트엔드의 서버 상태(백엔드 REST 요청-응답으로 가져오는 데이터)는 **TanStack Query**(`@tanstack/react-query`)로 가져온다. 영상 상세(`use-video-detail`)·라이브러리 목록(`use-library`)이 대상이며, 로딩·에러·중복 요청 제거·캐싱·재요청을 라이브러리가 담당한다. `QueryClient`는 `'use client'` Provider 래퍼에서 클라이언트(브라우저 탭)당 하나만 생성해 루트 layout에 배치한다.

토큰은 `queryKey`가 아닌 `queryFn` 클로저로 주입한다. `queryKey`는 자원 식별자(`["video-detail", videoId]`, `["library"]`)만 담아, 세션 토큰이 갱신돼도 캐시가 깨지지 않도록 한다. 세션 확정 전·미인증 상태에서는 `enabled: !sessionLoading && accessToken !== null`로 요청을 막는다.

기본 옵션으로 `retry: false`·`refetchOnWindowFocus: false`를 둔다. 재시도를 끄면 `video_not_found` 같은 4xx를 반복 호출하지 않고 실패가 즉시 에러 상태로 노출된다. 에러는 `ApiError`(서버가 내려준 표준 에러 응답)만 호출부의 에러 상태로 전달하고, 네트워크 실패 등 예상치 못한 에러는 삼키지 않고 다시 throw해 상위 에러 경계로 전파한다.

`isLoading`은 데이터가 아직 없을 때(세션 로딩·첫 로드·`videoId` 변경)만 참이고, 데이터가 남아 있는 배경 재요청에서는 거짓이다. 영상 상세에서 분석 완료 후의 갱신이 화면 전체를 스켈레톤으로 깜빡이지 않고 iframe을 리로드하지 않는 동작이 이 구분으로 유지된다.

## 경계

- **Supabase 인증 구독**(`use-session`)은 대상이 아니다. 요청-응답이 아니라 `onAuthStateChange` 기반의 이벤트 구독 상태이므로 직접 관리한다.
- **SSE 진행 스트림**(`use-job-progress`)도 대상이 아니다. 스트림은 직접 구독하고, 완료·연결 오류 시 `queryClient.invalidateQueries`로 상세·라이브러리 캐시를 무효화해 페칭 계층과 연결한다.

## Considered Options

- **직접 `fetch` + `useState`/`useEffect` 유지**: 요청 취소·중복 제거·캐싱·재요청을 훅마다 손으로 구현해야 한다. 데이터 훅이 늘수록 같은 패턴이 중복되고 race 처리 실수가 잦다.
- **SWR**: 더 가볍고 단순하지만, 본 프로젝트가 앞으로 필요로 하는 쿼리 무효화·뮤테이션·요청 단위 제어 API가 TanStack Query 쪽이 더 풍부하다.
- **TanStack Query**: 서버 상태 관리 표준 기능(캐시 키·`invalidateQueries`·`enabled`·`isPending`/`isFetching` 구분)을 제공해 위 동작을 라이브러리에 위임한다.
