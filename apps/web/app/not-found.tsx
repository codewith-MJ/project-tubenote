import Link from "next/link";

import { ErrorPage } from "@/components/error-page";
import { Button } from "@/components/ui/button";

// 매칭되지 않는 URL(오타 경로 등)에 보여주는 404 화면(Next 규약 파일, 서버 컴포넌트).
// 셸 밖(전역)에서 렌더되므로 전체화면으로 띄운다.
export default function NotFound() {
  return (
    <ErrorPage
      fullScreen
      title="페이지를 찾을 수 없어요"
      description="주소를 다시 확인해주세요."
    >
      <Button
        size="lg"
        variant="outline"
        className="h-11 w-full"
        render={<Link href="/" />}
      >
        홈으로
      </Button>
    </ErrorPage>
  );
}
