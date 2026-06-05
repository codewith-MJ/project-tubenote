"use client";

import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { useState } from "react";

// QueryClient는 컴포넌트 바깥에서 만들면 서버에서 요청 간 캐시가 공유될 수
// 있으므로, useState 초기화로 클라이언트(브라우저 탭)당 1개만 생성한다.
function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // 현재 수동 fetch 동작과 동일하게: 실패 시 재시도하지 않고
        // (404 등을 반복 호출하지 않음), 창 포커스 복귀로 자동 재요청하지 않음.
        retry: false,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(makeQueryClient);

  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}
