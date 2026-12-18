// 홈 - 의정원 프로토타입 구성: 히어로(통합 검색 + 연계 서비스) · 현황 · 리소스 탐색 (11/19 개편 · 11/26 참여 기관 띠·연구자 수 제외)
import { useEffect, useState } from "react";
import { api, day } from "../api";
import { go } from "../router";
import { Badge, Icon } from "../components/ui";
import { fmtN } from "../components/Catalog";
import SuggestInput from "../components/Suggest";
import { on, SOON, TAB_FEATURE } from "../features";

export const TABS = [
  ["ai", "대화형 AI 검색", "예: 간암 환자 임상 데이터 찾아줘 (자연어로 물어보세요)"],
  ["dataset", "데이터셋", "데이터명·기관·키워드 (예: 대장암 국립암센터)"],
  ["element", "항목 검색", "항목(컬럼) 이름 (예: 병원코드, 음주, 병기)"],
  ["cohort", "코호트", "대상자 조건 (예: 50세 이상 당뇨 환자)"],
  ["research", "연구정보", "논문 주제나 연구자 이름 (예: 국민건강영양조사 비만, 홍길동)"],
];
const HOT = ["국민건강영양조사", "건강보험공단", "국립암센터", "사망원인", "건강검진", "대장암", "결핵"];
export const SERVICES = [
  ["K-CURE", "암 공공·임상 라이브러리", "https://k-cure.mohw.go.kr/", "db"],
  ["의료데이터 중심병원", "병원 임상데이터 연구 활용", "https://k-cure.mohw.go.kr/portal/pfm/kif/dat/viewPfmKifDat.do", "hub"],
  ["보건의료 빅데이터 통합 플랫폼", "공공기관 데이터 결합·분석", "https://hcdl.mohw.go.kr/", "activity"],
];

export function searchGo(tab, q) {
  const t = (q || "").trim();
  if (tab === "cohort") return go(`/cohort${t ? `?q=${encodeURIComponent(t)}` : ""}`);
  go(`/search?tab=${tab}&q=${encodeURIComponent(t)}`);
}

export function SearchBox({ tab, setTab, q, setQ, big = true }) {
  const cur = TABS.find((t) => t[0] === tab) || TABS[0];
  return (
    <div className={big ? "sbox" : ""}>
      <div className="stabs">
        {TABS.map(([k, label]) => on(TAB_FEATURE[k]) ? (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{k === "ai" && <Icon n="sparkle" style={{ width: 14, height: 14 }} />}{label}</button>
        ) : (
          <button key={k} type="button" className="soon" title={SOON} disabled>{label}<em className="soon-tag">준비 중</em></button>
        ))}
      </div>
      <form className="sinput" onSubmit={(e) => { e.preventDefault(); searchGo(tab, q); }}>
        <SuggestInput value={q} onChange={setQ} onPick={(t) => searchGo(tab, t)} placeholder={cur[2]} enabled={tab === "dataset"} />
        <button className="go" type="submit" aria-label="검색"><Icon n="search" />{!big && "검색"}</button>
      </form>
    </div>
  );
}

export const filterLink = (k, v) => `/search?tab=dataset&${k}=${encodeURIComponent(v)}`;

