import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/errors";
import {
  mapApiError,
  messageForErrorCode,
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
