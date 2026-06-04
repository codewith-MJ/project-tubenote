import { MessageCircleQuestion } from "lucide-react";

type AskPlaceholderProps = {
  ready: boolean;
};

export function AskPlaceholder({ ready }: AskPlaceholderProps) {
  return (
    <div className="border-border bg-muted/30 flex items-center gap-3 rounded-lg border border-dashed p-6">
      <MessageCircleQuestion
        className="text-muted-foreground size-5 shrink-0"
        aria-hidden="true"
      />
      <p className="text-muted-foreground text-sm">
        {ready
          ? "영상에 질문하면 정확한 구간과 함께 답해드릴게요!"
          : "영상 분석이 끝나면 질문할 수 있어요"}
      </p>
    </div>
  );
}
