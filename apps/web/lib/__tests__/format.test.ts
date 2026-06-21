import { describe, expect, it } from "vitest";

import {
  formatDuration,
  formatHistoryDate,
  formatTimestamp,
  localDateKey,
} from "@/lib/format";

describe("formatDuration", () => {
  it("60초 미만은 '초'만", () => {
    expect(formatDuration(45)).toBe("45초");
  });
  it("정확히 분 단위면 '분'만", () => {
    expect(formatDuration(600)).toBe("10분");
  });
  it("분·초 모두 있으면 'N분 N초'", () => {
    expect(formatDuration(90)).toBe("1분 30초");
  });
  it("0초", () => {
    expect(formatDuration(0)).toBe("0초");
  });
  it("음수는 0초로 처리", () => {
    expect(formatDuration(-5)).toBe("0초");
  });
  it("소수점은 내림", () => {
    expect(formatDuration(89.9)).toBe("1분 29초");
  });
});

describe("formatTimestamp", () => {
  it("분·초 모두 두 자리로 채움", () => {
    expect(formatTimestamp(90)).toBe("[01:30]");
  });
  it("0초는 [00:00]", () => {
    expect(formatTimestamp(0)).toBe("[00:00]");
  });
  it("두 자리 분도 그대로", () => {
    expect(formatTimestamp(5400)).toBe("[90:00]");
  });
  it("음수는 [00:00]", () => {
    expect(formatTimestamp(-5)).toBe("[00:00]");
  });
  it("소수점은 내림", () => {
    expect(formatTimestamp(130.9)).toBe("[02:10]");
  });
});

// ISO 문자열은 로컬 달력일 기준으로 그룹핑·라벨링한다. 테스트는 now·대상 시각을
// 모두 로컬 Date 필드로 만들어(.toISOString() 으로 직렬화) 머신 타임존과 무관하게
// 달력일 경계를 결정적으로 검증한다.
describe("formatHistoryDate", () => {
  it("같은 달력일이면 '오늘'", () => {
    const now = new Date(2026, 5, 18, 14, 0);
    const iso = new Date(2026, 5, 18, 9, 0).toISOString();
    expect(formatHistoryDate(iso, now)).toBe("오늘");
  });
  it("달력상 전날이면 '어제'", () => {
    const now = new Date(2026, 5, 18, 14, 0);
    const iso = new Date(2026, 5, 17, 20, 0).toISOString();
    expect(formatHistoryDate(iso, now)).toBe("어제");
  });
  it("새벽이어도 24시간이 아닌 달력일 기준 — now 00:30, 전날 23:30 = 어제", () => {
    const now = new Date(2026, 5, 18, 0, 30);
    const iso = new Date(2026, 5, 17, 23, 30).toISOString();
    expect(formatHistoryDate(iso, now)).toBe("어제");
  });
  it("이틀 이상 전이면 'M월 D일'", () => {
    const now = new Date(2026, 5, 18, 14, 0);
    const iso = new Date(2026, 5, 15, 10, 0).toISOString();
    expect(formatHistoryDate(iso, now)).toBe("6월 15일");
  });
});

describe("localDateKey", () => {
  it("로컬 YYYY-MM-DD 로 월·일을 두 자리로 채움", () => {
    const iso = new Date(2026, 5, 7, 9, 0).toISOString();
    expect(localDateKey(iso)).toBe("2026-06-07");
  });
  it("formatHistoryDate 와 같은 달력일 경계를 쓴다 — 새벽 대상도 그 날짜 키", () => {
    const iso = new Date(2026, 5, 17, 23, 30).toISOString();
    expect(localDateKey(iso)).toBe("2026-06-17");
  });
});
