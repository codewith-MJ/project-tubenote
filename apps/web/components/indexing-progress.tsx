import { stageLabel } from "@/lib/api/stage-labels";

type IndexingProgressProps = {
  stage: string;
  stageIndex: number;
  totalStages: number;
};

export function IndexingProgress({
  stage,
  stageIndex,
  totalStages,
}: IndexingProgressProps) {
  const ratio = totalStages > 0 ? stageIndex / totalStages : 0;
  const percent = Math.max(0, Math.min(1, ratio)) * 100;

  return (
    <div className="flex flex-col gap-2">
      <p className="text-muted-foreground text-sm">{stageLabel(stage)}</p>
      <div
        role="progressbar"
        aria-valuenow={stageIndex}
        aria-valuemin={0}
        aria-valuemax={totalStages}
        className="bg-muted h-2 w-full overflow-hidden rounded-full"
      >
        <div
          data-progress-fill
          className="bg-primary h-full rounded-full transition-all"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
