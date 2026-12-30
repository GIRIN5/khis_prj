// 검색어 자동완성 입력창 — API-04 /api/web/search/suggest (1차 오픈 설명서 5쪽, 11/24)
// 12/23: 건수 표시 뺌 · 검색을 실행하면(엔터 · 돋보기) 추천 창을 닫음 — 늦게 도착한 추천 결과로 다시 열리지도 않음
// 12/30: 종류(키워드 · 기관 · 데이터명) 표시 뺌 — 무엇을 골라도 그 글자로 검색하는 동작이 같음 · 목록 모양 정리
// 글자를 칠 때마다(0.15초 쉬면) 후보를 받아 아래에 보여 줌. ↑↓ 로 고르고 Enter, Esc 로 닫기. 고르면 onPick(글자)
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "./ui";

/** 친 글자는 보통 굵기, 이어지는 나머지는 굵게 (12/30) */
function Mark({ text, q }) {
  const k = q.trim();
  const i = k ? text.toLowerCase().indexOf(k.toLowerCase()) : -1;
  if (i < 0) return <b>{text}</b>;
  return <>{i > 0 && <b>{text.slice(0, i)}</b>}{text.slice(i, i + k.length)}{i + k.length < text.length && <b>{text.slice(i + k.length)}</b>}</>;
}

export default function SuggestInput({ value, onChange, onPick, placeholder, enabled = true, className }) {
  const [items, setItems] = useState([]);
  const [open, setOpen] = useState(false);
  const [cur, setCur] = useState(-1);
  const seq = useRef(0);
  const box = useRef(null);
  const word = value.replace(/[ㄱ-ㅎㅏ-ㅣ]+$/, "").trim();   // 한글을 치는 중간의 낱자(간ㄴ)는 떼고 찾음 — 목록이 깜빡이지 않게
  const close = () => { seq.current++; setOpen(false); setItems([]); setCur(-1); };
  useEffect(() => {
    if (!enabled || !word) { setItems([]); return undefined; }
    const my = ++seq.current;
    const t = setTimeout(() => {
      api(`/api/web/search/suggest?q=${encodeURIComponent(word)}&limit=8`, { quiet: true })
        .then((r) => { if (my === seq.current) { setItems(r.items || []); setCur(-1); } })
        .catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [word, enabled]);
  useEffect(() => {                                     // 이 입력창이 든 검색 폼이 제출되면 닫기
    const f = box.current?.closest("form");
    f?.addEventListener("submit", close);
    return () => f?.removeEventListener("submit", close);
  }, []);
  const pick = (it) => { close(); onChange(it.text); onPick?.(it.text); };
  const key = (e) => {
    if (!open || !items.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setCur((c) => (c + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setCur((c) => (c <= 0 ? items.length - 1 : c - 1)); }
    else if (e.key === "Enter" && cur >= 0) { e.preventDefault(); pick(items[cur]); }
    else if (e.key === "Escape") setOpen(false);
  };
  return (
    <div ref={box} className={`sugg ${className || ""}`}>
      <input value={value} placeholder={placeholder} autoComplete="off"
        onChange={(e) => { onChange(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} onKeyDown={key} />
      {open && enabled && items.length > 0 && (
        <ul className="sugg-list">
          {items.map((it, i) => (
            <li key={`${it.type}-${it.text}`} className={i === cur ? "on" : ""} onMouseDown={(e) => { e.preventDefault(); pick(it); }} onMouseEnter={() => setCur(i)}>
              <Icon n="search" />
              <span className="tx"><Mark text={it.text} q={word} />{it.standard && <em> → {it.standard}</em>}</span>
            </li>))}
        </ul>
      )}
    </div>
  );
}
