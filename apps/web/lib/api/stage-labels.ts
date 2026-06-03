const STAGE_LABELS: Record<string, string> = {
  transcript_fetch: "자막을 가져오고 있어요",
  chapter_split: "영상을 목차로 나누고 있어요",
  chunking: "내용을 정리하고 있어요",
};

const FALLBACK_LABEL = "준비 중이에요";

export function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? FALLBACK_LABEL;
}
