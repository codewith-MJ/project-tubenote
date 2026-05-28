import { List } from "lucide-react";

export function ChapterPlaceholder() {
  return (
    <div className="border-border bg-muted/30 flex items-center gap-3 rounded-lg border border-dashed p-6">
      <List
        className="text-muted-foreground size-5 shrink-0"
        aria-hidden="true"
      />
      <p className="text-muted-foreground text-sm">
        영상의 주요 챕터를 자동으로 정리해 보여드릴게요.
      </p>
    </div>
  );
}