export default function Home() {
  const [tab, setTab] = useState(on("ai_search") ? "ai" : "dataset");
  const [q, setQ] = useState("");
  const [s, setS] = useState(null);
  const [tp, setTp] = useState(null);
  const [apps, setApps] = useState([]);
  useEffect(() => {
    // 검색 API v1: API-05 등록 규모 · API-03 주제 바로가기(구분·주제) (11/26 '연구에 많이 쓰인 데이터셋'·참여 기관 띠 제외)
    api("/api/web/stats/summary", { quiet: true }).then(setS).catch(() => {});
    api("/api/web/topics", { quiet: true }).then(setTp).catch(() => {});
    if (on("apply")) api("/api/research/applications", { quiet: true }).then((a) => setApps((a || []).filter((x) => x.title))).catch(() => {});
  }, []);
  const grp = (k) => tp?.groups?.find((g) => g.key === k)?.items || [];
  const cnt = (k, v) => grp(k).find((x) => x.value === v)?.count;
  const dsc = (k, v) => grp(k).find((x) => x.value === v)?.desc || "";   // 12/17: 카드 설명은 API(코드표 설명)에서
  const topics = grp("health_theme").slice(0, 4).map((x) => [x.value, x.count, x.desc || ""]);   // 12/15: 13개 주제 → 보건 주제
  const RES = [
    ["search", "전체 데이터셋", tp?.total_desc || "", s?.datasets, "건", "/search?tab=dataset"],
    // 12/15: 전체 · 임상 · 공공 · R&D + 보건 주제 건수 상위 4 (참여 공급 기관 카드 뺌)
    ["hub", "임상데이터셋", dsc("category", "임상"), cnt("category", "임상"), "건", filterLink("category", "임상")],
    ["activity", "공공데이터셋", dsc("category", "공공"), cnt("category", "공공"), "건", filterLink("category", "공공")],
    ["flask", "R&D 데이터셋", dsc("category", "R&D"),   // 12/16: 설명 뺌 → 12/17 코드표 설명(지금 비어 있음)
     cnt("category", "R&D"), "건", filterLink("category", "R&D")],
    ...topics.map(([t, n, d], i) => [["db", "users", "doc", "globe"][i], t, d, n, "건", filterLink("health_theme", t)]),
  ];
  return (
    <>
      <section className="hero-band">
        <div className="hero-in hero-2col">
          <div className="hero-main">
            <span className="hero-pill">HealthDCAT-KR 표준 메타데이터 기반 보건의료데이터 중개</span>
            <h1 className="hero-h">보건의료데이터를 <em>쉽게 찾고, 근거 있게</em><br />연구까지 이어가세요</h1>
            <p className="hero-p">표준 메타데이터로 데이터를 찾고, 그 데이터로 나온 논문과 연구자를 확인한 뒤, 신청과 연구계획서 작성까지 한 곳에서 합니다.</p>
            <SearchBox tab={tab} setTab={setTab} q={q} setQ={setQ} />
            {/* 주제어로 찾기 (12/1, 12/9 이름 바꿈 · 건수 표시 안 함) — 추천 검색어(인기 검색어 API P1 보류) 자리에 API-03 주제 바로가기. 누르면 주제 필터가 걸린 결과 */}
            {/* 12/15 일단 숨김
            {grp("health_theme").length > 0 && <div className="hot"><b>주제어로 찾기</b>{grp("health_theme").filter((x) => x.count > 0).map((x) => (
              <a key={x.value} onClick={() => go(filterLink("health_theme", x.value))}>{x.value}</a>))}</div>}
            */}
          </div>
          <aside className="hero-side">
            <div className="hs-h"><b>연계 서비스</b><span>외부 사이트</span></div>
            <div className="muted small">함께 이용하는 국가 보건의료데이터 플랫폼</div>
            {SERVICES.map(([t, d, u, ic]) => (
              <a key={t} className="hs-item" href={u} target="_blank" rel="noreferrer">
                <span className="ic-b"><Icon n={ic} /></span><span><div className="t">{t}</div><div className="d">{d}</div></span><span className="arr">↗</span>
              </a>
            ))}
          </aside>
        </div>
      </section>
      <div className="content">
        {/* 현황 카드도 누르면 해당 목록으로 (11/24) — 꺼진 기능으로 가는 카드는 '준비 중' */}
        <div className="kpis k3">
          {[
            ["db", "등록 데이터셋", fmtN(s?.datasets), "건", "", "/search?tab=dataset", "search"],
            ["hub", "참여 공급 기관", fmtN(s?.organizations), "곳", "데이터를 공급하는 의료기관·공공기관", on("datamap") ? "/datamap" : "/search?tab=dataset", "search"],
            ["book", "데이터 활용 논문", fmtN(s?.papers), "편", "PubMed·KCI 논문 중 해당 포털 등록 데이터셋을 활용한 논문", "/search?tab=research", "search"],   // 12/15: 상세 '이 데이터셋으로 연구된 논문'과 같은 기준(자동 분류 포함)
          ].map(([ic, k, v, u, sub, link, f]) => (
            <a key={k} className={`kpi kpi-link ${on(f) ? "" : "soon"}`} title={on(f) ? undefined : SOON} onClick={() => on(f) && go(link)}>
              <span className="kic"><Icon n={ic} /></span>
              <div><div className="k">{k}{!on(f) && <em className="soon-tag">준비 중</em>}</div><div className="v">{v}<small>{u}</small></div><div className="s">{sub}</div></div>
            </a>))}
        </div>

        <div className="sec-title"><h2>분류별 <strong>리소스 탐색</strong></h2><span className="d">실제 등록된 데이터를 분류별로 둘러봅니다</span><a className="more" onClick={() => go("/search?tab=dataset")}>전체 검색 ↗</a></div>
        <div className="res-grid">
          {RES.map(([ic, t, d, n, u, link]) => (
            <a key={t} className={`res-card ${link === "/datamap" && !on("datamap") ? "soon" : ""}`} title={link === "/datamap" && !on("datamap") ? SOON : undefined}
              onClick={() => (link === "/datamap" && !on("datamap") ? null : go(link))}>
              <span className="ic-b"><Icon n={ic} /></span>
              <div className="t">{t}</div><div className="d">{d}</div>
              <div className="n">{fmtN(n)}<small>{u}</small></div>
            </a>
          ))}
        </div>

        {apps.length > 0 && (
          <>
            <div className="sec-title"><h2>내 <strong>활용 신청</strong></h2><a className="more" onClick={() => go("/apply")}>전체 →</a></div>
            <div className="card">
              <table><tbody>{apps.slice(0, 5).map((a) => (
                <tr key={a.appl_id} style={{ cursor: "pointer" }} onClick={() => go(`/apply/${a.appl_id}`)}>
                  <td style={{ width: 90 }}><Badge t={a.status} /></td><td><b>{a.title}</b></td>
                  <td className="muted">데이터셋 {a.ds_cnt}개</td><td className="muted nowrap">{day(a.updated_at)}</td></tr>))}
              </tbody></table>
            </div>
          </>
        )}
      </div>
    </>
  );
}
