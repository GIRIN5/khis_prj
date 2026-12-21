// 데이터셋 상세 (검색 API v1 API-02, 11/24) - 개요 · 상세 정보(HealthDCAT-KR 55개 전체를 기본으로, 빈 값도 칸 표시 11/26) · 항목정의서 · 이 데이터로 연구된 논문·연구자 · 관련 데이터셋 / 오른쪽 이용 신청 (11/19 개편)
import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { useCart } from "../store";
import { Badge, Btn, Empty, Icon, Overlay, Pager, Spinner } from "../components/ui";
import { on, SOON } from "../features";
import { CHANNEL_KO, fmtN, KwChip, PaperCard, ResearcherDrawer } from "../components/Catalog";


export default function DatasetDetail({ route }) {
  const id = Number(route.parts[1]);
  const vid = route.query.v;
  const oid = route.query.o;
  const [d, setD] = useState(null);
  const [papers, setPapers] = useState([]);
  const [busy, setBusy] = useState(false);
  const [pPage, setPPage] = useState(1);
  const [codeSet, setCodeSet] = useState(null);
  const [who, setWho] = useState(null);   // 저자 누르면 그 연구자의 논문 (연구정보와 같은 동작)
  const { has, toggle } = useCart();
  useEffect(() => {
    const p = new URLSearchParams();
    if (vid) p.set("version_id", vid);
    if (oid) p.set("offering_id", oid);
    setD(null);
    api(`/api/web/datasets/${id}?${p}`).then((x) => { setD(x); setPapers(x.papers?.items || []); setPPage(1); }).catch(() => setD({ error: true }));
  }, [id, vid, oid]);
  if (!d) return <div className="content"><Empty><Spinner /> 불러오는 중…</Empty></div>;
  if (d.error) return <div className="content"><Empty title="데이터셋을 찾을 수 없습니다" /></div>;
  const ac = d.access || {};
  const tables = d.structure?.tables || [];
  const title = d.title;
  const desc = d.description;
  const kws = d.keywords || [];
  const cycle = d.update_cycle;
  const pc = { total: d.papers?.total || 0, checked: d.papers?.reviewed || 0 };
  const inCart = has(id);
  const portal = ac.apply_type === "포털신청";
  const applyOff = portal && !on("apply");          // 포털 신청은 활용 신청 기능이 켜져야 함 (외부 기관 사이트 링크는 항상 가능)
  const nElem = tables.reduce((a, t) => a + t.elements.length, 0);
  const yr = d.period?.start_year ? `${d.period.start_year} ~ ${d.period.end_year || ""}` : d.period?.text || "-";
  // 신청 버튼 이름: 창구 이름이 짧으면 그대로, 안내 문장처럼 길면 창구·기관 이름으로 (긴 문장은 상세 표 '신청 창구'에 있음) 11/26
  const chName = d.channel && d.channel !== "공공직접" ? CHANNEL_KO[d.channel] || d.channel : d.organization;
  const applyName = ac.apply_channel && ac.apply_channel.length <= 16 ? ac.apply_channel : chName;
  const apply = () => {
    api(`/api/v2/datasets/${id}/apply-click${d.offering_id ? `?offering_id=${d.offering_id}` : ""}`, { method: "POST", quiet: true }).catch(() => {});
    if (portal) { if (!inCart) toggle({ dataset_id: id, title, org_nm: d.organization }); go("/apply"); }
    else if (ac.url) window.open(ac.url, "_blank");
  };
  // 12/10: 논문은 번호형 페이지 · 10편씩 — 1쪽은 상세 응답에 함께 옴, 다음 쪽부터 따로 받음 (더 보기로 늘리면 아래 '관련 데이터셋'이 한없이 밀려남)
  const goPapers = (n) => {
    setBusy(true);
    api(`/api/v2/datasets/${id}/papers?offset=${(n - 1) * 10}&limit=10`).then((r) => { setPapers(r.items); setPPage(n);
      document.getElementById("papers")?.scrollIntoView({ block: "start", behavior: "smooth" }); }).finally(() => setBusy(false));
  };
  return (
    <>
      <section className="dhero"><div className="dhero-in">
        <div className="crumbs"><a onClick={() => go("/home")}>홈</a> › <a onClick={() => history.back()}>검색</a> › 데이터셋 상세</div>
        <div className="row">
          {d.provider_type && <Badge>{d.provider_type}</Badge>}
          {(d.categories?.length ? d.categories : [d.category]).map((c) => <Badge key={c} tone={`cat-${c}`}>{c}</Badge>)}   {/* 12/18 다중값 */}
          {d.channel && <Badge tone="info"><Icon n="link" style={{ width: 12, height: 12 }} />{CHANNEL_KO[d.channel] || d.channel}</Badge>}
        </div>
        <h1>{title}</h1>
        <div className="org"><Icon n="hub" />{d.organization}</div>
        <div className="dfacts">
          <div><div className="v">{yr}</div><div className="k">수집 기간</div></div>
          {d.persons ? <div><div className="v">{fmtN(d.persons)}명</div><div className="k">대상자 수</div></div> : null}
          <div><div className="v">{cycle || "-"}</div><div className="k">갱신 주기</div></div>
        </div>
      </div></section>

      <div className="content">
        {!d.version.is_current && <div className="vbanner"><b>이전 버전(v{d.version.seq}, {d.version.status})</b>을 보고 있습니다. 이 버전으로 신청된 건은 이 내용을 기준으로 처리됩니다(신청 시점 기준).
          {" "}<a onClick={() => go(`/dataset/${id}`)}>현재 버전 보기 →</a></div>}
        <div className="dlayout d2">
          <div>
            <div className="card"><h3>데이터셋 개요</h3>
              <div style={{ lineHeight: 1.8, whiteSpace: "pre-wrap" }}>{desc || <span className="muted">설명이 없습니다</span>}</div>
              {kws.length > 0 && <div className="mt">{kws.map((k) => <KwChip key={k} k={k} />)}</div>}
              {d.purpose && <div className="purpose"><b>구축 목적</b><div>{d.purpose}</div></div>}
            </div>

            <div className="card">
              <InfoGroups d={d} />
            </div>

            {nElem > 0 && <div className="card"><h3>항목정의서 <span className="card-sub">테이블 {tables.length}개 · 항목 {nElem}개</span></h3>
              {tables.filter((t) => t.elements.length).map((t) => <TableBlock key={t.table_id} t={t} onCode={setCodeSet} />)}
            </div>}

            <div className="card" id="papers"><h3>이 데이터로 연구된 논문{pc.total > 0 && <span className="cnt">{fmtN(pc.total)}편</span>}</h3>
              {papers.length ? <div className="plist2" style={busy ? { opacity: 0.5 } : undefined}>{papers.map((p) => <PaperCard key={`${p.source}-${p.pmid}`} p={p} self={id} onAuthor={setWho} />)}</div>
                : <div className="muted">아직 연결된 논문이 없습니다.</div>}
              <Pager page={pPage} total={pc.total} size={10} onGo={goPapers} />
            </div>

            {d.related?.length > 0 && <div className="card"><h3>관련 데이터셋</h3>
              <div className="rel-grid">{d.related.map((r) => (
                <a key={r.dataset_id} className="rel-card" onClick={() => go(`/dataset/${r.dataset_id}${r.offering_id ? `?o=${r.offering_id}` : ""}`)}>
                  <div className="t">{r.title}</div>
                  <div className="muted small">{[r.organization, r.temporal_start && `수집 기간 ${r.temporal_start}~${r.temporal_end || ""}`,
                    r.persons && `대상자 ${fmtN(r.persons)}명`].filter(Boolean).join(" · ")}</div></a>))}</div>
            </div>}
          </div>

          <div className="sticky-side">
            <div className="side-card apply-card">
              <div className="ac-t">{portal ? "포털에서 신청" : `${CHANNEL_KO[d.channel] || "제공기관"}에서 신청`}</div>
              <Btn kind="primary" icon={portal ? "doc" : "ext"} className={`w100 ${applyOff || (!portal && !ac.url) ? "soon" : ""}`}
                disabled={applyOff || (!portal && !ac.url)} title={applyOff ? SOON : !portal && !ac.url ? "신청 주소 확인 중" : undefined} onClick={apply}>{portal ? "이 데이터로 활용 신청" : `${applyName}에서 신청하기`}</Btn>
              {on("apply") && <Btn icon={inCart ? "check" : "cart"} className="w100" onClick={() => toggle({ dataset_id: id, title, org_nm: d.organization })}>{inCart ? "담음 · 연구계획서 근거" : "담기 (연구계획서 근거로)"}</Btn>}
              <dl className="ac-dl">
                {(ac.irb || ac.cost) && <><dt>IRB · 비용</dt><dd>{[ac.irb && `IRB ${ac.irb}`, ac.cost].filter(Boolean).join(" · ")}</dd></>}
                {ac.restriction && <><dt>제한 정보</dt><dd>{ac.restriction}</dd></>}
                {ac.guide_title && <><dt>자료집</dt><dd>{ac.guide_title}</dd></>}
                {ac.apply_guide && <><dt>이용 절차</dt><dd style={{ whiteSpace: "pre-line" }}>{ac.apply_guide}</dd></>}   {/* 12/15: 고정 문구 대신 데이터셋별 신청 절차 (정의서 D-01-18) */}
              </dl>
            </div>
            {(d.structure.parent || d.structure.children.length > 0) && <div className="side-card"><h4>자료 묶음</h4>
              {d.structure.parent && <div className="small">이 데이터가 속한 자료: <a onClick={() => go(`/dataset/${d.structure.parent.dataset_id}`)}>{d.structure.parent.title}</a></div>}
              {d.structure.children.length > 0 && <div style={{ fontSize: 13 }}><div className="muted small">이 자료에 포함된 데이터 {d.structure.children.length}개</div>
                <div className="kids">{d.structure.children.map((c) => <a key={c.dataset_id} onClick={() => go(`/dataset/${c.dataset_id}`)}>{(c.title || "").match(/\((\d{4})\)$/)?.[1] || c.title}</a>)}</div></div>}
            </div>}
          </div>
        </div>
      </div>
      {codeSet && <CodeModal id={codeSet} onClose={() => setCodeSet(null)} />}
      {who && <ResearcherDrawer id={who} onClose={() => setWho(null)} />}
    </>
  );
}

