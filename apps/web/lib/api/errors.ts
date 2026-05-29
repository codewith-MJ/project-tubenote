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

  const detail =
    parsed &&
    typeof parsed === "object" &&
    "detail" in parsed &&
    typeof (parsed as { detail: unknown }).detail === "object" &&
    (parsed as { detail: unknown }).detail !== null
      ? (parsed as { detail: Record<string, unknown> }).detail
      : undefined;

  const errorCode =
    detail && typeof detail.error_code === "string"
      ? detail.error_code
      : UNKNOWN_ERROR_CODE;
  const message =
    detail && typeof detail.message === "string"
      ? detail.message
      : `HTTP ${res.status}`;
  const retryable =
    detail && typeof detail.retryable === "boolean" ? detail.retryable : false;

  return new ApiError(res.status, errorCode, message, retryable, rawBody);
}
