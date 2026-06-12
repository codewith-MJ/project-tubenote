import { describe, expect, it } from "vitest";

import { formatDuration, formatTimestamp } from "@/lib/format";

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
