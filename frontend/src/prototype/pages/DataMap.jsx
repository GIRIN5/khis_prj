// 데이터 맵 - 어느 기관이 어떤 주제의 데이터를 갖고 있는지 한눈에 (등록된 데이터셋으로 바로 계산, 11/19)
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { go } from "../../router";
import { Btn, Empty, Spinner } from "../../components/ui";
import { CHANNEL_KO, fmtN } from "../../components/Catalog";

const link = (p) => go(`/search?tab=dataset&${new URLSearchParams(p)}`);

export default function DataMap() {
  const [rows, setRows] = useState(null);
  const [cat, setCat] = useState("전체");
  const [n, setN] = useState(25);
  useEffect(() => { api("/api/v2/datasets?limit=1000").then((r) => setRows(r.items)).catch(() => setRows([])); }, []);
  const m = useMemo(() => {
    if (!rows) return null;
    const list = rows.filter((d) => cat === "전체" || d.category === cat);
    const topics = {}, orgs = {}, cell = {}, ch = {};
    list.forEach((d) => {
      const o = d.org_name || "(기관 미상)";
      orgs[o] = orgs[o] || { n: 0, cat: {} };
      orgs[o].n += 1; orgs[o].cat[d.category] = (orgs[o].cat[d.category] || 0) + 1;
      ch[d.channel] = (ch[d.channel] || 0) + 1;
      (d.themes?.length ? d.themes : ["기타"]).forEach((t) => {
        topics[t] = (topics[t] || 0) + 1;
        cell[`${o}|${t}`] = (cell[`${o}|${t}`] || 0) + 1;
      });
    });
    const T = Object.entries(topics).sort((a, b) => b[1] - a[1]).map(([t]) => t);
    const O = Object.entries(orgs).sort((a, b) => b[1].n - a[1].n);
    const max = Math.max(1, ...Object.values(cell));
    return { list, T, O, cell, max, topics, ch: Object.entries(ch).sort((a, b) => b[1] - a[1]) };
  }, [rows, cat]);
  return (
    <>
      <section className="page-hero"><div className="page-hero-in">
        <span className="eyebrow">DATA MAP · 데이터 맵</span>
        <h1>어느 기관에 어떤 데이터가 있는지<br />한눈에 봅니다</h1>
        <p>등록된 데이터셋을 제공 기관과 주제로 나눠 셌습니다. 칸을 누르면 그 기관·주제의 데이터셋 검색 결과로 갑니다.</p>
      </div></section>
      <div className="content">
        {!m ? <Empty><Spinner /> 불러오는 중…</Empty> : <>
          <div className="row mb">
            {["전체", "공공", "임상"].map((c) => <Btn key={c} size="sm" kind={cat === c ? "navy" : ""} onClick={() => setCat(c)}>{c}</Btn>)}
            <span className="muted">데이터셋 <b>{fmtN(m.list.length)}</b>건 · 기관 <b>{m.O.length}</b>곳 · 주제 <b>{m.T.length}</b>개</span>
          </div>
          <div className="map-layout">
            <div className="card map-card">
              <div className="map-wrap"><table className="map-tbl">
                <thead><tr><th className="org">기관 \ 주제</th>{m.T.map((t) => <th key={t}><span>{t}</span></th>)}<th>합계</th></tr></thead>
                <tbody>{m.O.slice(0, n).map(([o, x]) => (
                  <tr key={o}><th className="org"><a onClick={() => link({ org: o })}>{o}</a></th>
                    {m.T.map((t) => {
                      const v = m.cell[`${o}|${t}`] || 0;
                      return <td key={t} className={v ? "on" : ""} style={v ? { background: `rgba(47,139,255,${0.12 + 0.75 * (v / m.max)})`, color: v / m.max > 0.5 ? "#fff" : undefined } : undefined}
                        title={`${o} · ${t}: ${v}건`} onClick={v ? () => link({ org: o, topic: t }) : undefined}>{v || ""}</td>;
                    })}
                    <td className="sum">{x.n}</td></tr>))}
                </tbody></table></div>
              {m.O.length > n && <div className="row center mt"><Btn size="sm" onClick={() => setN(n + 40)}>기관 더 보기 ({n} / {m.O.length})</Btn></div>}
            </div>
            <div>
              <div className="side-card"><h4>주제별 데이터셋</h4>
                {m.T.map((t) => (
                  <div key={t} className="bar-row" onClick={() => link({ topic: t })}><span>{t}</span><i style={{ width: `${(m.topics[t] / m.list.length) * 100}%` }} /><b>{m.topics[t]}</b></div>))}
              </div>
              <div className="side-card"><h4>제공 창구별</h4>
                {m.ch.map(([c, v]) => <div key={c} className="bar-row"><span>{CHANNEL_KO[c] || c}</span><i style={{ width: `${(v / m.list.length) * 100}%` }} /><b>{v}</b></div>)}
              </div>
            </div>
          </div>
        </>}
      </div>
    </>
  );
}
