import { describe, expect, it } from "vitest";

import { stageLabel } from "../stage-labels";

describe("stageLabel", () => {
  it("transcript_fetch → 자막 라벨", () => {
    expect(stageLabel("transcript_fetch")).toBe("자막을 가져오고 있어요");
  });

  it("chapter_split → 목차 라벨", () => {
    expect(stageLabel("chapter_split")).toBe("영상을 목차로 나누고 있어요");
  });

  it("chunking → 내용 정리 라벨", () => {
    expect(stageLabel("chunking")).toBe("내용을 정리하고 있어요");
  });

  it("chapter_summarize → 요약 라벨", () => {
    expect(stageLabel("chapter_summarize")).toBe("목차별 핵심을 요약하고 있어요");
  });

  it("후반 단계(embedding·qdrant_upsert·bm25_build)도 각각 라벨", () => {
    expect(stageLabel("embedding")).toBe("내용을 분석하고 있어요");
    expect(stageLabel("qdrant_upsert")).toBe("검색할 수 있게 저장하고 있어요");
    expect(stageLabel("bm25_build")).toBe("검색 준비를 마무리하고 있어요");
  });

  it("미매핑 단계 → 폴백 라벨", () => {
    expect(stageLabel("unknown_stage")).toBe("준비 중이에요");
  });

  it("빈 문자열 → 폴백 라벨", () => {
    expect(stageLabel("")).toBe("준비 중이에요");
  });
});
