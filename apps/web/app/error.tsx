"use client";

import Link from "next/link";
import { useEffect } from "react";

import { ErrorPage } from "@/components/error-page";
import { Button } from "@/components/ui/button";

// 라우트 세그먼트 렌더 중 예기치 못한 예외를 잡는 에러 경계(Next 규약 파일).
// reset 으로 같은 화면을 다시 그려 복구를 시도한다. 루트 layout 자체 예외는
// 이 경계가 못 잡는다(global-error 미도입 — 수용된 한계).
// 셸(헤더/사이드바)이 깨졌을 수 있는 치명적 경로라 전체화면으로 띄운다.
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
    <ErrorPage
      fullScreen
      title="문제가 생겼어요"
      description="잠시 후 다시 시도해주세요."
    >
      <Button size="lg" className="h-11 w-full" onClick={() => reset()}>
        다시 시도
      </Button>
      <Button
        size="lg"
        variant="outline"
        className="h-11 w-full"
        render={<Link href="/" />}
      >
        홈으로
      </Button>
    </ErrorPage>
  );
}
