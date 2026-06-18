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

const MS_PER_DAY = 86_400_000;

// 로컬 타임존 기준 달력일(연·월·일). 히스토리 날짜 그룹핑(localDateKey)과
// 라벨(formatHistoryDate)이 같은 소스를 쓰도록 단일 헬퍼로 둔다 —
// 따로 계산하면 라벨은 "어제"인데 그룹핑 키는 다른 경계로 잡혀 구분선과 어긋날 수 있다.
function localYmd(date: Date): { y: number; m: number; d: number } {
  return { y: date.getFullYear(), m: date.getMonth(), d: date.getDate() };
}

// Ask 히스토리 날짜 구분선의 그룹핑 키. 로컬 달력일을 `YYYY-MM-DD` 로 직렬화한다.
export function localDateKey(iso: string): string {
  const { y, m, d } = localYmd(new Date(iso));
  const mm = String(m + 1).padStart(2, "0");
  const dd = String(d).padStart(2, "0");
  return `${y}-${mm}-${dd}`;
}

// Ask 히스토리 날짜 구분선 라벨: 오늘 / 어제 / `M월 D일` (로컬 달력일 기준).
// now 주입으로 결정적 테스트. 달력일 차는 로컬 필드를 UTC 자정에 투영해 정수일로
// 계산하므로 새벽 시간대·DST 영향을 받지 않는다("어제"=24시간 전이 아닌 달력상 전날).
export function formatHistoryDate(iso: string, now: Date = new Date()): string {
  const target = localYmd(new Date(iso));
  const today = localYmd(now);
  const targetUtc = Date.UTC(target.y, target.m, target.d);
  const todayUtc = Date.UTC(today.y, today.m, today.d);
  const dayDiff = Math.round((todayUtc - targetUtc) / MS_PER_DAY);
  if (dayDiff === 0) return "오늘";
  if (dayDiff === 1) return "어제";
  return `${target.m + 1}월 ${target.d}일`;
}
