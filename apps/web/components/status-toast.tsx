"use client";

import { ArrowRight, Check, Loader2, X } from "lucide-react";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { cn } from "@/lib/utils";

// 준비/완료 알림 토스트가 떠 있는 시간(ms). 기본 4초보다 길게 둬 놓치지 않게 한다.
const READY_TOAST_DURATION_MS = 10000;

// sonner 기본 래퍼(bg·border·shadow·padding)를 투명화하는 per-toast 클래스. Toaster 가
// 모든 토스트에 강제하는 박스 클래스를 ! 로 덮어, 아래 카드만 단일 박스로 보이게 한다.
const WRAPPER_OVERRIDE = "bg-transparent! border-0! p-0! shadow-none!";

// 상태별 색 — 사이드바 배지(완료=초록·진행=앰버)와 같은 언어. 카드 구조는 동일하고 색만 다르다.
const TONE = {
  ready: {
    bar: "border-l-green-700 dark:border-l-green-500",
    iconBg: "bg-green-700 text-white dark:bg-green-600",
    arrow: "text-green-700 dark:text-green-400",
  },
  progress: {
    bar: "border-l-amber-600 dark:border-l-amber-500",
    iconBg: "bg-amber-600 text-white dark:bg-amber-500 dark:text-amber-950",
    arrow: "",
  },
} as const;

type StatusToastProps = {
  tone: keyof typeof TONE;
  icon: ReactNode;
  title: string;
  description: string;
  // 있으면 본문이 클릭 가능(이동) + 우측 화살표 노출. 없으면 본문은 정보 표시용(진행 중).
  onView?: () => void;
  onClose: () => void;
};

// 상태 알림 토스트 카드. 이동(본문)과 닫기(X)를 형제로 둔다 — 카드 전체를 한 버튼으로 감싸면
// X 를 중첩해야 해 invalid HTML 이 되기 때문. 왼쪽 강조 바 + 원형 아이콘 구조는 상태와 무관히
// 동일하고, 색만 tone 으로 달라진다. 이 카드 자체가 단일 박스다(래퍼는 WRAPPER_OVERRIDE 로 투명화).
export function StatusToast({
  tone,
  icon,
  title,
  description,
  onView,
  onClose,
}: StatusToastProps) {
  const t = TONE[tone];
  const body = (
    <>
      <span
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full",
          t.iconBg,
        )}
      >
        {icon}
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-sm leading-tight font-semibold">{title}</span>
        <span className="text-muted-foreground text-xs leading-relaxed">
          {description}
        </span>
      </span>
      {onView && (
        <ArrowRight
          className={cn(
            "ml-4 size-5 shrink-0 self-center transition-transform group-hover:translate-x-0.5",
            t.arrow,
          )}
          aria-hidden="true"
        />
      )}
    </>
  );

  return (
    <div
      className={cn(
        "group bg-background text-foreground border-border relative flex w-full overflow-hidden rounded-lg border border-l-4 p-3 pr-8 shadow-lg",
        t.bar,
      )}
    >
      {onView ? (
        <button
          type="button"
          onClick={onView}
          className="flex flex-1 cursor-pointer items-center gap-3 text-left"
        >
          {body}
        </button>
      ) : (
        <div className="flex flex-1 items-center gap-3 text-left">{body}</div>
      )}
      <button
        type="button"
        onClick={onClose}
        aria-label="닫기"
        className="text-muted-foreground hover:bg-muted hover:text-foreground absolute top-1.5 right-1.5 flex size-5 cursor-pointer items-center justify-center rounded"
      >
        <X className="size-3.5" aria-hidden="true" />
      </button>
    </div>
  );
}

// 준비/완료 알림(초록·체크·이동). 영상이 바로 준비됐거나 이미 보유 중이거나 백그라운드
// 인덱싱이 끝났을 때. 클릭하면 상세로 이동한다.
export function showReadyToast({
  title,
  description,
  onView,
}: {
  title: string;
  description: string;
  onView: () => void;
}): void {
  toast.custom(
    (id) => (
      <StatusToast
        tone="ready"
        icon={<Check className="size-5" strokeWidth={3} aria-hidden="true" />}
        title={title}
        description={description}
        onView={() => {
          onView();
          toast.dismiss(id);
        }}
        onClose={() => toast.dismiss(id)}
      />
    ),
    {
      duration: READY_TOAST_DURATION_MS,
      classNames: { toast: WRAPPER_OVERRIDE },
    },
  );
}

// 진행 중 알림(앰버·스피너·이동 없음). 새 영상 인덱싱이 막 시작됐을 때의 안내.
export function showProgressToast({
  title,
  description,
}: {
  title: string;
  description: string;
}): void {
  toast.custom(
    (id) => (
      <StatusToast
        tone="progress"
        icon={<Loader2 className="size-5 animate-spin" aria-hidden="true" />}
        title={title}
        description={description}
        onClose={() => toast.dismiss(id)}
      />
    ),
    { classNames: { toast: WRAPPER_OVERRIDE } },
  );
}
