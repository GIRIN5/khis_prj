// 보건의료데이터 중개포털 - 화면 틀 (2026-11 개편: 상단 헤더 · 포털형 레이아웃)
import { useEffect, useState } from "react";
import { api } from "./api";
import { go, useRoute } from "./router";
import { CartProvider, useCart } from "./store";
import { Icon, Toasts } from "./components/ui";
import SuggestInput from "./components/Suggest";
import CartPanel from "./prototype/components/CartPanel";
import AiAssistant from "./components/AiAssistant";
import Home from "./pages/Home";
import Search from "./pages/Search";
import DatasetDetail from "./pages/DatasetDetail";
import PaperDetail from "./pages/PaperDetail";
import Cohort from "./prototype/pages/Cohort";
import Design from "./prototype/pages/Design";
import Apply from "./prototype/pages/Apply";
import AdminHome from "./prototype/admin/AdminHome";
import DatasetAdmin from "./prototype/admin/DatasetAdmin";
import OrgAdmin from "./prototype/admin/OrgAdmin";
import AttributeAdmin from "./prototype/admin/AttributeAdmin";
import PaperLinks from "./prototype/admin/PaperLinks";
import Review from "./prototype/admin/Review";
import AiModels from "./prototype/admin/AiModels";
import Templates from "./prototype/admin/Templates";
import Ops from "./prototype/admin/Ops";
import DataMap from "./prototype/pages/DataMap";
import About from "./prototype/pages/About";
import { on, PAGE_FEATURE } from "./features";
import { SoonLink, SoonPage } from "./components/Soon";
import NoticePopup from "./components/NoticePopup";

// [경로, 메뉴 이름, 화면, 넓은 화면]  — 상단 메뉴는 의정원 프로토타입 구성(검색 · 데이터 맵 · 포털 서비스 · 포털 소개)을 따르고,
// 우리만 있는 기능(코호트 · 비교군 · 신청)은 '포털 서비스' 아래에 둠 (11/19)
const SERVICES_MENU = [
  ["/cohort", "코호트 탐색", Cohort, false, "대상자 조건으로 의료기관별 규모 확인"],
  ["/design", "비교군·대조군", Design, false, "연구 설계와 비교군 규모 확인"],
  ["/apply", "활용 신청·문서 작성", Apply, false, "신청서·연구계획서 작성과 제출"],
];
const RESEARCHER = [
  ["/search", "검색", Search],
  ["/datamap", "데이터 맵", DataMap],
  ...SERVICES_MENU,
  ["/about", "포털 소개", About],
];
const ADMIN = [
  ["/admin", "처리할 일", AdminHome],
  ["/admin/datasets", "데이터셋 관리", DatasetAdmin, true],
  ["/admin/orgs", "기관 관리", OrgAdmin, true],
  ["/admin/attributes", "표준 항목 관리", AttributeAdmin, true],
  ["/admin/papers", "논문 연결 검수", PaperLinks, true],
  ["/admin/review", "신청·심의 관리", Review],
  ["/admin/ai", "AI 모델 관리", AiModels],
  ["/admin/templates", "서식 관리", Templates],
  ["/admin/ops", "운영 현황", Ops],
];
const OTHER = [["/home", "홈", Home], ["/dataset", "데이터셋 상세", DatasetDetail], ["/paper", "논문 상세", PaperDetail]];

function pick(list, path) {
  return list.filter(([p]) => path === p || path.startsWith(p + "/")).sort((a, b) => b[0].length - a[0].length)[0];
}

// 로고: 데이터 층 + 기린 (11/25 확정)
function LogoMark() {
  return (
    <svg viewBox="6 6.3 36 36" aria-hidden="true">
      <path d="M23.4 9.5 a1.9 1.9 0 0 1 3.8 0 V11.8 a0.9 0.9 0 0 1 -0.9 0.9 H24.3 a0.9 0.9 0 0 1 -0.9 -0.9 Z" fill="#13161C" />
      <rect x="27.9" y="11.1" width="7.6" height="4.6" rx="2.3" fill="#A7ABB2" transform="rotate(-20 31.7 13.4)" />
      <rect x="12" y="13.5" width="15.9" height="6.5" rx="3.25" fill="#0F73E9" />
      <rect x="20" y="21.4" width="9.4" height="4.8" rx="2.4" fill="#13161C" />
      <rect x="21.6" y="27.4" width="9.9" height="4.8" rx="2.4" fill="#9A9DA3" />
      <rect x="23.2" y="33.3" width="11" height="7.6" rx="2.4" fill="#B4B7BC" transform="translate(29 37) skewX(12) translate(-29 -37)" />
    </svg>
  );
}

