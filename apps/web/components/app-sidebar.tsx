"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useJobWatcher } from "@/components/job-watcher-provider";
import { SidebarItem } from "@/components/sidebar-item";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { LibraryItem } from "@/lib/api/videos";
import { useLibraryContext } from "@/lib/hooks/library-context";
import { useSidebarState } from "@/lib/hooks/use-sidebar-state";
import { cn } from "@/lib/utils";

const SIDEBAR_WIDTH_PX = 256;

export function AppSidebar() {
  const { isOpen, isMobile, close } = useSidebarState();
  const { items, isLoading, error } = useLibraryContext();
  const { justCompletedIds } = useJobWatcher();
  const pathname = usePathname();

  const selectedVideoId = pathname?.startsWith("/videos/")
    ? pathname.split("/")[2]
    : undefined;

  if (isMobile) {
    return (
      <>
        {isOpen && (
          <div
            role="presentation"
            aria-hidden="true"
            className="fixed inset-0 top-14 z-30 bg-black/60"
            onClick={close}
          />
        )}
        <aside
          aria-label="라이브러리"
          className={cn(
            "bg-sidebar text-sidebar-foreground border-sidebar-border fixed top-14 bottom-0 left-0 z-40 flex flex-col border-r transition-transform",
            isOpen ? "translate-x-0" : "-translate-x-full",
          )}
          style={{ width: SIDEBAR_WIDTH_PX }}
        >
          <SidebarContent
            items={items}
            isLoading={isLoading}
            hasError={Boolean(error)}
            selectedVideoId={selectedVideoId}
            justCompletedIds={justCompletedIds}
          />
        </aside>
      </>
    );
  }

  return (
    <aside
      aria-label="라이브러리"
      className={cn(
        "bg-sidebar text-sidebar-foreground border-sidebar-border sticky top-14 flex h-[calc(100vh-3.5rem)] shrink-0 flex-col overflow-hidden border-r transition-[width]",
      )}
      style={{ width: isOpen ? SIDEBAR_WIDTH_PX : 0 }}
    >
      {isOpen && (
        <SidebarContent
          items={items}
          isLoading={isLoading}
          hasError={Boolean(error)}
          selectedVideoId={selectedVideoId}
          justCompletedIds={justCompletedIds}
        />
      )}
    </aside>
  );
}

type SidebarContentProps = {
  items: LibraryItem[];
  isLoading: boolean;
  hasError: boolean;
  selectedVideoId: string | undefined;
  justCompletedIds: Set<string>;
};

function SidebarContent({
  items,
  isLoading,
  hasError,
  selectedVideoId,
  justCompletedIds,
}: SidebarContentProps) {
  return (
    <div className="flex h-full w-64 flex-col">
      <header className="border-sidebar-border flex items-center justify-between border-b px-4 py-3">
        <h2 className="text-sm font-semibold">내 튜브노트</h2>
        {!isLoading && !hasError && (
          <span className="text-muted-foreground bg-accent rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums">
            {items.length}
          </span>
        )}
      </header>
      <div className="p-2">
        <Link
          href="/"
          className={cn(
            buttonVariants({ variant: "outline" }),
            "border-muted-foreground/30 text-foreground hover:border-brand-red hover:text-brand-red hover:bg-brand-red/5 h-10 w-full font-medium",
          )}
        >
          <Plus className="text-brand-red" aria-hidden="true" />
          새 노트 만들기
        </Link>
      </div>
      <div className="flex-1 overflow-y-auto p-2">
        {isLoading && (
          <div className="space-y-2" aria-label="로딩 중">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        )}
        {!isLoading && hasError && (
          <p className="text-destructive px-2 py-4 text-xs">
            목록을 불러오지 못했어요.
          </p>
        )}
        {!isLoading && !hasError && items.length === 0 && (
          <p className="text-muted-foreground px-2 py-6 text-center text-xs">
            아직 노트가 없어요
          </p>
        )}
        {!isLoading && !hasError && items.length > 0 && (
          <ul className="space-y-1">
            {items.map((item) => (
              <li key={item.video_id}>
                <SidebarItem
                  item={item}
                  isSelected={selectedVideoId === item.video_id}
                  justCompleted={justCompletedIds.has(item.video_id)}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
