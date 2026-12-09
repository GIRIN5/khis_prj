// 공지 팝업 (API-09, 12/9) — 제목 · 내용 · 닫기 · '오늘 하루 창 띄우지 않기'. 공지가 없으면(data null) 띄우지 않음
import { useEffect, useState } from "react";

const today = () => new Date().toLocaleDateString("sv-SE");          // YYYY-MM-DD (내 PC 날짜 기준)
const hideKey = (id) => `hdp.notice.hide.${id}`;

function hiddenToday(id) {
  try { return localStorage.getItem(hideKey(id)) === today(); } catch { return false; }
}

export default function NoticePopup() {
  const [n, setN] = useState(null);
  const [skip, setSkip] = useState(false);
  useEffect(() => {
    fetch("/api/v1/notice").then((r) => r.json()).then((j) => {
      const d = j?.data;
      if (d && !hiddenToday(d.noticeId)) setN(d);
    }).catch(() => {});
  }, []);
  if (!n) return null;
  const close = () => {
    if (skip) { try { localStorage.setItem(hideKey(n.noticeId), today()); } catch { /* 저장 못 해도 닫기만 */ } }
    setN(null);
  };
  return (
    <div className="ntc-dim" role="dialog" aria-modal="true" aria-labelledby="ntc-t">
      <div className="ntc">
        <div className="ntc-t" id="ntc-t">{n.title}</div>
        <div className="ntc-b">{n.content}</div>
        <div className="ntc-f">
          <label><input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} /> 오늘 하루 창 띄우지 않기</label>
          <button type="button" className="btn sm" onClick={close}>닫기</button>
        </div>
      </div>
    </div>
  );
}
