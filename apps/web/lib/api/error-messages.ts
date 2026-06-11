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

// Ask(질문하기) 에러 코드 → 한국어 안내. HTTP 비-200(ApiError.errorCode)과
// SSE error 프레임(onError 의 error_code)이 같은 코드를 쓰므로 한 표로 처리한다.
const ASK_ERROR_MESSAGES: Record<string, string> = {
  // 근거 못 찾음: 일시 오류가 아니라 질문을 바꿔야 하는 상황.
  no_grounding: "관련 내용을 찾지 못했어요. 질문을 바꿔서 다시 물어봐 주세요.",
  indexing_incomplete: "영상 분석이 끝나면 질문할 수 있어요.",
  network_error: NETWORK_FALLBACK,
};

// 에러 "코드" 문자열을 직접 받아 사용자 노출 메시지로 변환한다(useAsk 는 코드만
// 저장). 미지 코드(internal_error 등)는 일반 fallback.
export function messageForErrorCode(code: string): string {
  return ASK_ERROR_MESSAGES[code] ?? GENERIC_FALLBACK;
}
