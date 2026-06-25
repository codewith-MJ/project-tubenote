import type { AskHistoryItem } from "@/lib/api/videos";
import { formatHistoryDate, localDateKey } from "@/lib/format";
import type { AskMessage } from "@/lib/hooks/use-ask";

// 저장된 Ask 1건을 라이브 채팅과 동일한 [user, assistant] 메시지 쌍으로 변환한다.
// 같은 MessageItem 컴포넌트로 렌더해 과거·라이브가 한 스트림으로 이어지게 한다.
// id 는 ask_id 기반으로 결정적이라 라이브의 m0/m1… 과 충돌하지 않는다.
export function askHistoryItemToMessages(item: AskHistoryItem): AskMessage[] {
  const user: AskMessage = {
    id: `h-${item.ask_id}-u`,
    role: "user",
    content: item.query,
  };

  // 근거 없는 답(error_code 존재)은 흘린 초안 본문·citation 을 절대 노출하지 않는다.
  // 라이브 에러 경로(use-ask onError)와 동일하게 본문을 비우고 에러 코드만 남긴다.
  if (item.error_code !== null) {
    return [
      user,
      {
        id: `h-${item.ask_id}-a`,
        role: "assistant",
        content: "",
        citations: [],
        errorCode: item.error_code,
        status: "error",
      },
    ];
  }

  return [
    user,
    {
      id: `h-${item.ask_id}-a`,
      role: "assistant",
      content: item.answer ?? "",
      citations: item.citations ?? [],
      errorCode: null,
      status: "done",
    },
  ];
}

// 날짜 구분선 삽입을 위한 렌더 모델. dateKey 는 그룹핑용(로컬 YYYY-MM-DD),
// label 은 표시용(오늘/어제/M월 D일). 패널은 dateKey 가 바뀔 때만 구분선을 넣는다.
export type RenderEntry = {
  message: AskMessage;
  dateKey: string;
  label: string;
};

// 히스토리(오래된 것 위)와 라이브(아래)를 하나의 렌더 스트림으로 조립한다.
// 히스토리 항목 쌍은 created_at, 라이브 메시지는 now(=이번 세션, 오늘) 기준으로
// dateKey/label 을 부여한다. 순서·날짜 로직을 컴포넌트 밖 순수 함수로 빼 단위 테스트한다.
export function buildRenderEntries(
  historyItems: AskHistoryItem[],
  liveMessages: AskMessage[],
  now: Date,
): RenderEntry[] {
  const historyEntries: RenderEntry[] = historyItems.flatMap((item) => {
    const dateKey = localDateKey(item.created_at);
    const label = formatHistoryDate(item.created_at, now);
    return askHistoryItemToMessages(item).map((message) => ({
      message,
      dateKey,
      label,
    }));
  });

  const nowKey = localDateKey(now.toISOString());
  const nowLabel = formatHistoryDate(now.toISOString(), now);
  const liveEntries: RenderEntry[] = liveMessages.map((message) => ({
    message,
    dateKey: nowKey,
    label: nowLabel,
  }));

  return [...historyEntries, ...liveEntries];
}
