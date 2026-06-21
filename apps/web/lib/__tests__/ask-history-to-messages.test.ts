import { describe, expect, it } from "vitest";

import type { AskHistoryItem } from "@/lib/api/videos";
import {
  askHistoryItemToMessages,
  buildRenderEntries,
} from "@/lib/ask-history-to-messages";
import type { AskMessage } from "@/lib/hooks/use-ask";

function item(overrides: Partial<AskHistoryItem> = {}): AskHistoryItem {
  return {
    ask_id: "a1",
    query: "핵심이 뭐야?",
    answer: "핵심은 이것입니다.",
    citations: [{ chunk_id: "c1", quote: "근거", anchor_sec: 12 }],
    route: "factual",
    latency_ms: 800,
    error_code: null,
    created_at: new Date(2026, 5, 18, 9, 0).toISOString(),
    ...overrides,
  };
}

describe("askHistoryItemToMessages", () => {
  it("성공 항목 → [user, assistant(done)] 쌍, 답변·citation 보존", () => {
    const [user, assistant] = askHistoryItemToMessages(item());

    expect(user).toEqual({ id: "h-a1-u", role: "user", content: "핵심이 뭐야?" });
    expect(assistant).toEqual({
      id: "h-a1-a",
      role: "assistant",
      content: "핵심은 이것입니다.",
      citations: [{ chunk_id: "c1", quote: "근거", anchor_sec: 12 }],
      errorCode: null,
      status: "done",
    });
  });

  it("에러 항목 → assistant(error), 초안 답변·citation 절대 비노출", () => {
    const [, assistant] = askHistoryItemToMessages(
      item({ error_code: "no_grounding", answer: "흘린 초안", citations: null }),
    );

    expect(assistant).toMatchObject({
      role: "assistant",
      content: "",
      citations: [],
      errorCode: "no_grounding",
      status: "error",
    });
  });

  it("성공인데 citations 가 null 이면 빈 배열로", () => {
    const [, assistant] = askHistoryItemToMessages(item({ citations: null }));
    expect(assistant).toMatchObject({ status: "done", citations: [] });
  });

  it("방어: 성공(error_code null)인데 answer 가 null 이면 빈 문자열(throw 안 함)", () => {
    const [, assistant] = askHistoryItemToMessages(item({ answer: null }));
    expect(assistant).toMatchObject({ status: "done", content: "" });
  });

  it("id 는 ask_id 기반 결정적 — 라이브 m0/m1 과 충돌 없음", () => {
    const [user, assistant] = askHistoryItemToMessages(item({ ask_id: "xyz" }));
    expect(user.id).toBe("h-xyz-u");
    expect(assistant.id).toBe("h-xyz-a");
  });
});

describe("buildRenderEntries", () => {
  const now = new Date(2026, 5, 18, 14, 0); // 오늘

  const liveMessages: AskMessage[] = [
    { id: "m0", role: "user", content: "라이브 질문" },
    {
      id: "m1",
      role: "assistant",
      content: "라이브 답변",
      citations: [],
      errorCode: null,
      status: "done",
    },
  ];

  it("히스토리 먼저, 라이브 나중 순서로 합친다", () => {
    const entries = buildRenderEntries([item({ ask_id: "h1" })], liveMessages, now);
    expect(entries.map((e) => e.message.id)).toEqual([
      "h-h1-u",
      "h-h1-a",
      "m0",
      "m1",
    ]);
  });

  it("히스토리 항목 쌍은 created_at 의 dateKey/label, 라이브는 now(오늘) 기준", () => {
    const yesterday = item({
      ask_id: "h1",
      created_at: new Date(2026, 5, 17, 20, 0).toISOString(),
    });
    const entries = buildRenderEntries([yesterday], liveMessages, now);

    expect(entries[0]).toMatchObject({ dateKey: "2026-06-17", label: "어제" });
    expect(entries[1]).toMatchObject({ dateKey: "2026-06-17", label: "어제" });
    expect(entries[2]).toMatchObject({ dateKey: "2026-06-18", label: "오늘" });
    expect(entries[3]).toMatchObject({ dateKey: "2026-06-18", label: "오늘" });
  });

  it("오늘 작성된 히스토리는 라이브와 같은 dateKey 라 경계가 안 생긴다(자연 병합)", () => {
    const todayItem = item({
      ask_id: "h1",
      created_at: new Date(2026, 5, 18, 8, 0).toISOString(),
    });
    const entries = buildRenderEntries([todayItem], liveMessages, now);
    expect(new Set(entries.map((e) => e.dateKey))).toEqual(
      new Set(["2026-06-18"]),
    );
  });

  it("히스토리·라이브가 모두 비면 빈 배열", () => {
    expect(buildRenderEntries([], [], now)).toEqual([]);
  });
});
