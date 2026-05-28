"use client";

import { redirect } from "next/navigation";
import { useEffect } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/hooks/use-session";
import { createClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const { user, isLoading } = useSession();

  useEffect(() => {
    if (!isLoading && user) {
      redirect("/");
    }
  }, [isLoading, user]);

  async function handleGoogleLogin() {
    const supabase = createClient();
    await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: `${window.location.origin}/auth/callback`,
      },
    });
  }

  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 p-8">
      <Logo size="lg" />
      <p className="text-muted-foreground text-sm">
        로그인하고 나만의 학습 공간을 만드세요.
      </p>
      <Button onClick={handleGoogleLogin} size="lg" disabled={isLoading}>
        Google로 로그인
      </Button>
    </main>
  );
}
