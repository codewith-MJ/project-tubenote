"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";

import { removeFromLibrary, type LibraryItem } from "@/lib/api/videos";
import { askHistoryQueryKey } from "@/lib/hooks/use-ask-history";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import { useSession } from "@/lib/hooks/use-session";

type RemoveContext = {
  previous: LibraryItem[] | undefined;
  key: (string | null)[];
};

// 라이브러리에서 영상 제거(낙관적). 모든 부수효과(롤백·토스트·invalidate·홈 이동)를
// useMutation 옵션 레벨에 둔다 — 낙관적 제거가 일어나면 이 훅을 소유한 SidebarItem이
// 즉시 언마운트되는데, per-call mutate 콜백은 옵저버 리스너가 남아 있을 때만 실행되어
// 누락된다. 옵션 레벨 콜백은 Mutation 자체가 실행하므로 언마운트와 무관하게 동작한다.
export function useRemoveFromLibrary() {
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const { session } = useSession();
  const accessToken = session?.access_token ?? null;
  const userId = session?.user?.id ?? null;

  return useMutation<void, Error, string, RemoveContext>({
    mutationFn: (videoId: string) => {
      if (accessToken === null) {
        throw new Error("로그인이 필요합니다.");
      }
      return removeFromLibrary(accessToken, videoId);
    },
    onMutate: async (videoId: string) => {
      const key = [...LIBRARY_QUERY_KEY, userId];
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<LibraryItem[]>(key);
      queryClient.setQueryData<LibraryItem[]>(key, (old) =>
        (old ?? []).filter((item) => item.video_id !== videoId),
      );
      return { previous, key };
    },
    onError: (_error, _videoId, context) => {
      if (context) {
        queryClient.setQueryData(context.key, context.previous);
      }
      toast.error("제거하지 못했어요. 잠시 후 다시 시도해주세요.");
    },
    onSuccess: (_data, videoId) => {
      toast.success("라이브러리에서 제거했어요");
      // BE 는 영상 제거 시 본인 ask_history 도 같은 트랜잭션에서 지운다(library_store.remove).
      // 그 영상의 ask-history 캐시는 stale 이 아니라 실제로 삭제된 것이므로 invalidate(재요청)가 아니라
      // removeQueries(폐기)가 맞다. onError(제거 실패) 경로에선 BE 가 안 지웠으므로 여기(onSuccess)에서만 폐기.
      queryClient.removeQueries({ queryKey: askHistoryQueryKey(userId, videoId) });
      // 보던 영상이 제거됐으면 홈으로(목록에 없는 페이지에 머물지 않도록).
      if (pathname === `/videos/${videoId}`) {
        router.push("/");
      }
    },
    onSettled: () => {
      // prefix 매칭으로 사용자 스코프 키를 무효화 → 서버 권위 상태로 재조회.
      queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
    },
  });
}
