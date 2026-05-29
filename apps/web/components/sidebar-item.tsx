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
        <Badge variant="secondary" className="mt-1 text-[10px]">
          준비 중
        </Badge>
      )}
    </Link>
  );
}
