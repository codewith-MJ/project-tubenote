# Auth: Supabase Auth + Google OAuth

TubeNote의 인증은 **Supabase Auth (인증 서비스) + Google OAuth (Identity Provider)** 조합으로 한다. 인증은 두 레이어의 결정이며 각각 별도 근거를 가진다.

**Identity Provider — Google.** TubeNote 타깃 사용자는 YouTube 학습자이며, YouTube가 Google 자산이라 대상자의 절대 다수가 Google 계정을 보유한다. Google OAuth만 활성화한다.

**Auth Service — Supabase Auth.** 데이터 레이어로 Supabase Postgres + RLS를 채택했으므로(ADR 0008) Supabase 정석 패턴인 Supabase Auth를 그대로 사용한다. JWT의 `sub`이 Postgres `auth.uid()`로 자동 매핑되어 RLS 정책이 단순해지고, Supabase JS SDK가 OAuth 콜백·세션·리프레시 토큰 처리를 담당해 프론트 구현 비용이 최소화된다. 백엔드 JWT 검증은 Supabase JWKS 엔드포인트(`/auth/v1/.well-known/jwks.json`)에서 공개키를 받아 비대칭 알고리즘(ES256)으로 수행하며, 알고리즘 화이트리스트(`["ES256", "RS256"]`)로 다운그레이드 공격을 차단한다.

응답 스키마(`user_id`, `email`)와 AuthGate 미들웨어는 provider-neutral하게 유지한다. `user_metadata.*` 같은 provider별 필드에는 의존하지 않는다.

## Considered Options

### Identity Provider

- 이메일/비밀번호·매직링크: 추가 가입 마찰 발생. Google 미보유자가 사실상 없는 타깃에서 불필요.
- GitHub OAuth: 개발자 도구 인증 수단. TubeNote 타깃과 무관.

### Auth Service

- Auth.js (NextAuth): Next.js 진영 표준 라이브러리이나 Supabase RLS 자동 통합이 끊기고 세션 어댑터를 직접 설정해야 한다. Supabase 생태계에 이미 들어와 있는 상황에서 이득 없음.
- Clerk: 관리형 SaaS. 1인 사이드 프로젝트 규모에서 외부 의존 추가 정당화 불가.
- 자체 구현 (Google JWT 직접 검증 + 자체 세션): 세션·리프레시·콜백 교환 직접 처리. 비용 대비 이득 없음.
