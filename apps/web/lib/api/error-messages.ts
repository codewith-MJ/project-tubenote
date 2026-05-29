import { ApiError } from "./errors";

export type ErrorAction = "redirect-login";

export type MappedError = {
  message: string;
  action?: ErrorAction;
};

const NETWORK_FALLBACK = "연결을 확인하고 다시 시도해주세요.";
const GENERIC_FALLBACK = "잠시 후 다시 시도해주세요.";

const ERROR_CODE_MESSAGES: Record<string, MappedError> = {
  invalid_url: { message: "YouTube 영상 URL을 다시 확인해주세요." },
  video_too_long: { message: "90분 이하 영상만 담을 수 있어요." },
  metadata_unavailable: {
    message: "라이브 또는 예정 방송은 아직 지원하지 않아요.",
  },
  auth_required: {
    message: "다시 로그인이 필요해요.",
    action: "redirect-login",
  },
};

export function mapApiError(err: unknown): MappedError {
  if (err instanceof ApiError) {
    return ERROR_CODE_MESSAGES[err.errorCode] ?? { message: GENERIC_FALLBACK };
  }
  return { message: NETWORK_FALLBACK };
}
