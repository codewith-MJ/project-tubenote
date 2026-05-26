"use client";

import { useEffect, useState } from "react";

import { createClient } from "@/lib/supabase/client";

type MeResponse = {
  user_id: string;
  email: string | null;
};

type FetchState =
  | { status: "loading" }
  | { status: "ok"; data: MeResponse }
  | { status: "error"; message: string };

export function ProfileCard() {
  const [state, setState] = useState<FetchState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      const supabase = createClient();
      const { data: sessionData } = await supabase.auth.getSession();
      const token = sessionData.session?.access_token;

      if (!token) {
        setState({ status: "error", message: "세션이 없습니다." });
        return;
      }

      const apiUrl = process.env.NEXT_PUBLIC_API_URL;
      if (!apiUrl) {
        setState({ status: "error", message: "NEXT_PUBLIC_API_URL 미설정" });
        return;
      }

      try {
        const res = await fetch(`${apiUrl}/me`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });

        if (!res.ok) {
          setState({
            status: "error",
            message: `요청 실패 (${res.status})`,
          });
          return;
        }

        const data = (await res.json()) as MeResponse;
        setState({ status: "ok", data });
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setState({
          status: "error",
          message: (err as Error).message,
        });
      }
    }

    void load();
    return () => controller.abort();
  }, []);

  return (
    <div className="border-border bg-card text-card-foreground w-full max-w-sm rounded-lg border p-6 shadow-sm">
      <h2 className="mb-3 text-lg font-semibold">프로필</h2>
      {state.status === "loading" && (
        <p className="text-muted-foreground text-sm">불러오는 중…</p>
      )}
      {state.status === "error" && (
        <p className="text-destructive text-sm">에러: {state.message}</p>
      )}
      {state.status === "ok" && (
        <dl className="space-y-2 text-sm">
          <div>
            <dt className="text-muted-foreground">user_id</dt>
            <dd className="font-mono break-all">{state.data.user_id}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">email</dt>
            <dd>{state.data.email ?? "(없음)"}</dd>
          </div>
        </dl>
      )}
    </div>
  );
}
