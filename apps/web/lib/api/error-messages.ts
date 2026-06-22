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
  private_video: { message: "비공개이거나 지역 제한된 영상은 담을 수 없어요." },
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

// Ask 실패가 "다시 시도"로 풀릴 수 있는지 판정. 비-재시도만 allowlist 로 둔다 —
// no_grounding(질문을 바꿔야 함)·indexing_incomplete(분석 완료를 기다려야 함)는
// 같은 질문을 재전송해도 결과가 같아 무의미. 그 외(internal_error/network_error/미지)는
// 일시 오류로 보고 재시도 허용(GENERIC_FALLBACK "잠시 후 다시 시도해주세요"의 의미와 일치).
const NON_RETRYABLE_ERROR_CODES = new Set(["no_grounding", "indexing_incomplete"]);

export function isRetryableErrorCode(code: string): boolean {
  return !NON_RETRYABLE_ERROR_CODES.has(code);
}

// 인덱싱 job 실패 코드 → 한국어 안내(과거형). 진행형 STAGE_LABELS(stage-labels.ts)
// 와 같은 어휘(목차/내용 분석/저장)를 쓰되, 실패는 별도 표로 둔다(맥락이 다름).
// 코드 출처: apps/api indexing_pipeline 의 ERROR_* 상수.
const JOB_ERROR_MESSAGES: Record<string, string> = {
  no_transcript:
    "이 영상에는 자막이 없어 노트를 만들 수 없어요. 음성 인식 지원은 준비 중이에요.",
  private_video: "비공개이거나 지역 제한된 영상이라 처리할 수 없어요.",
  chapter_split_failed: "영상을 목차로 나누는 중 문제가 생겼어요.",
  embedding_failed: "내용을 분석하는 중 문제가 생겼어요.",
  vector_upsert_failed: "검색할 수 있게 저장하는 중 문제가 생겼어요.",
  indexing_failed: "영상을 준비하는 중 문제가 생겼어요.",
};

// job.error.error_code(또는 SSE error 프레임) → 사용자 노출 메시지. 미지 코드는
// 일반 fallback. 등록(POST /videos) 에러는 mapApiError 를 쓰고, 이건 인덱싱 실패용.
export function messageForJobError(code: string): string {
  return JOB_ERROR_MESSAGES[code] ?? GENERIC_FALLBACK;
}
