// 공지 팝업 (API-09, 12/9) — 제목 · 내용 · 닫기 · '오늘 하루 창 띄우지 않기'. 공지가 없으면(data null) 띄우지 않음
// 12/9: 가벼운 창 — 뒤 배경을 어둡게 하지 않고(뒤 화면도 그대로 쓸 수 있음), 제목 줄을 끌어 옮길 수 있음
import { useEffect, useRef, useState } from "react";

const today = () => new Date().toLocaleDateString("sv-SE");          // YYYY-MM-DD (내 PC 날짜 기준)
const hideKey = (id) => `hdp.notice.hide.${id}`;

function hiddenToday(id) {
  try { return localStorage.getItem(hideKey(id)) === today(); } catch { return false; }
}

// 12/10: 한 번 닫으면 같은 브라우저 창(탭)에서는 홈에 다시 와도 띄우지 않음
const closedKey = (id) => `hdp.notice.closed.${id}`;
function closedNow(id) {
  try { return sessionStorage.getItem(closedKey(id)) === "1"; } catch { return false; }
}

export default function NoticePopup() {
  const [n, setN] = useState(null);
  const [skip, setSkip] = useState(false);
  const [pos, setPos] = useState(null);            // 끌어 옮긴 뒤 위치 {x, y} — 처음에는 가운데 위쪽
  const box = useRef(null);
  const drag = useRef(null);

  useEffect(() => {
    fetch("/api/v1/notice").then((r) => r.json()).then((j) => {
      const d = j?.data;
      if (d && !hiddenToday(d.noticeId) && !closedNow(d.noticeId)) setN(d);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    const move = (e) => {
      if (!drag.current) return;
      const w = box.current?.offsetWidth || 0;
      const x = Math.min(Math.max(e.clientX - drag.current.dx, 80 - w), window.innerWidth - 80);   // 창이 화면 밖으로 다 나가지 않게 (80px은 남김)
      const y = Math.min(Math.max(e.clientY - drag.current.dy, 0), window.innerHeight - 40);
      setPos({ x, y });
    };
    const up = () => { drag.current = null; document.body.style.userSelect = ""; };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
  }, []);

  if (!n) return null;
  const start = (e) => {
    if (e.button !== 0) return;
    const r = box.current.getBoundingClientRect();
    drag.current = { dx: e.clientX - r.left, dy: e.clientY - r.top };
    document.body.style.userSelect = "none";
  };
  const close = () => {
    if (skip) { try { localStorage.setItem(hideKey(n.noticeId), today()); } catch { /* 저장 못 해도 닫기만 */ } }
    try { sessionStorage.setItem(closedKey(n.noticeId), "1"); } catch { /* 저장 못 해도 닫기만 */ }
    setN(null);
  };
  return (
    <div ref={box} className={`ntc${pos ? " moved" : ""}`} role="dialog" aria-labelledby="ntc-t"
      style={pos ? { left: pos.x, top: pos.y } : undefined}>
      <div className="ntc-t" id="ntc-t" onPointerDown={start} title="끌어서 옮길 수 있습니다">
        <span><span className="tag">공지</span>{n.title}</span>
        <button type="button" className="ntc-x" aria-label="닫기" onPointerDown={(e) => e.stopPropagation()} onClick={close}>✕</button>
      </div>
      <div className="ntc-b">{n.content}</div>
      <div className="ntc-f">
        <label><input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} /> 오늘 하루 창 띄우지 않기</label>
        <button type="button" className="btn sm" onClick={close}>닫기</button>
      </div>
    </div>
  );
}
