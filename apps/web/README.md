This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## 개발 서버

`apps/web/.env.example` 를 `.env.local` 로 복사하고 값을 채운다.

| 변수 | 용도 |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase 프로젝트 URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon 키 |
| `NEXT_PUBLIC_API_URL` | backend FastAPI base URL (기본 `http://localhost:8000`) |

```bash
cd apps/web && npm run dev
```

[http://localhost:3000](http://localhost:3000) 에서 확인한다. 보호 라우트(`/me` 등)는 backend(`:8000`)가 함께 기동돼 있어야 동작하며, backend 실행은 루트 [README](../../README.md) 를 참조한다.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

## E2E 테스트 (Playwright)

로그인 → `/me` → 로그아웃 시나리오 1건. 실제 Google OAuth 는 우회하고 Supabase Admin API 로 테스트 유저를 ensure → `signInWithPassword` 로 세션 쿠키 발급 → Playwright `storageState` 에 주입한다.

### 사전 준비

- `apps/web/.env.local` 에 다음 추가:
  - `SUPABASE_SERVICE_ROLE_KEY` — Supabase 대시보드 Settings → API → service_role
  - `E2E_TEST_USER_EMAIL` — 예: `e2e+tubenote@example.com`
  - `E2E_TEST_USER_PASSWORD` — 충분히 강한 임의 문자열
- 로컬 dev 서버(`:3000`, `:8000`)는 종료 후 실행 — Playwright `webServer` 가 자동 기동하며, 이미 떠 있으면 그대로 재사용한다.

### 실행

```bash
cd apps/web && npx playwright test
```
