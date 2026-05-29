import { Loader2 } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { LibraryItem } from "@/lib/api/videos";

type SidebarItemProps = {
  item: LibraryItem;
  isSelected: boolean;
};

export function SidebarItem({ item, isSelected }: SidebarItemProps) {
  const isPending = item.indexed_at === null;

  return (
    <Link
      href={`/videos/${item.video_id}`}
      aria-current={isSelected ? "page" : undefined}
      className={cn(
        "relative block rounded-md px-3 py-2 text-sm transition-colors",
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
  );
}
