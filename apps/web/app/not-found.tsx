import { SearchX } from "lucide-react";
import Link from "next/link";

import { ErrorPage } from "@/components/error-page";
import { Button } from "@/components/ui/button";

// 매칭되지 않는 URL(오타 경로 등)에 보여주는 404 화면(Next 규약 파일, 서버 컴포넌트).
export default function NotFound() {
  return (
    <section className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
      <ErrorPage
        icon={SearchX}
        title="페이지를 찾을 수 없어요"
        description="주소를 다시 확인해주세요."
      >
        <Button render={<Link href="/" />} variant="outline">
          홈으로
        </Button>
      </ErrorPage>
    </section>
  );
}
