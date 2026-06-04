import type { Chapter } from "@/lib/api/videos";

type ChapterListProps = {
  chapters: Chapter[];
};

export function ChapterList({ chapters }: ChapterListProps) {
  if (chapters.length === 0) {
    return (
      <p className="text-muted-foreground text-sm">아직 목차가 없어요.</p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <h2 className="text-foreground text-sm font-medium">목차</h2>
      <ul className="flex flex-col gap-1">
        {chapters.map((chapter) => (
          <li
            key={chapter.chapter_index}
            className="text-foreground py-1 text-sm"
          >
            {chapter.title}
          </li>
        ))}
      </ul>
    </div>
  );
}
