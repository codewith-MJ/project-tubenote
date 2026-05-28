import { describe, expect, it } from "vitest";

import { formatDuration } from "@/lib/format";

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
