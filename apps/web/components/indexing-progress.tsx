import { Loader2 } from "lucide-react";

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
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2">
        <Loader2
          className="text-brand-red size-4 shrink-0 animate-spin"
          aria-hidden="true"
        />
        <p className="text-foreground text-sm font-medium">
          {stageLabel(stage)}
        </p>
      </div>
      <div
        role="progressbar"
        aria-valuenow={stageIndex}
        aria-valuemin={0}
        aria-valuemax={totalStages}
        className="bg-muted h-3 w-full overflow-hidden rounded-full"
      >
        <div
          data-progress-fill
          className="bg-brand-red h-full rounded-full transition-all duration-500"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
