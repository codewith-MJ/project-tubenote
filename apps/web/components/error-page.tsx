import type { ReactNode } from "react";

import { ErrorMascot } from "@/components/illustrations";
import { cn } from "@/lib/utils";

type ErrorPageProps = {
  title: string;
  description?: ReactNode;
  children?: ReactNode;
  // true: 뷰포트 전체(셸 없는 루트 에러·404). false: 헤더/사이드바가 있는 콘텐츠 영역.
  fullScreen?: boolean;
};

// 마스코트(A) + 제목 + 안내 + 액션을 흰 카드에 담아 가운데 띄우는 에러 표시 컴포넌트.
// 순수 표시만 담당하고(상태·이벤트 없음), 액션 버튼은 부모가 children 으로 주입한다(세로 스택).
export function ErrorPage({
  title,
  description,
  children,
  fullScreen = false,
}: ErrorPageProps) {
  return (
    <div
      role="alert"
      className={cn(
        "flex w-full flex-col items-center justify-center bg-neutral-100 px-6 py-16",
        fullScreen ? "min-h-screen" : "min-h-[calc(100vh-3.5rem)]",
      )}
    >
      <div className="grid w-full max-w-4xl grid-cols-1 items-center gap-10 rounded-[28px] bg-white p-10 shadow-sm sm:p-14 md:grid-cols-2">
        <div className="flex flex-col items-center gap-5 text-center">
          <div className="space-y-2">
            <h2 className="text-2xl font-bold tracking-tight text-neutral-900 sm:text-3xl">
              {title}
            </h2>
            {description && (
              <p className="text-sm leading-relaxed text-neutral-500">
                {description}
              </p>
            )}
          </div>
          {children && (
            <div className="flex w-full flex-col gap-2.5">{children}</div>
          )}
        </div>
        <div className="flex items-center justify-center">
          <ErrorMascot className="size-60 sm:size-72" />
        </div>
      </div>
    </div>
  );
}
