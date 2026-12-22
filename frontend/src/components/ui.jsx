// 공통 UI 부품
import { useEffect, useState } from "react";

/* ---------------- 아이콘 (외부 라이브러리 없이 SVG) */
const P = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm9 16-4.3-4.3",
  users: "M16 19v-1.5A3.5 3.5 0 0 0 12.5 14h-5A3.5 3.5 0 0 0 4 17.5V19M10 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm10 8v-1.5a3.5 3.5 0 0 0-2.5-3.35M15 5.2a3 3 0 0 1 0 5.6",
  flask: "M9 3h6M10 3v6l-5.5 9.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3M7.5 15h9",
  doc: "M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zm7 0v5h5M9 13h6M9 17h6",
  server: "M4 5h16v5H4zM4 14h16v5H4zM8 7.5h.01M8 16.5h.01",
  inbox: "M4 13h4l2 3h4l2-3h4M5 5h14l1 8v6H4v-6z",
  shield: "M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z",
  cpu: "M8 8h8v8H8zM5 9h3M5 15h3M16 9h3M16 15h3M9 5v3M15 5v3M9 16v3M15 16v3",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c2.5 2.5 3.5 5.5 3.5 9s-1 6.5-3.5 9c-2.5-2.5-3.5-5.5-3.5-9s1-6.5 3.5-9z",
  layout: "M4 4h16v16H4zM4 9h16M9 9v11",
  activity: "M3 12h4l3 7 4-14 3 7h4",
  cart: "M3 4h2l2.4 11.2a1 1 0 0 0 1 .8h8.9a1 1 0 0 0 1-.8L20 8H6.2M9 20h.01M17 20h.01",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z",
  check: "M5 12.5 10 17l9-10",
  alert: "M12 8v5M12 16.5h.01M10.3 3.9 2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  x: "M6 6l12 12M18 6 6 18",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8h.01",
  plus: "M12 5v14M5 12h14",
  arrow: "M5 12h14M13 6l6 6-6 6",
  back: "M19 12H5M11 18l-6-6 6-6",
  refresh: "M20 11a8 8 0 0 0-14.9-3.9L4 9M4 4v5h5M4 13a8 8 0 0 0 14.9 3.9L20 15M20 20v-5h-5",
  print: "M7 9V3h10v6M7 17H5a1 1 0 0 1-1-1v-5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v5a1 1 0 0 1-1 1h-2M7 14h10v7H7z",
  table: "M4 5h16v14H4zM4 10h16M4 15h16M10 5v14",
  link: "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
  save: "M5 4h11l3 3v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1zM8 4v5h7M8 20v-6h8v6",
  send: "M4 12 20 4l-6 16-3-7z",
  edit: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
  hub: "M12 3 3 8v2h18V8zM5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18",
  ext: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  db: "M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  book: "M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11",
  chat: "M4 5h16v11H9l-5 4zM8 10h.01M12 10h.01M16 10h.01",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  history: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 8v4l3 2",
  tag: "M3 12V4h8l10 10-8 8zM7.5 7.5h.01",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
};
export function Icon({ n, className = "ic", ...rest }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" {...rest}><path d={P[n] || P.info} /></svg>
  );
}

/* ---------------- 배지: 상태 문자열 → 색 */
const TONE = {
  정상: "ok", 성공: "ok", 게시: "ok", 자동승인: "ok", 승인: "ok", 운영: "ok", 사용: "ok", DONE: "ok", 완료: "ok", 제공완료: "ok",
  응답없음: "bad", 반려: "bad", 실패: "bad", 오류: "bad", ERROR: "bad", 중지: "bad",
  미접속: "warn", 검수대기: "warn", 보완요청: "warn", 개발: "warn", PENDING: "warn", 진행중: "warn",
  작성중: "primary", 접수: "primary", 서류검토: "info", DRB심의: "info", SENT: "info", 계획: "", 수동등록: "",
  임상: "info", 공공: "ok", 논문: "info", AI: "ai", 적용: "ok", 종료: "", 작성: "primary", 검증: "warn", 미검수: "", 확인: "ok", 제외: "bad", 보류: "warn",
  포털신청: "primary", 링크연결: "link",
};
export function Badge({ t, tone, children, title }) {
  return <span className={`badge ${tone ?? TONE[t] ?? ""}`} title={title}>{children ?? t}</span>;
}
export const AiBadge = ({ children = "AI" }) => <span className="badge ai"><Icon n="sparkle" className="ic" style={{ width: 12, height: 12 }} />{children}</span>;
export const Chip = ({ children }) => <span className="chip">{children}</span>;
export const Empty = ({ title, children }) => <div className="empty">{title && <div className="big">{title}</div>}{children}</div>;
// 번호형 페이지 (12/10) — 10쪽씩 묶어 보여 줌: « ‹ 1 2 … 10 › ». 쪽이 1개뿐이면 그리지 않음. page는 1부터
export function Pager({ page, total, size = 10, onGo }) {
  const last = Math.max(1, Math.ceil((total || 0) / size));
  if (last <= 1) return null;
  const from = Math.floor((page - 1) / 10) * 10 + 1;
  const to = Math.min(last, from + 9);
  const nums = [];
  for (let n = from; n <= to; n += 1) nums.push(n);
  const b = (label, n, aria, dis) => <button type="button" className="pg-btn" aria-label={aria} disabled={dis} onClick={() => onGo(n)}>{label}</button>;
  return (
    <nav className="pager" aria-label="페이지">
      {b("«", 1, "처음", page === 1)}{b("‹", Math.max(1, from - 1), "이전 10쪽", from === 1)}
      {nums.map((n) => <button key={n} type="button" className={`pg-btn${n === page ? " on" : ""}`} aria-current={n === page ? "page" : undefined} onClick={() => onGo(n)}>{n}</button>)}
      {b("›", Math.min(last, to + 1), "다음 10쪽", to === last)}{b("»", last, "끝", page === last)}
    </nav>
  );
}

