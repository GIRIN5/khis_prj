// 떠 있는 'AI 검색 도우미' - 시스템이 고른 데이터셋·논문만 근거로 답함 (대화형 AI 검색과 같은 규칙)
import { useRef, useState } from "react";
import { askStream } from "../api";
import { go } from "../router";
import { Icon, Spinner } from "./ui";
import { Linkified, openPaperUrl } from "./Catalog";

export default function AiAssistant() {
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState([{ who: "ai", text: "안녕하세요. 찾는 데이터나 연구 주제를 물어보세요.\n예: 간암 임상 데이터 알려줘 / 대장암 관련 논문" }]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const box = useRef(null);
  const send = () => {
    const t = q.trim();
    if (!t || busy) return;
    setQ(""); setBusy(true);
    setMsgs((m) => [...m, { who: "me", text: t }, { who: "ai", text: "", live: true }]);   // 마지막 말풍선에 답변이 한 글자씩 이어 붙음 (11/26)
    const upd = (f) => setMsgs((m) => m.map((x, i) => (i === m.length - 1 ? f(x) : x)));
    const scroll = () => setTimeout(() => box.current?.scrollTo(0, 1e6), 20);
    askStream(t, {
      meta: (r) => { upd((x) => ({ ...x, r })); scroll(); },
      delta: (d) => { upd((x) => ({ ...x, text: x.text + d })); scroll(); },
      done: () => { upd((x) => ({ ...x, live: false })); setBusy(false); scroll(); },
      error: (e) => { upd((x) => ({ ...x, live: false, text: x.text || (x.r ? "지금은 AI 답변을 만들 수 없어, 관련 데이터셋을 먼저 보여 드립니다." : e) })); setBusy(false); scroll(); },
    });
  };
  return (
    <>
      <button className="fab" title="AI 검색 도우미" onClick={() => setOpen((o) => !o)}><Icon n={open ? "x" : "chat"} /></button>
      {open && (
        <div className="chatbox">
          <div className="ch"><Icon n="sparkle" />AI 검색 도우미<span className="spacer" />
            <span style={{ fontSize: 11, fontWeight: 500, opacity: .85 }}>포털 데이터·논문만 근거로 답합니다</span></div>
          <div className="cb" ref={box}>
            {msgs.map((m, i) => (
              <div key={i} className={`msg ${m.who === "me" ? "me" : ""}`}>
                {m.r ? <Linkified text={m.text} datasets={m.r.datasets} papers={[...m.r.linked_papers, ...m.r.papers]} onPaper={(id) => openPaperUrl(id)} /> : m.text}
                {m.live && (m.text ? <span className="type-caret" /> : <><Spinner ai /> 찾는 중…</>)}
                {m.r?.datasets?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    {m.r.datasets.slice(0, 4).map((d) => (
                      <div key={d.dataset_id}><a onClick={() => go(`/dataset/${d.dataset_id}`)}>▸ {d.title} · {d.org_name}</a></div>
                    ))}
                    <a className="muted" onClick={() => go(`/search?tab=ai&q=${encodeURIComponent(m.r.terms)}`)}>전체 결과 보기 →</a>
                  </div>
                )}
              </div>
            ))}
          </div>
          <div className="ci">
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && send()} placeholder="질문을 입력하세요" />
            <button className="btn primary sm" onClick={send} disabled={busy}><Icon n="send" /></button>
          </div>
        </div>
      )}
    </>
  );
}
