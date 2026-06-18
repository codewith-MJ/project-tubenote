"use client";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import type { LibraryItem } from "@/lib/api/videos";
import { useRemoveFromLibrary } from "@/lib/hooks/use-remove-from-library";

type RemoveFromLibraryDialogProps = {
  item: LibraryItem;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

// 라이브러리 제거 확인 다이얼로그. 표시 전용 — 라우터·토스트는 모르고,
// 확정 시 mutate만 호출한다(부수효과는 useRemoveFromLibrary 옵션 레벨에서 처리).
export function RemoveFromLibraryDialog({
  item,
  open,
  onOpenChange,
}: RemoveFromLibraryDialogProps) {
  const { mutate } = useRemoveFromLibrary();

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>라이브러리에서 제거할까요?</AlertDialogTitle>
          <AlertDialogDescription>
            &lsquo;{item.title}&rsquo;을(를) 라이브러리에서 빼고, 이 영상에 대한
            내 질문·답변 기록도 삭제해요.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>취소</AlertDialogCancel>
          <AlertDialogAction
            render={<Button variant="destructive" />}
            onClick={() => mutate(item.video_id)}
          >
            제거
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