export const Spinner = ({ ai }) => <span className={`spinner ${ai ? "ai" : ""}`} />;

export function Btn({ kind = "", size = "", icon, children, className = "", ...rest }) {
  return (
    <button className={`btn ${kind} ${size} ${className}`} {...rest}>
      {icon && <Icon n={icon} />}{children}
    </button>
  );
}

/** 외부 주소는 http(s)로 시작할 때만 링크로 씀 — javascript: 같은 주소 차단 (시큐어코딩 12/22) */
export const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : undefined);

/** 수집 자료의 원본 페이지를 새 창으로 엶 (목록 행 클릭과 겹치지 않게 전파 차단) */
export function SourceBtn({ url, label = "원본" }) {
  const href = safeUrl(url);
  if (!href) return null;
  return (
    <a className="btn sm src-btn" href={href} target="_blank" rel="noreferrer" title={href} onClick={(e) => e.stopPropagation()}>
      <Icon n="link" />{label}
    </a>
  );
}

export function PageHead({ title, desc, children }) {
  return (
    <div className="page-head">
      <div><h2>{title}</h2>{desc && <div className="desc">{desc}</div>}</div>
      {children && <div className="actions">{children}</div>}
    </div>
  );
}

export function Card({ title, sub, right, children, className = "" }) {
  return (
    <div className={`card ${className}`}>
      {(title || right) && <h3>{title}{sub && <span className="card-sub">{sub}</span>}{right && <><span className="spacer" />{right}</>}</h3>}
      {children}
    </div>
  );
}

export function Stat({ k, v, unit, sub }) {
  return <div className="stat"><div className="k">{k}</div><div className="v">{v}{unit && <small>{unit}</small>}</div>{sub && <div className="muted">{sub}</div>}</div>;
}

const CHECK_IC = { error: "alert", warn: "alert", blank: "edit", ok: "check", info: "info" };
export function Checks({ items }) {
  if (!items?.length) return null;
  return (
    <ul className="checks">
      {items.map((w, i) => <li key={i} className={w.level}><Icon n={CHECK_IC[w.level] || "info"} />{w.msg}</li>)}
    </ul>
  );
}

export function Stepper({ steps, cur, onPick }) {
  return (
    <div className="stepper">
      {steps.map((s, i) => (
        <div key={s.key} className={`st ${i === cur ? "on" : ""} ${s.done ? "done" : ""}`} onClick={() => onPick?.(i)}>
          <span className="n">{s.done && i !== cur ? "✓" : i + 1}</span>
          <div><div className="l">{s.label}</div>{s.desc && <div className="d">{s.desc}</div>}</div>
        </div>
      ))}
    </div>
  );
}

export function Tabs({ tabs, cur, onPick }) {
  return (
    <div className="tabs">
      {tabs.map(([k, label, cnt]) => (
        <button key={k} className={cur === k ? "on" : ""} onClick={() => onPick(k)}>
          {label}{cnt != null && <span className="cnt">{cnt}</span>}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, children, wide }) {
  return <label className={`field ${wide ? "wide" : ""}`}><span>{label}</span>{children}</label>;
}

export function Bars({ data, fmt = (v) => (v == null ? "<10" : Number(v).toLocaleString()) }) {
  const vals = Object.values(data || {}).filter((v) => v != null);
  const max = Math.max(1, ...vals);
  return Object.entries(data || {}).map(([k, v]) => (
    <div className="bar" key={k}>
      <span>{k}</span>
      <span className="track"><span className="fill" style={{ display: "block", width: `${v == null ? 2 : (v / max) * 100}%` }} /></span>
      <span className="v">{fmt(v)}</span>
    </div>
  ));
}

export function Overlay({ onClose, center, children }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return <div className={`overlay ${center ? "center" : ""}`} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>{children}</div>;
}

/* ---------------- 고정 블록 (AI가 쓰지 않고 데이터에서 만든 표) */
export function FixedBlock({ b }) {
  if (!b) return null;
  if (b.type === "notice") return <div className="fixed-block notice"><Icon n="info" className="ic" style={{ width: 14, height: 14, verticalAlign: -2 }} /> {b.text}</div>;
  return (
    <div className="fixed-block">
      <div className="cap"><Icon n="table" className="ic" style={{ width: 14, height: 14 }} /><b>{b.caption}</b><span className="spacer" /><Badge tone="info">데이터 자동표 · AI 미작성</Badge></div>
      <div className="table-wrap">
        <table>
          <thead><tr>{b.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{b.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{j === 0 ? <b>{c}</b> : c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </div>
  );
}

/* ---------------- 토스트 */
let push = null;
export function toast(msg, kind = "") { push?.({ id: Math.random(), msg, kind }); }
export function Toasts() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    push = (t) => {
      setItems((x) => [...x.slice(-3), t]);
      setTimeout(() => setItems((x) => x.filter((y) => y.id !== t.id)), t.kind === "error" ? 9000 : 3500);
    };
    return () => { push = null; };
  }, []);
  return (
    <div className="toasts">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`}>{t.msg}<button onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}>✕</button></div>
      ))}
    </div>
  );
}
