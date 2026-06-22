import { describe, expect, it } from "vitest";

import { ApiError, parseApiError } from "../errors";

function makeResponse(status: number, body: string): Response {
  return new Response(body, { status });
}

describe("parseApiError", () => {
  it("정상 envelope(평탄) → status·errorCode·message·retryable 보존", async () => {
    const res = makeResponse(
      400,
      JSON.stringify({
        error_code: "invalid_url",
        message: "유효하지 않은 URL",
        retryable: false,
      }),
    );

    const err = await parseApiError(res);

    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(400);
    expect(err.errorCode).toBe("invalid_url");
    expect(err.message).toBe("유효하지 않은 URL");
    expect(err.retryable).toBe(false);
  });

  it("평탄 envelope → retryable=true 보존", async () => {
    const res = makeResponse(
      503,
      JSON.stringify({
        error_code: "internal_error",
        message: "일시 오류",
        retryable: true,
      }),
    );

    const err = await parseApiError(res);

    expect(err.errorCode).toBe("internal_error");
    expect(err.retryable).toBe(true);
  });

  it("envelope 누락(빈 body) → errorCode 'unknown_error', retryable false", async () => {
    const res = makeResponse(500, "");

    const err = await parseApiError(res);

    expect(err.status).toBe(500);
    expect(err.errorCode).toBe("unknown_error");
    expect(err.retryable).toBe(false);
    expect(err.rawBody).toBe("");
  });

  it("JSON 파싱 실패 → errorCode 'unknown_error', rawBody 보존", async () => {
    const res = makeResponse(502, "<html>Bad Gateway</html>");

    const err = await parseApiError(res);

    expect(err.status).toBe(502);
    expect(err.errorCode).toBe("unknown_error");
    expect(err.rawBody).toBe("<html>Bad Gateway</html>");
  });
});
