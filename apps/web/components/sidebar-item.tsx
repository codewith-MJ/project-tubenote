"use client";

import { AlertCircle, CheckCircle2, Loader2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { RemoveFromLibraryDialog } from "@/components/remove-from-library-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { LibraryItem } from "@/lib/api/videos";

type SidebarItemProps = {
  item: LibraryItem;
  isSelected: boolean;
  // 이번 세션에서 방금 인덱싱이 끝났는지(전역 JobWatcher 의 justCompletedIds). 부모(app-sidebar)가
  // 계산해 내려준다 — isSelected 와 동형. 미전달이면 false(배지 없음).
  justCompleted?: boolean;
};

export function SidebarItem({
  item,
  isSelected,
  justCompleted = false,
}: SidebarItemProps) {
  const [dialogOpen, setDialogOpen] = useState(false);

  return (
    // Link(행 본문)와 ⋮ 트리거를 형제로 둔다 — 앵커 안에 버튼을 중첩하면
    // 인터랙티브 중첩(invalid HTML)·a11y 위반이 된다.
    <div className="group/sidebar-item relative">
      <Link
        href={`/videos/${item.video_id}`}
        aria-current={isSelected ? "page" : undefined}
        className={cn(
          "relative block rounded-md py-2 pr-9 pl-3 text-sm transition-colors",
          "hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
          isSelected &&
            "bg-sidebar-accent text-sidebar-accent-foreground border-l-2 border-primary pl-[10px]",
        )}
      >
        <p className="line-clamp-2 leading-snug">{item.title}</p>
        <StatusBadge status={item.status} justCompleted={justCompleted} />
      </Link>

      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={`${item.title} 제거`}
        onClick={() => setDialogOpen(true)}
        // 데스크톱은 hover/포커스 시에만, 모바일은 항상 노출.
        className="text-muted-foreground hover:text-destructive absolute top-1.5 right-1 opacity-100 md:opacity-0 md:group-hover/sidebar-item:opacity-100 md:focus-visible:opacity-100"
      >
        <Trash2 />
      </Button>

      <RemoveFromLibraryDialog
        item={item}
        open={dialogOpen}
        onOpenChange={setDialogOpen}
      />
    </div>
  );
}

// 인덱싱 결과 배지. indexing→"준비 중"(amber+스피너), failed→"실패"(destructive),
// 방금 완료(justCompleted)된 ready→"준비 완료"(초록), 그 외 ready→배지 없음.
// indexing/failed 를 justCompleted 보다 먼저 검사한다(상세 칩이 indexed_at 으로 게이트하는
// 것과 동형) — justCompletedIds 는 로그아웃까지 남으므로 재추가→재인덱싱 중인 항목에 옛
// video_id 가 남아 초록을 잘못 띄우는 걸 막기 위함. status 외 값은 도달 불가지만 null 로 방어.
function StatusBadge({
  status,
  justCompleted,
}: {
  status: LibraryItem["status"];
  justCompleted: boolean;
}) {
  if (status === "indexing") {
    return (
      <Badge
        variant="outline"
        className="mt-1 gap-1 border-amber-300 bg-amber-50 text-[10px] text-amber-700 dark:border-amber-700/40 dark:bg-amber-950/40 dark:text-amber-400"
      >
        <Loader2 className="size-2.5 animate-spin" aria-hidden="true" />
        준비 중
      </Badge>
    );
  }

  if (status === "failed") {
    return (
      <Badge variant="destructive" className="mt-1 gap-1 text-[10px]">
        <AlertCircle className="size-2.5" aria-hidden="true" />
        실패
      </Badge>
    );
  }

  if (justCompleted) {
    return (
      <Badge
        variant="outline"
        className="mt-1 gap-1 border-green-300 bg-green-50 text-[10px] text-green-700 dark:border-green-700/40 dark:bg-green-950/40 dark:text-green-400"
      >
        <CheckCircle2 className="size-2.5" aria-hidden="true" />
        준비 완료
      </Badge>
    );
  }

  return null;
}