/** 데이터셋 상세 정보 — 이용자에게 도움이 되는 항목만, 값 있는 것만 (11/30). HealthDCAT-KR 전체 55개·표준 코드는 관리자 화면에서 */
const isUrl = (x) => /^https?:\/\/\S+$/.test(x);
// 분류 제목 아이콘 (12/1) — 이용자용 묶음 · 표준 클래스 공통
const GROUP_ICON = { "대상과 규모": "users", "데이터 구성": "table", "이용 조건과 신청": "shield", "주제와 코드": "tag", "이용 조건": "shield", "API 제공": "server", "관리와 문의": "chat",
  "데이터셋": "db", "배포": "download", "데이터서비스": "server", "카탈로그 레코드": "doc", "데이터상품": "tag", "데이터상품(ndi)": "tag", "카탈로그": "book" };

function InfoGroups({ d }) {
  const ac = d.access || {};
  const groups = d.info || [];     // 묶음 · 신청 창구/절차까지 서버가 만들어 보냄 (11/30)
  const total = (d.standard || []).reduce((n, g) => n + g.items.length, 0);
  // 보기 전환 (12/1): 주요 항목(이용자용) ↔ HealthDCAT-KR 전체 — 카드 안 표만 바뀌고 제목 위치는 화면에서 그대로
  const [std, setStd] = useState(false);
  const pick = (v, e) => {
    if (v === std) return;
    const h = e.currentTarget.closest("h3"), before = h.getBoundingClientRect().top;
    setStd(v);
    requestAnimationFrame(() => window.scrollBy(0, h.getBoundingClientRect().top - before));
  };
  return <>
    <h3 className="h3-act">데이터셋 상세 정보
      {total > 0 && <span className="seg" role="tablist">
        <button role="tab" aria-selected={!std} className={!std ? "on" : ""} onClick={(e) => pick(false, e)}>주요 항목</button>
        <button role="tab" aria-selected={std} className={std ? "on" : ""} onClick={(e) => pick(true, e)}>HealthDCAT-KR 전체</button>
      </span>}
    </h3>
    {!std && <>
    {!groups.length && <div className="muted">등록된 상세 정보가 없습니다.</div>}
    {groups.map((g) => (
    <div key={g.group} className="mb">
      <h4 className="ig-title"><Icon n={GROUP_ICON[g.group] || "list"} />{g.group}</h4>
      {g.items.length > 0 && <table className="info-tbl"><tbody>{g.items.map((i) => (
        <tr key={i.label}><th>{i.label}</th>
          <td>{i.values.map((v, k) => <div key={k} className="v" style={{ whiteSpace: "pre-wrap" }}>{i.url && k === 0 ? <a href={i.url} target="_blank" rel="noreferrer">{v} ↗</a>   /* 12/18 카탈로그 + 홈페이지 */
            : isUrl(v) ? <a href={v} target="_blank" rel="noreferrer">{v}</a> : /^\d{4,}$/.test(v) ? Number(v).toLocaleString() : v}</div>)}</td></tr>))}
      </tbody></table>}
    </div>))}
    </>}
    {total > 0 && std && <div className="std-all">
      <div className="muted small" style={{ margin: "0 0 12px" }}>국가 보건의료 메타데이터 표준(HealthDCAT-KR) 항목 전체입니다. 값이 없는 항목은 '-'로 표시합니다.</div>
      {d.standard.map((g) => (
        <div key={g.group} className="mb"><h4 className="ig-title"><Icon n={GROUP_ICON[g.group] || "list"} />{g.group}</h4>
          <table className="info-tbl"><tbody>{g.items.map((i, k) => (
            <tr key={k}><th>{i.label}</th><td>{i.values.length ? i.values.map((v, j) => <div key={j} className="v" style={{ whiteSpace: "pre-wrap" }}>{isUrl(v) ? <a href={v} target="_blank" rel="noreferrer">{v}</a> : v}</div>)
              : <span className="miss">{i.empty}</span>}</td></tr>))}
          </tbody></table></div>))}
    </div>}
  </>;
}

