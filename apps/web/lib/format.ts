export function formatDuration(sec: number): string {
  const total = Math.max(0, Math.floor(sec));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;

  if (minutes === 0) return `${seconds}초`;
  if (seconds === 0) return `${minutes}분`;
  return `${minutes}분 ${seconds}초`;
}

// Citation 칩·근거 마커용 시계 표기. 분·초 모두 두 자리(`[mm:ss]`)로 채워
// 답변 본문의 인라인 마커와 동일한 형식을 유지한다(CONTEXT.md 규약).
export function formatTimestamp(sec: number): string {
  const total = Math.max(0, Math.floor(sec));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(seconds).padStart(2, "0");
  return `[${mm}:${ss}]`;
}
