import { cn } from "@/lib/utils";

type LogoSize = "sm" | "md" | "lg";

const SIZE_MAP: Record<LogoSize, { mark: string; text: string; gap: string }> =
  {
    sm: { mark: "size-5", text: "text-base", gap: "gap-1.5" },
    md: { mark: "size-7", text: "text-lg", gap: "gap-2" },
    lg: { mark: "size-12", text: "text-4xl sm:text-5xl", gap: "gap-2.5" },
  };

function LogoMark({ className }: { className: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      aria-hidden="true"
      role="img"
    >
      {/* 노트 본체 + 우상단 dog-ear */}
      <path
        d="M5 2 H16.5 L22 7.5 V19 a3 3 0 0 1 -3 3 H5 a3 3 0 0 1 -3 -3 V5 a3 3 0 0 1 3 -3 Z"
        className="fill-brand-red"
      />
      <path
        d="M16.5 2 V5.5 a2 2 0 0 0 2 2 H22 Z"
        fill="white"
        fillOpacity="0.85"
      />
      <path
        d="M10 8.5 L10 15.5 L16 12 Z"
        fill="white"
        stroke="white"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Logo({
  size = "md",
  withWordmark = true,
}: {
  size?: LogoSize;
  withWordmark?: boolean;
}) {
  const s = SIZE_MAP[size];

  return (
    <span className={cn("inline-flex items-center", s.gap)}>
      <LogoMark className={cn("shrink-0", s.mark)} />
      {withWordmark && (
        <span
          className={cn(
            "font-display font-semibold tracking-tight leading-none",
            s.text,
          )}
        >
          <span className="text-brand-red">Tube</span>Note
        </span>
      )}
    </span>
  );
}
