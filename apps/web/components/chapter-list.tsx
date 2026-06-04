import { ChevronDown, List } from "lucide-react";

import type { Chapter } from "@/lib/api/videos";

type ChapterListProps = {
  chapters: Chapter[];
};

export function ChapterList({ chapters }: ChapterListProps) {
  return (
    <details
      open
      className="group border-border overflow-hidden rounded-lg border"
    >
      <summary className="border-border bg-muted/40 flex cursor-pointer list-none items-center gap-2 border-b px-4 py-3 [&::-webkit-details-marker]:hidden">
        <List className="text-brand-red size-4 shrink-0" aria-hidden="true" />
        <h2 className="text-foreground text-sm font-semibold">목차</h2>
        {chapters.length > 0 && (
          <span className="text-muted-foreground text-xs tabular-nums">
            {chapters.length}개
          </span>
        )}
        <ChevronDown
          className="text-muted-foreground ml-auto size-4 shrink-0 transition-transform group-open:rotate-180"
          aria-hidden="true"
        />
      </summary>

      {chapters.length === 0 ? (
        <p className="text-muted-foreground px-4 py-6 text-sm">
          아직 목차가 없어요.
        </p>
      ) : (
        <ul className="divide-border divide-y">
          {chapters.map((chapter, index) => (
            <li
              key={chapter.chapter_index}
              className="hover:bg-muted/30 flex items-baseline gap-3 px-4 py-2.5 transition-colors"
            >
              <span className="text-muted-foreground w-5 shrink-0 text-xs font-medium tabular-nums">
                {index + 1}
              </span>
              <span className="text-foreground text-sm leading-snug">
                {chapter.title}
              </span>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
