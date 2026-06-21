"use client";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>라이브러리에서 제거할까요?</DialogTitle>
          <DialogDescription className="break-keep">
            &lsquo;{item.title}&rsquo;을(를) 라이브러리에서 빼고, 이 영상에 대한
            내 질문·답변 기록도 삭제해요.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
          <DialogClose
            render={<Button variant="destructive" />}
            onClick={() => mutate(item.video_id)}
          >
            제거
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
