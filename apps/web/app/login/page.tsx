"use client";

import { Check } from "lucide-react";
import { redirect } from "next/navigation";
import { useEffect } from "react";

import { LoginIllustration } from "@/components/illustrations";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/hooks/use-session";
import { createClient } from "@/lib/supabase/client";

const FEATURES = [
  "긴 영상도 핵심만 빠르게 요약",
  "궁금한 건 바로 질문하고 근거까지 확인",
  "정리한 내용을 노트로 저장하고 다시 찾기",
];

function GoogleIcon() {
  return (
    <svg viewBox="0 0 18 18" className="size-[18px]" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z"
      />
      <path
        fill="#34A853"
        d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z"
      />
      <path
        fill="#FBBC05"
        d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332z"
      />
      <path
        fill="#EA4335"
        d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z"
      />
    </svg>
  );
}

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
    <main className="flex min-h-screen flex-1 flex-col items-center justify-center bg-neutral-100 px-6 py-16">
      <div className="grid w-full max-w-4xl grid-cols-1 items-center gap-10 rounded-[28px] bg-white p-10 shadow-sm sm:p-14 md:grid-cols-2">
        <div className="flex flex-col items-center gap-6 text-center">
          <Logo size="lg" />
          <p className="text-[15px] leading-relaxed text-neutral-500">
            전체 영상을 다 보지 않아도, 핵심만 골라 질문하고 정리하세요.
            <br />
            로그인하면 나만의 학습 노트가 저장됩니다.
          </p>
          <Button
            variant="outline"
            className="h-12 w-full gap-2.5 rounded-xl text-[15px]"
            onClick={handleGoogleLogin}
            disabled={isLoading}
          >
            <GoogleIcon />
            Google로 시작하기
          </Button>
          <ul className="mx-auto flex w-fit flex-col gap-2.5 text-left text-sm text-neutral-600">
            {FEATURES.map((feature) => (
              <li key={feature} className="flex items-center gap-2.5">
                <span className="bg-brand-red/10 flex size-5 shrink-0 items-center justify-center rounded-full">
                  <Check className="text-brand-red size-3" strokeWidth={3} />
                </span>
                {feature}
              </li>
            ))}
          </ul>
        </div>
        <div className="flex items-center justify-center">
          <LoginIllustration className="size-72" />
        </div>
      </div>
    </main>
  );
}
