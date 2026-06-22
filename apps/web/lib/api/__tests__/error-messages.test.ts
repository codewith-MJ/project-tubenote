import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/errors";
import {
  isRetryableErrorCode,
  mapApiError,
  messageForErrorCode,
  messageForJobError,
} from "@/lib/api/error-messages";

function makeError(errorCode: string, status = 400): ApiError {
  return new ApiError(status, errorCode, "msg", false, "");
}

describe("mapApiError", () => {
  it("invalid_url → URL 안내", () => {
    expect(mapApiError(makeError("invalid_url"))).toEqual({
      message: "YouTube 영상 URL을 다시 확인해주세요.",
    });
  });

  it("video_too_long → 90분 제한 안내", () => {
    expect(mapApiError(makeError("video_too_long", 422))).toEqual({
      message: "90분 이하 영상만 담을 수 있어요.",
    });
  });

  it("metadata_unavailable → 라이브 미지원 안내", () => {
    expect(mapApiError(makeError("metadata_unavailable"))).toEqual({
      message: "라이브 또는 예정 방송은 아직 지원하지 않아요.",
    });
  });

  it("auth_required → redirect-login action", () => {
    expect(mapApiError(makeError("auth_required", 401))).toEqual({
      message: "다시 로그인이 필요해요.",
      action: "redirect-login",
    });
  });

  it("private_video → 비공개·지역제한 안내", () => {
    expect(mapApiError(makeError("private_video", 403))).toEqual({
      message: "비공개이거나 지역 제한된 영상은 담을 수 없어요.",
    });
  });

  it("미지 errorCode → 일반 fallback", () => {
    expect(mapApiError(makeError("something_else", 500))).toEqual({
      message: "잠시 후 다시 시도해주세요.",
    });
  });

  it("ApiError 아닌 에러 → 네트워크 fallback", () => {
    expect(mapApiError(new Error("network down"))).toEqual({
      message: "연결을 확인하고 다시 시도해주세요.",
    });
  });

  it("unknown 값(string 등) → 네트워크 fallback", () => {
    expect(mapApiError("oops")).toEqual({
      message: "연결을 확인하고 다시 시도해주세요.",
    });
  });
});

describe("messageForErrorCode", () => {
  it("no_grounding → 질문 바꾸기 안내", () => {
    expect(messageForErrorCode("no_grounding")).toBe(
      "관련 내용을 찾지 못했어요. 질문을 바꿔서 다시 물어봐 주세요.",
    );
  });

  it("indexing_incomplete → 분석 완료 안내", () => {
    expect(messageForErrorCode("indexing_incomplete")).toBe(
      "영상 분석이 끝나면 질문할 수 있어요.",
    );
  });

  it("network_error → 네트워크 안내", () => {
    expect(messageForErrorCode("network_error")).toBe(
      "연결을 확인하고 다시 시도해주세요.",
    );
  });

  it("internal_error 등 미지 코드 → 일반 fallback", () => {
    expect(messageForErrorCode("internal_error")).toBe(
      "잠시 후 다시 시도해주세요.",
    );
  });
});

describe("messageForJobError", () => {
  it("no_transcript → 자막 없음 안내", () => {
    expect(messageForJobError("no_transcript")).toBe(
      "이 영상에는 자막이 없어 노트를 만들 수 없어요. 음성 인식 지원은 준비 중이에요.",
    );
  });

  it("private_video → 비공개·지역제한 안내(job 맥락)", () => {
    expect(messageForJobError("private_video")).toBe(
      "비공개이거나 지역 제한된 영상이라 처리할 수 없어요.",
    );
  });

  it("chapter_split_failed → 목차 단계 실패 안내", () => {
    expect(messageForJobError("chapter_split_failed")).toBe(
      "영상을 목차로 나누는 중 문제가 생겼어요.",
    );
  });

  it("embedding_failed → 분석 단계 실패 안내", () => {
    expect(messageForJobError("embedding_failed")).toBe(
      "내용을 분석하는 중 문제가 생겼어요.",
    );
  });

  it("vector_upsert_failed → 저장 단계 실패 안내", () => {
    expect(messageForJobError("vector_upsert_failed")).toBe(
      "검색할 수 있게 저장하는 중 문제가 생겼어요.",
    );
  });

  it("indexing_failed → 일반 실패 안내", () => {
    expect(messageForJobError("indexing_failed")).toBe(
      "영상을 준비하는 중 문제가 생겼어요.",
    );
  });

  it("미지 코드 → 일반 fallback", () => {
    expect(messageForJobError("something_else")).toBe("잠시 후 다시 시도해주세요.");
  });
});

describe("isRetryableErrorCode", () => {
  it("no_grounding → 재시도 불가(질문을 바꿔야 함)", () => {
    expect(isRetryableErrorCode("no_grounding")).toBe(false);
  });

  it("indexing_incomplete → 재시도 불가(분석 완료를 기다려야 함)", () => {
    expect(isRetryableErrorCode("indexing_incomplete")).toBe(false);
  });

  it("internal_error → 재시도 가능(일시 오류)", () => {
    expect(isRetryableErrorCode("internal_error")).toBe(true);
  });

  it("network_error → 재시도 가능", () => {
    expect(isRetryableErrorCode("network_error")).toBe(true);
  });

  it("미지 코드 → 재시도 가능(보수적으로 일시 오류로 간주)", () => {
    expect(isRetryableErrorCode("something_else")).toBe(true);
  });
});
