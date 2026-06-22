// 에러/로그인 화면 일러스트.
// - ErrorMascot:       에러 화면용 노트 캐릭터 (연필·돋보기를 든 마스코트)
// - LoginIllustration: 로그인 화면용 장면 일러스트 (노트 + 재생 + 돋보기)

const RED = "#cc0000";
const INK = "#1f1f1f";
const YELLOW = "#f5b301";
const SKY = "#4aa3e0";
const WOOD = "#e8c79a";
const ERASER = "#ec9aa0";

// 에러 화면용 — 빨간 노트를 의인화한 마스코트. 두 손에 연필·돋보기, 다리 포함.
export function ErrorMascot({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 220" className={className} role="img" aria-hidden="true">
      {/* 바닥 그림자 (발에 붙도록) */}
      <ellipse cx="110" cy="177" rx="48" ry="6.5" fill="#000000" opacity="0.06" />

      {/* 다리 */}
      <path d="M94 144 V168" stroke={RED} strokeWidth="14" strokeLinecap="round" />
      <path d="M126 144 V168" stroke={RED} strokeWidth="14" strokeLinecap="round" />
      <ellipse cx="90" cy="170" rx="11" ry="5" fill={RED} />
      <ellipse cx="130" cy="170" rx="11" ry="5" fill={RED} />

      {/* 팔 (본체 뒤) — 양쪽 다 위로 */}
      <path d="M70 92 Q48 84 38 68" stroke={RED} strokeWidth="12" strokeLinecap="round" fill="none" />
      <path d="M150 92 Q172 86 182 70" stroke={RED} strokeWidth="12" strokeLinecap="round" fill="none" />

      {/* 돋보기 (왼손) — 위를 향함 */}
      <line x1="36" y1="62" x2="29" y2="50" stroke={INK} strokeWidth="6" strokeLinecap="round" />
      <circle cx="25" cy="42" r="13" fill="#d6edf8" stroke={INK} strokeWidth="5" />
      <circle cx="25" cy="42" r="13" fill="none" stroke="#fff" strokeWidth="1.5" opacity="0.6" />

      {/* 연필 (오른손) — 검정 */}
      <g transform="rotate(22 184 68)">
        <rect x="179" y="48" width="10" height="22" rx="1.5" fill={INK} />
        <polygon points="179,48 189,48 184,38" fill={WOOD} />
        <polygon points="181.5,43 186.5,43 184,38" fill="#3a3a3a" />
        <rect x="179" y="70" width="10" height="3" fill="#c9c9c9" />
        <rect x="179" y="73" width="10" height="6" rx="1.5" fill={ERASER} />
      </g>

      {/* 손 (팔 끝, 도구 위) */}
      <circle cx="38" cy="66" r="8" fill={RED} />
      <circle cx="184" cy="68" r="8" fill={RED} />

      {/* 노트 본체 */}
      <rect x="66" y="46" width="88" height="100" rx="16" fill={RED} />
      {/* 우상단 dog-ear */}
      <path d="M140 46 H154 V60 Z" fill="#ffffff" fillOpacity="0.25" />

      {/* 눈 */}
      <circle cx="92" cy="86" r="11" fill="#fff" />
      <circle cx="128" cy="86" r="11" fill="#fff" />
      <circle cx="95" cy="88" r="5" fill={INK} />
      <circle cx="125" cy="88" r="5" fill={INK} />
      <circle cx="93" cy="85.5" r="1.8" fill="#fff" />
      <circle cx="123" cy="85.5" r="1.8" fill="#fff" />

      {/* 입 */}
      <ellipse cx="110" cy="112" rx="4.5" ry="5.5" fill={INK} />

      {/* 배의 ▶ */}
      <polygon points="103,122 103,138 119,130" fill="#fff" />

      {/* 땀방울 */}
      <path d="M146 73 q6 8 6 12 a6 6 0 0 1 -12 0 q0 -4 6 -12 Z" fill={SKY} />
    </svg>
  );
}

// 로그인 화면용 — 얼굴 없는 스폿 일러스트 (노트 + 재생 + 돋보기)
export function LoginIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 200 200" className={className} role="img" aria-hidden="true">
      <circle cx="96" cy="96" r="74" fill="#f7e9c9" />
      <g transform="rotate(-8 100 100)">
        <rect x="58" y="44" width="84" height="104" rx="12" fill="#fff" stroke="#e3ddcd" strokeWidth="3" />
        <path d="M58 56 a12 12 0 0 1 12 -12 H130 a12 12 0 0 1 12 12 V64 H58 Z" fill={RED} />
        <rect x="72" y="118" width="56" height="6" rx="3" fill="#e3ddcd" />
        <rect x="72" y="132" width="38" height="6" rx="3" fill="#e3ddcd" />
        <circle cx="100" cy="92" r="18" fill={RED} />
        <polygon points="94,84 94,100 108,92" fill="#fff" />
      </g>
      <circle cx="138" cy="140" r="22" fill="#fff" stroke={INK} strokeWidth="7" />
      <path d="M155 157 L172 174" stroke={INK} strokeWidth="10" strokeLinecap="round" />
      <path d="M44 70 l3 8 8 3 -8 3 -3 8 -3 -8 -8 -3 8 -3 Z" fill={YELLOW} />
      <circle cx="168" cy="58" r="4" fill={RED} />
    </svg>
  );
}
