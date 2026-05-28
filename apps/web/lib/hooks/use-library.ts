"use client";

import { useCallback, useEffect, useState } from "react";

import { listLibrary, type LibraryItem } from "@/lib/api/videos";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

type LibraryState = {
  items: LibraryItem[];
  isLoading: boolean;
  error: ApiError | null;
  refetch: () => Promise<void>;
};

export function useLibrary(): LibraryState {
  const { session, isLoading: sessionLoading } = useSession();
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiError | null>(null);

  const accessToken = session?.access_token ?? null;

  const fetchLibrary = useCallback(async (): Promise<void> => {
    if (!accessToken) return;
    setIsLoading(true);
    setError(null);
    try {
      const data = await listLibrary(accessToken);
      setItems(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err);
      } else {
        throw err;
      }
    } finally {
      setIsLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    if (sessionLoading) return;
    if (!accessToken) {
      // 세션 확정 + 토큰 없음 → 미인증 안전망 (layout에서 redirect되었어야 함)
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setItems([]);
      setIsLoading(false);
      return;
    }
    void fetchLibrary();
  }, [sessionLoading, accessToken, fetchLibrary]);

  return { items, isLoading, error, refetch: fetchLibrary };
}
