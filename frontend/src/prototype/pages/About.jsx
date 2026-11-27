// 포털 소개 - 메타데이터 · 포털이 하는 일 · 주요 기능 · 이용 절차 · 데이터 출처 (11/19)
import { useEffect, useState } from "react";
import { api } from "../../api";
import { go } from "../../router";
import { Icon } from "../../components/ui";
import { CHANNEL_KO, fmtN } from "../../components/Catalog";

const SECS = [["meta", "메타데이터란?"], ["what", "포털이 하는 일"], ["feat", "주요 기능"], ["howto", "이용 절차"], ["src", "데이터 출처"]];
const FEATS = [
  ["search", "데이터셋 검색", "데이터명·기관·키워드로 찾고 구분·주제·기관·기간으로 거릅니다. 같은 검색어면 언제나 같은 결과가 나옵니다.", "/search?tab=dataset"],
  ["sparkle", "대화형 AI 검색", "자연어로 물으면 시스템이 고른 데이터셋·논문만 근거로 답합니다. 근거 없는 이름은 링크를 달지 않습니다.", "/search?tab=ai"],
  ["book", "연구정보", "PubMed·KCI 논문 중 포털 데이터를 실제로 쓴 논문과 그 연구자를 데이터셋에 연결해 보여 줍니다.", "/search?tab=research"],
  ["table", "항목 검색", "항목정의서가 있는 데이터셋에서 테이블·컬럼·코드값을 찾습니다.", "/search?tab=element"],
  ["users", "코호트 탐색", "대상자 조건으로 협력 병원별 규모를 확인합니다. 병원 밖으로는 숫자만 나옵니다.", "/cohort"],
  ["doc", "활용 신청·문서 작성", "담은 데이터로 신청서와 연구계획서를 쓰고, AI가 근거 자료를 바탕으로 문구를 추천합니다.", "/apply"],
];
const STEPS = [
  ["01", "데이터 찾기", "검색·데이터 맵으로 필요한 데이터셋을 찾고 상세에서 메타데이터와 연구 논문을 확인합니다."],
  ["02", "규모 확인·담기", "코호트 탐색으로 대상자 규모를 보고, 쓸 데이터셋을 담습니다."],
  ["03", "신청·문서 작성", "포털 신청 데이터는 여기서 신청서·연구계획서를 쓰고, 기관 신청 데이터는 제공기관으로 연결합니다."],
  ["04", "심의·활용", "심의(DRB/IRB)를 거쳐 승인되면 제공기관이 정한 방식으로 데이터를 받아 활용합니다."],
];

export default function About({ route }) {
  const [fc, setFc] = useState(null);
  const [s, setS] = useState(null);
  useEffect(() => {
    api("/api/v2/datasets?limit=1", { quiet: true }).then((r) => setFc(r.facets)).catch(() => {});
    api("/api/v2/stats", { quiet: true }).then(setS).catch(() => {});
  }, []);
  useEffect(() => { if (route.query.s) setTimeout(() => document.getElementById(route.query.s)?.scrollIntoView({ behavior: "smooth" }), 50); }, [route.query.s]);
  const to = (k) => document.getElementById(k)?.scrollIntoView({ behavior: "smooth" });
  return (
    <>
      <section className="page-hero"><div className="page-hero-in">
        <span className="eyebrow">ABOUT · 포털 소개</span>
        <h1>원본이 아니라 메타데이터로<br />흩어진 보건의료데이터를 잇습니다</h1>
        <p>민감한 원본은 각 기관에 그대로 두고, 데이터를 설명하는 표준 정보(메타데이터)로 찾고 비교하고 신청까지 이어 주는 포털입니다.</p>
        <div className="sec-chips">{SECS.map(([k, t]) => <a key={k} onClick={() => to(k)}>{t}</a>)}</div>
      </div></section>
      <div className="content about">
        <section id="meta" className="ab-sec"><div className="no">1</div><div>
          <h2>메타데이터(Metadata)란?</h2>
          <p>메타데이터는 <b>데이터를 설명하는 데이터</b>입니다. 이 데이터가 무엇을 담았는지, 누가 언제 만들었는지, 대상자와 기간은 어떤지, 어떻게 신청하는지를 정리한 '데이터의 명세서'입니다.</p>
          <p>이 포털은 <b>HealthDCAT-KR</b>(유럽 HealthDCAT-AP를 국내에 맞춘 메타데이터 규격)에 따라 메타데이터를 관리합니다. 환자 단위 원본은 포털에 들어오지 않습니다.</p>
          <div className="layer4">
            <div><b>데이터셋</b><span>제목·설명·주제·기간·대상자 수</span></div>
            <div><b>배포·서비스</b><span>제공 형식·라이선스·신청 창구</span></div>
            <div><b>항목정의서</b><span>테이블·컬럼·코드값</span></div>
            <div><b>연구 근거</b><span>이 데이터로 나온 논문·연구자</span></div>
          </div>
        </div></section>

        <section id="what" className="ab-sec"><div className="no">2</div><div>
          <h2>포털이 하는 일</h2>
          <div className="kpis k4 mt">
            <div className="kpi"><div><div className="k">등록 데이터셋</div><div className="v">{fmtN(s?.offerings)}<small>건</small></div></div></div>
            <div className="kpi"><div><div className="k">참여 공급 기관</div><div className="v">{fmtN(s?.orgs)}<small>곳</small></div></div></div>
            <div className="kpi"><div><div className="k">데이터 활용 논문</div><div className="v">{fmtN(s?.linked_papers)}<small>건</small></div></div></div>
            <div className="kpi"><div><div className="k">연구자</div><div className="v">{fmtN(s?.researchers)}<small>명</small></div></div></div>
          </div>
          <ul className="ab-list">
            <li><b>찾기</b> — 여러 플랫폼·기관에 흩어진 데이터셋을 한 기준으로 모아 검색합니다.</li>
            <li><b>판단하기</b> — 그 데이터로 이미 어떤 연구가 나왔는지, 누가 썼는지 보고 쓸 만한지 판단합니다.</li>
            <li><b>신청하기</b> — 포털에서 신청하거나, 제공기관 신청 화면으로 바로 연결합니다.</li>
          </ul>
        </div></section>

        <section id="feat" className="ab-sec"><div className="no">3</div><div>
          <h2>주요 기능</h2>
          <div className="feat-grid">{FEATS.map(([ic, t, d, p]) => (
            <a key={t} className="feat" onClick={() => go(p)}><span className="ic-b"><Icon n={ic} /></span><div className="t">{t}</div><div className="d">{d}</div></a>))}</div>
        </div></section>

        <section id="howto" className="ab-sec"><div className="no">4</div><div>
          <h2>이용 절차</h2>
          <div className="steps4 mt">{STEPS.map(([n, t, d]) => <div key={n} className="step4"><div className="no">STEP {n}</div><div className="t">{t}</div><div className="d">{d}</div></div>)}</div>
        </div></section>

        <section id="src" className="ab-sec"><div className="no">5</div><div>
          <h2>데이터 출처</h2>
          <p>메타데이터는 아래 창구에서 공개한 데이터 목록·설명서를 HealthDCAT-KR 항목에 맞춰 정리한 것입니다. 연구 논문은 PubMed와 KCI(한국학술지인용색인)에서 모았습니다.</p>
          <div className="src-grid">{(fc?.channel || []).map(([c, n]) => (
            <a key={c} onClick={() => go(`/search?tab=dataset`)}><b>{CHANNEL_KO[c] || c}</b><span>{fmtN(n)}건</span></a>))}</div>
        </div></section>
      </div>
    </>
  );
}
