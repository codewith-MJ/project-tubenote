export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly retryable: boolean;
  readonly rawBody: string;

  constructor(
    status: number,
    errorCode: string,
    message: string,
    retryable: boolean,
    rawBody: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.retryable = retryable;
    this.rawBody = rawBody;
  }
}

const UNKNOWN_ERROR_CODE = "unknown_error";

export async function parseApiError(res: Response): Promise<ApiError> {
  const rawBody = await res.text();

  let parsed: unknown;
  try {
    parsed = rawBody.length > 0 ? JSON.parse(rawBody) : undefined;
  } catch {
    parsed = undefined;
  }

  // 백엔드 표준 에러 봉투는 최상위 평탄 형태 {error_code, message, retryable}.
  // 봉투가 없거나(빈 body·HTML) 키가 빠지면 보수적 폴백.
  const body =
    parsed && typeof parsed === "object"
      ? (parsed as Record<string, unknown>)
      : undefined;

  const errorCode =
    body && typeof body.error_code === "string"
      ? body.error_code
      : UNKNOWN_ERROR_CODE;
  const message =
    body && typeof body.message === "string"
      ? body.message
      : `HTTP ${res.status}`;
  const retryable =
    body && typeof body.retryable === "boolean" ? body.retryable : false;

  return new ApiError(res.status, errorCode, message, retryable, rawBody);
}