function TableBlock({ t, onCode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="lv2-t">
      <div className="h" onClick={() => setOpen(!open)}><Icon n="table" /><b>{t.name_ko || t.name}</b><code>{t.name}</code>
        <span className="n">{t.elements.length}개 항목{t.row_count ? ` · ${fmtN(t.row_count)}행` : ""} {open ? "▲" : "▼"}</span></div>
      {open && (
        <div className="table-wrap"><table>
          <thead><tr><th>#</th><th>항목</th><th>컬럼</th><th>설명</th><th>형식</th><th>값 예시</th><th>코드</th><th>제공</th></tr></thead>
          <tbody>{t.elements.map((e) => (
            <tr key={e.element_id}><td>{e.seq}</td><td><b>{e.name_ko}</b></td><td><code>{e.name}</code></td><td>{e.description}</td>
              <td className="nowrap">{e.data_type}</td><td>{(e.sample_value || "").slice(0, 40)}</td>
              <td>{e.code_set_id ? <a onClick={() => onCode(e.code_set_id)} title={`연결: ${e.code_link_method || "-"}`}>{e.code_set}</a> : e.code_system || "-"}</td>
              <td>{!e.provided ? <Badge tone="bad">불가</Badge> : "제공"}</td></tr>))}
          </tbody></table></div>
      )}
    </div>
  );
}

function CodeModal({ id, onClose }) {
  const [c, setC] = useState(null);
  useEffect(() => { api(`/api/v2/code-sets/${id}`).then(setC); }, [id]);
  return (
    <Overlay onClose={onClose} center>
      <div className="modal" style={{ width: 520 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        {!c ? <Empty>불러오는 중…</Empty> : <>
          <h3>{c.code_set_name} <span className="muted" style={{ fontSize: 13 }}>코드ID {c.src_code_id || "-"} · {c.system_name}</span></h3>
          <div className="table-wrap mt" style={{ maxHeight: 420, overflow: "auto" }}><table>
            <thead><tr><th>코드</th><th>코드명</th></tr></thead>
            <tbody>{c.values.map((v) => <tr key={v.code}><td><code>{v.code}</code></td><td>{v.code_name}</td></tr>)}</tbody></table></div>
        </>}
      </div>
    </Overlay>
  );
}
