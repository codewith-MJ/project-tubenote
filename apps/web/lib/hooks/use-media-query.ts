"use client";

import { useEffect, useState } from "react";

// CSS 미디어쿼리 매치 여부를 구독한다. SSR·첫 클라이언트 렌더는 false 를 돌려주고
// (서버엔 matchMedia 가 없음) mount 직후 실제 값으로 동기화해 hydration mismatch 를 피한다.
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState<boolean>(false);

  useEffect(() => {
    const mql = window.matchMedia(query);
    const sync = () => setMatches(mql.matches);
    sync();
    mql.addEventListener("change", sync);
    return () => mql.removeEventListener("change", sync);
  }, [query]);

  return matches;
}
