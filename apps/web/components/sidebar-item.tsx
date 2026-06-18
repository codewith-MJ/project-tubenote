"use client";

import { Loader2, MoreVertical } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { RemoveFromLibraryDialog } from "@/components/remove-from-library-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import type { LibraryItem } from "@/lib/api/videos";

type SidebarItemProps = {
  item: LibraryItem;
  isSelected: boolean;
};

export function SidebarItem({ item, isSelected }: SidebarItemProps) {
  const isPending = item.indexed_at === null;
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
        {isPending && (
          <Badge
            variant="outline"
            className="mt-1 gap-1 border-amber-300 bg-amber-50 text-[10px] text-amber-700 dark:border-amber-700/40 dark:bg-amber-950/40 dark:text-amber-400"
          >
            <Loader2 className="size-2.5 animate-spin" aria-hidden="true" />
            준비 중
          </Badge>
        )}
      </Link>

      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`${item.title} 메뉴`}
              // 데스크톱은 hover/포커스 시에만, 모바일은 항상 노출.
              className="text-muted-foreground absolute top-1.5 right-1 opacity-100 md:opacity-0 md:group-hover/sidebar-item:opacity-100 md:focus-visible:opacity-100 md:aria-expanded:opacity-100"
            />
          }
        >
          <MoreVertical />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            variant="destructive"
            onClick={() => setDialogOpen(true)}
          >
            제거
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <RemoveFromLibraryDialog
        item={item}
        open={dialogOpen}
        onOpenChange={setDialogOpen}
      />
    </div>
  );
}
