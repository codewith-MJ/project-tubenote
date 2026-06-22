import { AlertCircle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

type ErrorPageProps = {
  icon?: LucideIcon;
  title: string;
  description?: string;
  children?: ReactNode;
};

// 라우트 진입·렌더 실패를 아이콘+제목+안내+액션으로 보여주는 전체화면 표시 컴포넌트.
// 순수 표시만 담당하고(상태·이벤트 없음), 액션 버튼/링크는 부모가 children 으로 주입한다.
export function ErrorPage({
  icon: Icon = AlertCircle,
  title,
  description,
  children,
}: ErrorPageProps) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-4 py-16 text-center"
    >
      <Icon className="text-brand-red size-12" aria-hidden="true" />
      <div className="space-y-1">
        <h2 className="text-lg font-semibold">{title}</h2>
        {description && (
          <p className="text-muted-foreground text-sm">{description}</p>
        )}
      </div>
      {children && <div className="flex items-center gap-3">{children}</div>}
    </div>
  );
}
