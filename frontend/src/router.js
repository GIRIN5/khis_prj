// 아주 작은 해시 라우터: #/apply/12 → { path: "/apply/12", parts: ["apply","12"] }
// 뒤로 · 앞으로 가기면 그 화면에서 보던 위치로 돌아가고, 새로 이동하면 맨 위에서 시작
import { useEffect, useState } from "react";

const read = () => {
  const h = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = h.split("?");
  return { path, parts: path.split("/").filter(Boolean), query: Object.fromEntries(new URLSearchParams(qs || "")) };
};

const SCROLL = "hdp.scroll";
const scrolls = () => { try { return JSON.parse(sessionStorage.getItem(SCROLL)) || {}; } catch { return {}; } };
let popped = false;
let lastY = 0;
if (typeof window !== "undefined") {
  window.addEventListener("popstate", () => { popped = true; });
  window.addEventListener("scroll", () => { lastY = window.scrollY; }, { passive: true });
}

function restore(y) {
  // 화면 내용이 다 그려질 때까지(최대 3초) 기다렸다가 그 위치로
  const until = Date.now() + 3000;
  const tick = () => {
    if (document.documentElement.scrollHeight - window.innerHeight >= y || Date.now() > until) { window.scrollTo(0, y); return; }
    setTimeout(tick, 60);
  };
  tick();
}

export function useRoute() {
  const [r, setR] = useState(read);
  useEffect(() => {
    const on = (e) => {
      const s = scrolls();
      s[new URL(e.oldURL).hash || "#/"] = lastY;
      try { sessionStorage.setItem(SCROLL, JSON.stringify(s)); } catch { /* 저장 불가 환경 무시 */ }
      const back = popped; popped = false;
      setR(read());
      const y = back ? s[location.hash || "#/"] : 0;
      if (y) restore(y); else window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return r;
}

export const go = (path) => { location.hash = path; };

/** 화면을 떠났다 돌아와도 남는 상태 (브라우저 탭을 닫으면 사라짐) */
export function useKeptState(key, init) {
  const [v, setV] = useState(() => {
    try { const x = sessionStorage.getItem(key); if (x !== null) return JSON.parse(x); } catch { /* 무시 */ }
    return typeof init === "function" ? init() : init;
  });
  useEffect(() => { try { sessionStorage.setItem(key, JSON.stringify(v)); } catch { /* 무시 */ } }, [key, v]);
  return [v, setV];
}
