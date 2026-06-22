"use client";

import { AlertCircle } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { ErrorPage } from "@/components/error-page";
import { Button } from "@/components/ui/button";

// 라우트 세그먼트 렌더 중 예기치 못한 예외를 잡는 에러 경계(Next 규약 파일).
// reset 으로 같은 화면을 다시 그려 복구를 시도한다. 루트 layout 자체 예외는
// 이 경계가 못 잡는다(global-error 미도입 — 수용된 한계).
export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // 진단은 로그로만. 스택·내부 경로를 화면에 노출하지 않는다.
    console.error(error);
  }, [error]);

  return (
    <section className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
      <ErrorPage
        icon={AlertCircle}
        title="문제가 생겼어요"
        description="잠시 후 다시 시도해주세요."
      >
        <Button onClick={() => reset()}>다시 시도</Button>
        <Button render={<Link href="/" />} variant="outline">
          홈으로
        </Button>
      </ErrorPage>
    </section>
  );
}