function Logo() {
  return (
    <a className="logo-wrap" href="#/home">
      <span className="logo-mark"><LogoMark /></span>
      <span><div className="logo-t">보건의료데이터 중개 포털</div><div className="logo-s">HEALTH DATA BROKERAGE PORTAL</div></span>
    </a>
  );
}

/** 상단 메뉴: 검색 · 데이터 맵 · 포털 서비스(펼침) · 포털 소개 */
function TopNav({ cur, admin }) {
  const [open, setOpen] = useState(false);
  const is = (p) => !admin && cur[0] === p;
  const svcOn = !admin && SERVICES_MENU.some(([p]) => p === cur[0]);
  return (
    <nav className="gnav">
      <a href="#/search" className={is("/search") || (!admin && (cur[0] === "/dataset" || cur[0] === "/paper")) ? "on" : ""}>검색</a>
      <SoonLink off={!on("datamap")} href="#/datamap" className={is("/datamap") ? "on" : ""}>데이터 맵</SoonLink>
      <div className="gnav-dd" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
        <a className={svcOn ? "on" : ""} onClick={() => setOpen(!open)}>포털 서비스 <span className="caret">▾</span></a>
        {open && (
          <div className="gnav-menu" onClick={() => setOpen(false)}>
            {SERVICES_MENU.map(([p, label, , , d]) => (
              <SoonLink key={p} off={!on(PAGE_FEATURE[p])} href={`#${p}`}><b>{label}</b><span>{d}</span></SoonLink>
            ))}
          </div>
        )}
      </div>
      <SoonLink off={!on("about")} href="#/about" className={is("/about") ? "on" : ""}>포털 소개</SoonLink>
    </nav>
  );
}

/** 머리글 통합검색 — 12/23: 데이터셋 검색 대신 대화형 AI 검색으로 (AI 검색이 꺼진 환경에서는 예전처럼 데이터셋 검색) */
function QuickSearch() {
  const [q, setQ] = useState("");
  const ai = on("ai_search");
  const send = (t) => { const x = t.trim(); go(`/search?tab=${ai ? "ai" : "dataset"}${x ? `&q=${encodeURIComponent(x)}` : ""}`); setQ(""); };
  return (
    <form className="qsearch" onSubmit={(e) => { e.preventDefault(); send(q); }}>
      <SuggestInput value={q} onChange={setQ} onPick={send} placeholder="통합검색" enabled={!ai} />
      <button type="submit" aria-label="검색"><Icon n="search" /></button>
    </form>
  );
}

function Footer() {
  return (
    <footer className="footer no-print"><div className="footer-in">
      <div className="f-brand">
        <b>보건의료데이터 중개 포털</b>
        <div>HealthDCAT-KR 표준 메타데이터로 흩어진 보건의료데이터를 찾고, 연구 근거와 신청까지 잇는 포털{on("admin") ? " (프로토타입)" : ""}</div>
      </div>
      <div className="f-cols">
        <div><div className="h">서비스</div><a href="#/search">데이터셋 검색</a><SoonLink off={!on("research")} href="#/search?tab=research">연구정보</SoonLink>
          <SoonLink off={!on("cohort")} href="#/cohort">코호트 탐색</SoonLink><SoonLink off={!on("apply")} href="#/apply">활용 신청</SoonLink></div>
        <div><div className="h">정보</div><SoonLink off={!on("about")} href="#/about">포털 소개</SoonLink><SoonLink off={!on("about")} href="#/about?s=howto">이용 절차</SoonLink>
          <SoonLink off={!on("datamap")} href="#/datamap">데이터 맵</SoonLink></div>
        <div><div className="h">연계 플랫폼</div>
          <a href="https://k-cure.mohw.go.kr/" target="_blank" rel="noreferrer">K-CURE</a>
          <a href="https://hcdl.mohw.go.kr/" target="_blank" rel="noreferrer">보건의료 빅데이터 플랫폼</a>
          <a href="https://pubmed.ncbi.nlm.nih.gov/" target="_blank" rel="noreferrer">PubMed</a>
          <a href="https://www.kci.go.kr/" target="_blank" rel="noreferrer">KCI</a></div>
      </div>
    </div></footer>
  );
}

