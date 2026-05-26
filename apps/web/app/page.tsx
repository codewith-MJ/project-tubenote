"use client";

import { Button } from "@/components/ui/button";
import { LogoutButton } from "@/components/logout-button";
import { ProfileCard } from "@/components/profile-card";
import { useSession } from "@/lib/hooks/use-session";
import { createClient } from "@/lib/supabase/client";

export default function Home() {
  const { user, isLoading } = useSession();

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
      <h1 className="text-3xl font-semibold tracking-tight">TubeNote</h1>

      {isLoading ? (
        <p className="text-muted-foreground text-sm">세션 확인 중…</p>
      ) : user ? (
        <div className="flex flex-col items-center gap-4">
          <ProfileCard />
          <LogoutButton />
        </div>
      ) : (
        <>
          <p className="text-muted-foreground text-sm">
            로그인하고 나만의 학습 공간을 만드세요.
          </p>
          <Button onClick={handleGoogleLogin} size="lg">
            Google로 로그인
          </Button>
        </>
      )}
    </main>
  );
}
