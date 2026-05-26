import { test as setup, expect } from "@playwright/test";
import { createClient } from "@supabase/supabase-js";
import { createServerClient, type CookieOptions } from "@supabase/ssr";
import fs from "node:fs/promises";
import path from "node:path";

const STORAGE_STATE = path.resolve(__dirname, "../../.auth/user.json");

type CookieJarEntry = {
  name: string;
  value: string;
  options?: CookieOptions;
};

setup("Supabase 테스트 유저 로그인 + storageState 저장", async () => {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  const serviceRoleKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  const email = process.env.E2E_TEST_USER_EMAIL;
  const password = process.env.E2E_TEST_USER_PASSWORD;

  if (!supabaseUrl || !anonKey || !serviceRoleKey || !email || !password) {
    throw new Error(
      "E2E 환경 변수 누락: NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY / SUPABASE_SERVICE_ROLE_KEY / E2E_TEST_USER_EMAIL / E2E_TEST_USER_PASSWORD"
    );
  }

  const admin = createClient(supabaseUrl, serviceRoleKey, {
    auth: { autoRefreshToken: false, persistSession: false },
  });

  const { data: list, error: listError } = await admin.auth.admin.listUsers();
  if (listError) throw listError;

  const existing = list.users.find((u) => u.email === email);
  if (!existing) {
    const { error } = await admin.auth.admin.createUser({
      email,
      password,
      email_confirm: true,
    });
    if (error) throw error;
  } else {
    const { error } = await admin.auth.admin.updateUserById(existing.id, {
      password,
    });
    if (error) throw error;
  }

  const jar: CookieJarEntry[] = [];
  const server = createServerClient(supabaseUrl, anonKey, {
    cookies: {
      getAll: () => jar.map(({ name, value }) => ({ name, value })),
      setAll: (entries) => {
        for (const { name, value, options } of entries) {
          const idx = jar.findIndex((c) => c.name === name);
          if (idx >= 0) jar[idx] = { name, value, options };
          else jar.push({ name, value, options });
        }
      },
    },
  });

  const { error: signInError } = await server.auth.signInWithPassword({
    email,
    password,
  });
  if (signInError) throw signInError;
  expect(jar.length, "Supabase 쿠키가 jar에 작성되어야 함").toBeGreaterThan(0);

  const storageCookies = jar.map(({ name, value }) => ({
    name,
    value,
    domain: "localhost",
    path: "/",
    expires: -1,
    httpOnly: false,
    secure: false,
    sameSite: "Lax" as const,
  }));

  await fs.mkdir(path.dirname(STORAGE_STATE), { recursive: true });
  await fs.writeFile(
    STORAGE_STATE,
    JSON.stringify({ cookies: storageCookies, origins: [] }, null, 2),
    "utf-8"
  );
});
