# apps/web — CLAUDE.md

> 루트 [`/CLAUDE.md`](../../CLAUDE.md) 위에 frontend 고유 규칙만 기술. 중복 금지.
> Next.js 16 자동 갱신 룰은 [`AGENTS.md`](./AGENTS.md) 참조 (아래 @import 됨).

---

## 1. 모듈 개요

- **무엇**: Next.js 16 + React 19 App Router 프론트엔드. Supabase Auth(Google OAuth) + shadcn/ui + Tailwind v4
- **수정 가이드**: 페이지·라우트는 `app/`, 재사용 컴포넌트는 `components/` (`components/ui` 는 shadcn 생성물 — 직접 수정 지양), 훅은 `lib/hooks/`. Supabase 클라이언트는 `lib/supabase/client.ts`(브라우저) 와 `server.ts`(RSC·route handler) 로 분리됨
- **데이터 페칭**: 서버 상태(요청-응답)는 **TanStack Query** 사용 (ADR 0012). 신규 코드에서 직접 `fetch`+`useState`/`useEffect` 금지. 예외: `use-session`(인증 구독)·`use-job-progress`(SSE 스트림)
- **클라이언트 전역 상태**: 기본은 **React Context** (현재: `SidebarProvider`·`LibraryProvider`·`JobWatcherProvider`). 승격 기준 — 서로 다른 서브트리가 공유하거나 prop 드릴 3단계↑면 Context로. 전역 상태 라이브러리(Zustand/Jotai 등) **선도입 금지** — Context의 약점(값 변경 시 구독자 전체 리렌더, selector 부재)이 실제로 문제 되는 경우, 즉 **고빈도 갱신(예: 플레이어 `currentTime`) + 다수 구독**일 때만 도입 검토하고 ADR 1건 작성
- **라이브러리 도입 시 기존 Context 교체 점검 필수**: 위 기준으로 Zustand/Jotai 등을 도입하면, 새로 쓰는 부분만 라이브러리로 만들고 끝내지 말 것. **이미 Context로 구현된 전역 상태(`SidebarProvider`·`LibraryProvider` 등)도 같은 도구로 교체할지 그 PR에서 함께 점검**한다 — 전역 상태가 Context와 스토어로 이원화되면 일관성·탐색성이 무너짐. 교체하지 않기로 결정하면 그 근거(저빈도라 Context로 충분 등)를 ADR에 남길 것
- **빌드 깰 패턴**: 학습 데이터의 Next.js 와 API·관례가 다를 수 있음 → 코드 작성 전 `node_modules/next/dist/docs/` 확인. `lib/supabase/server.ts` 를 `"use client"` 컴포넌트에서 import 금지 (서버 전용 API 포함 → 번들 실패)
- **의존성**: `apps/api` 의 보호 라우트(`/me` 등) 호출, Supabase 프로젝트 공유. 테스트는 Vitest (`vitest.config.ts`)
- **부족 지식**: `'use client'` 는 상태·이벤트·브라우저 API 필요한 경우에만. 기본은 서버 컴포넌트

---

## 2. 환경 변수

> `apps/web/.env.example` 와 동기화. `NEXT_PUBLIC_*` 외 prefix 로 시크릿 노출 금지 — 클라이언트 번들에 포함됨

| 변수 | 용도 |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase 프로젝트 URL (브라우저 노출 OK) |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon 키 (RLS 전제로 브라우저 노출 OK) |
| `NEXT_PUBLIC_API_URL` | backend FastAPI base URL (기본 `http://localhost:8000`) |
| `SUPABASE_SERVICE_ROLE_KEY` | Playwright E2E setup 전용 (테스트 유저 ensure). 서버/Node 런타임에서만 — 클라이언트 노출 금지 |
| `E2E_TEST_USER_EMAIL` | Playwright E2E 테스트 유저 이메일 |
| `E2E_TEST_USER_PASSWORD` | Playwright E2E 테스트 유저 비밀번호 |

새 변수 추가 시: `.env.example` 동시 갱신 + 이 표에 한 줄 추가. service role 키·JWT secret 등은 절대 `NEXT_PUBLIC_*` 로 노출 금지

---

## 3. 에러 처리

- backend API 호출 실패는 **명시적 throw** — 루트 §1. silent catch 금지
- 비-200 응답은 status 코드를 보존한 에러 객체로 변환 후 throw (호출부에서 사용자 메시지 매핑)
- Supabase Auth 에러(만료된 세션 등)는 `lib/supabase/server.ts` 의 `getUser()` 결과로 판별 후 `redirect('/login')` — `try/catch` 로 삼키지 말 것
- 클라이언트 컴포넌트에서 에러 노출 시 민감 정보(토큰·서버 스택·내부 경로) 표시 금지

---

## 4. 커밋 전 체크리스트 (frontend 한정)

- [ ] `apps/web/.env.local` 미스테이징 (`git status` 확인)
- [ ] `npm run lint` 통과
- [ ] `npm run build` 통과 (타입 에러 포함 — Next.js 빌드에서 검증)
- [ ] `npm run test:run` 통과 (Vitest)
- [ ] (UI 변경 시) Playwright E2E 통과 — 실행: `npx playwright test` (설정 `playwright.config.ts`, 스펙 `tests/e2e/`)
- [ ] `NEXT_PUBLIC_*` 외 prefix 로 시크릿 추가하지 않았는지 재확인
- [ ] 환경 변수 추가 시 §2 표 + `.env.example` 동시 갱신

---

@AGENTS.md