function Shell() {
  const route = useRoute();
  const { cart } = useCart();
  const [cartOpen, setCartOpen] = useState(false);
  const [ai, setAi] = useState(null);
  const admin = route.path.startsWith("/admin");
  const cur = (admin ? pick(ADMIN, route.path) : pick([...RESEARCHER, ...OTHER], route.path)) || OTHER[0];
  const [curPath, curLabel, Page0, wide] = cur;
  const pageFeature = PAGE_FEATURE[curPath] || (admin ? "admin" : null);
  const Page = on(pageFeature) ? Page0 : () => <SoonPage title={curLabel} />;

  useEffect(() => { if (!location.hash || location.hash === "#/") go("/home"); }, []);
  useEffect(() => {
    if (!on("admin")) return undefined;      // AI 연결 상태 표시는 관리자 기능이 켜졌을 때만 (운영 화면에서 모델 정보 숨김)
    const load = () => api("/api/ai/status", { quiet: true }).then(setAi).catch(() => setAi({ down: true }));
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, []);
  const w = ai?.["doc-writer"];
  const aiTone = !ai ? "" : ai.down ? "bad" : !w?.endpoint_id ? "bad" : ai?.last_call?.ok === false ? "warn" : "ok";
  const aiText = !ai ? "AI 확인 중" : ai.down ? "백엔드 연결 안 됨" : !w?.endpoint_id ? "AI 키 없음" : w.model_name.split("/").pop();
  const cartCnt = cart.datasets.length + (cart.cohortQueryId ? 1 : 0);
  const full = ["/home", "/search", "/dataset", "/paper", "/datamap", "/about"].some((p) => route.path === p || route.path.startsWith(p + "/"));

  return (
    <div className="app">
      <div className="sheet">
      <header className="hdr no-print">
        <div className="hdr-in">
          <Logo />
          {!admin ? <TopNav cur={cur} admin={admin} /> : <nav className="gnav"><a className="on">관리자</a></nav>}
          <div className="hdr-right">
            {!admin && <QuickSearch />}
            {on("admin") && admin && <span className="ai-pill"   /* 12/15: 일반 화면 머리글에서는 숨김, 관리자 화면에서만 */ title={`AI 상태: ${aiText}${w?.endpoint_id ? ` (업무모델 ${w.model_nm} → 연결 ${w.endpoint_id})` : ""}`}>
              <span className={`dot ${aiTone}`} />AI
            </span>}
            {!admin && on("apply") && (
              <button className="btn sm cart-btn" onClick={() => setCartOpen(true)}>
                <Icon n="cart" />담은 데이터{cartCnt > 0 && <span className="n">{cartCnt}</span>}
              </button>
            )}
            {on("admin") && <button className={`btn sm ${admin ? "primary" : "navy"}`} onClick={() => go(admin ? "/home" : "/admin")}>
              <Icon n={admin ? "home" : "gear"} />{admin ? "연구자 화면" : "관리자"}
            </button>}
          </div>
        </div>
        {admin && (
          <div className="subnav"><div className="subnav-in">
            <span className="tag">관리자</span>
            {ADMIN.map(([p, label]) => <a key={p} href={`#${p}`} className={cur[0] === p ? "on" : ""}>{label}</a>)}
          </div></div>
        )}
      </header>
      {full ? <Page route={route} /> : <main className={`content ${wide ? "wide" : ""}`}><Page route={route} /></main>}
      <Footer />
      </div>
      {/* 대화형 AI 검색 화면에서는 같은 기능이 화면 자체라 떠 있는 도우미 버튼을 숨김 (입력창과 겹침, 11/26) */}
      {!admin && on("ai_search") && !(route.path === "/search" && route.query.tab === "ai") && <AiAssistant />}
      {cartOpen && <CartPanel onClose={() => setCartOpen(false)} />}
      {!admin && route.path === "/home" && <NoticePopup />}   {/* 공지 팝업은 홈(SCR-01)에서만 (12/10) */}
      <Toasts />
    </div>
  );
}

export default function App() {
  return <CartProvider><Shell /></CartProvider>;
}
