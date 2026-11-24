// 관리자: AI 모델 관리 (SFR-006) - 업무 모델(버전·상태·연결 순서) + 실제 연결(점검·사용여부) + 호출 이력
import { Fragment, useEffect, useState } from "react";
import { api, dt, pct } from "../../api";
import { Badge, Btn, Card, Empty, Icon, PageHead, Stat, Tabs, toast } from "../../components/ui";

const rate = (s) => (s?.calls ? s.ok_cnt / s.calls : null);

export default function AiModels() {
  const [models, setModels] = useState(null);
  const [eps, setEps] = useState([]);
  const [calls, setCalls] = useState([]);
  const [tab, setTab] = useState("models");
  const [hist, setHist] = useState({});
  const [checking, setChecking] = useState({});
  const load = () => Promise.all([api("/api/admin/ai/models").then(setModels), api("/api/admin/ai/endpoints").then(setEps),
    api("/api/admin/ai/calls?limit=40").then(setCalls)]);
  useEffect(() => { load(); }, []);
  if (!models) return <Empty>불러오는 중…</Empty>;

  const upd = async (m, patch, label) => {
    await api(`/api/admin/ai/models/${m.model_id}`, { method: "PUT", body: { ...patch, memo: "관리자 화면" } });
    toast(`${m.model_nm}: ${label}`, "ok"); load();
    if (hist[m.model_id]) showHist(m.model_id, true);
  };
  const showHist = async (id, refresh) => {
    if (hist[id] && !refresh) { setHist((h) => ({ ...h, [id]: undefined })); return; }
    const r = await api(`/api/admin/ai/models/${id}/history`); setHist((h) => ({ ...h, [id]: r }));
  };
  const check = async (e) => {
    setChecking((c) => ({ ...c, [e.endpoint_id]: true }));
    try {
      const r = await api(`/api/admin/ai/endpoints/${e.endpoint_id}/check`, { method: "POST" });
      toast(`${e.endpoint_id}: ${r.ok ? "정상" : "실패"} (${r.latency_ms}ms)\n${r.message}`, r.ok ? "ok" : "error");
    } finally { setChecking((c) => ({ ...c, [e.endpoint_id]: false })); load(); }
  };
  const checkAll = async () => { for (const e of eps.filter((x) => x.status === "사용")) await check(e); };
  const epStatus = async (e, status) => { await api(`/api/admin/ai/endpoints/${e.endpoint_id}`, { method: "PUT", body: { status } }); load(); };

  const live = models.filter((m) => m.stats);
  const tot = live.reduce((a, m) => a + m.stats.calls, 0);
  const ok = live.reduce((a, m) => a + m.stats.ok_cnt, 0);
  const fb = live.reduce((a, m) => a + m.stats.fallback_cnt, 0);
  const gen = models.find((m) => m.model_id === "doc-writer")?.stats;

  return (
    <>
      <PageHead title="AI 모델 관리" desc="업무 단위 AI 모델(연구설계 생성, 문서 작성, 검색 임베딩 …)의 버전·상태와 실제로 호출할 연결 순서를 관리합니다. 주력 연결이 실패하면 기다리지 않고 다음 연결로 넘어가며, 모든 호출이 기록됩니다.">
        <Btn icon="refresh" onClick={checkAll}>모든 연결 점검</Btn>
      </PageHead>
      <div className="grid4 mb">
        <Stat k="AI 호출 (30일)" v={tot.toLocaleString()} unit="건" />
        <Stat k="성공률" v={pct(tot ? ok / tot : null, 1)} />
        <Stat k="예비 연결로 처리" v={pct(ok ? fb / ok : null, 1)} sub={`${fb}건 - 주력 실패 시 자동 전환`} />
        <Stat k="문서 작성 평균 응답" v={gen?.avg_ms ? (gen.avg_ms / 1000).toFixed(1) : "-"} unit="초" sub={gen?.p95_ms ? `p95 ${(gen.p95_ms / 1000).toFixed(1)}초` : ""} />
      </div>
      <Tabs tabs={[["models", "업무 모델", models.length], ["eps", "연결(호출 대상)", eps.length], ["calls", "호출 이력"]]} cur={tab} onPick={setTab} />

      {tab === "models" && (
        <Card>
          <div className="table-wrap"><table>
            <thead><tr><th>업무 모델</th><th>상태 · 버전</th><th>연결 순서 (주력 → 예비)</th><th className="num">호출</th><th className="num">성공률</th><th className="num">평균/p95</th><th className="num">예비 사용</th><th className="num">사람 수정률</th><th /></tr></thead>
            <tbody>{models.map((m) => (
              <Fragment key={m.model_id}>
                <tr>
                  <td style={{ minWidth: 220 }}><b>{m.model_nm}</b> <Badge tone={m.model_type === "규칙기반" ? "" : m.model_type === "임베딩" ? "info" : "ai"}>{m.model_type}</Badge>
                    <div className="muted">{m.purpose}</div><div className="muted">적용: {m.area}</div>
                    {m.model_id === "embedding" && (
                      <div className="row mt small" title="공개 자료 검색·연구 주제 찾기에서 '관련 있음'으로 볼 의미 유사도(코사인) 최소값. 높이면 엄격, 낮추면 느슨">
                        관련도 기준 <input type="number" step="0.05" min="0" max="1" style={{ width: 64 }} defaultValue={m.params?.min_score ?? 0.3}
                          onBlur={(e) => { const v = Number(e.target.value); if (v >= 0 && v <= 1 && v !== (m.params?.min_score ?? 0.3)) upd(m, { params: { ...(m.params || {}), min_score: v } }, `관련도 기준 → ${v}`); }} />
                      </div>)}</td>
                  <td style={{ minWidth: 130 }}>
                    <select value={m.status} onChange={(e) => upd(m, { status: e.target.value }, `상태 → ${e.target.value}`)}>
                      {["운영", "개발", "계획", "중지"].map((s) => <option key={s}>{s}</option>)}</select>
                    <div className="row mt"><span className="muted">v</span><input style={{ width: 64 }} defaultValue={m.version}
                      onBlur={(e) => e.target.value !== m.version && upd(m, { version: e.target.value }, `버전 → ${e.target.value}`)} /></div>
                  </td>
                  <td style={{ minWidth: 260 }}>{m.model_type === "규칙기반" ? <span className="muted">외부 AI 없음 (규칙)</span> : <Chain m={m} eps={eps} onChange={(chain) => upd(m, { chain }, "연결 순서 변경")} />}</td>
                  <td className="num">{m.stats?.calls ?? "-"}</td>
                  <td className="num">{pct(rate(m.stats), 1)}</td>
                  <td className="num">{m.stats?.avg_ms ? `${(m.stats.avg_ms / 1000).toFixed(1)} / ${(m.stats.p95_ms / 1000).toFixed(1)}초` : "-"}</td>
                  <td className="num">{m.stats?.fallback_cnt ?? "-"}</td>
                  <td className="num">{m.edits ? `${Math.round(m.edits.avg_edit * 100)}% (${m.edits.n})` : "-"}</td>
                  <td><Btn size="sm" kind="ghost" onClick={() => showHist(m.model_id)}>{hist[m.model_id] ? "닫기" : "이력"}</Btn></td>
                </tr>
                {hist[m.model_id] && (
                  <tr><td colSpan={9} style={{ background: "var(--surface-2)" }}>
                    {hist[m.model_id].map((h) => <div key={h.hist_id} className="small">{dt(h.created_at)} · <b>{h.action}</b> {h.before_val && `${h.before_val} → `}{h.after_val} <span className="muted">{h.memo}</span></div>)}
                  </td></tr>
                )}
              </Fragment>))}
            </tbody>
          </table></div>
          <p className="muted mt">‘중지’하면 그 업무의 AI 호출이 차단되고 화면에 안내가 나옵니다. 사람 수정률 = 연구자가 AI 초안을 고친 정도(0%는 그대로 사용). 임베딩은 예비 연결을 쓰지 않습니다(모델마다 벡터가 달라 섞을 수 없음).</p>
        </Card>
      )}

      {tab === "eps" && (
        <Card>
          <div className="table-wrap"><table>
            <thead><tr><th>연결</th><th>공급자 · 모델</th><th>키</th><th>사용</th><th>최근 점검</th><th className="num">호출(30일)</th><th className="num">평균</th><th>쓰는 업무</th><th /></tr></thead>
            <tbody>{eps.map((e) => (
              <tr key={e.endpoint_id}>
                <td><code>{e.endpoint_id}</code> <Badge tone={e.kind === "embed" ? "info" : "ai"}>{e.kind === "embed" ? "임베딩" : "생성"}</Badge><div className="muted" style={{ maxWidth: 280 }}>{e.note}</div></td>
                <td>{e.provider}<div className="muted">{e.model_name}</div></td>
                <td>{e.has_key ? <Badge tone="ok">있음</Badge> : <Badge tone="bad" title={`.env 의 ${e.key_env}`}>없음</Badge>}</td>
                <td><select value={e.status} onChange={(x) => epStatus(e, x.target.value)}><option>사용</option><option>중지</option></select></td>
                <td style={{ minWidth: 160 }}>{e.last_check_at ? <><Badge tone={e.last_check_ok ? "ok" : "bad"}>{e.last_check_ok ? "정상" : "실패"}</Badge> <span className="muted">{e.last_check_ms}ms · {dt(e.last_check_at)}</span>
                  <div className="muted" style={{ maxWidth: 240 }}>{e.last_check_msg}</div></> : <span className="muted">점검 안 함</span>}</td>
                <td className="num">{e.stats?.calls ?? "-"}{e.stats?.calls ? ` (${pct(rate(e.stats))})` : ""}</td>
                <td className="num">{e.stats?.avg_ms ? `${(e.stats.avg_ms / 1000).toFixed(1)}초` : "-"}</td>
                <td>{e.used_by.map((u) => <div key={u.model_id} className="small">{u.model_nm} <span className="muted">{u.rank === 0 ? "주력" : `예비 ${u.rank}`}</span></div>)}</td>
                <td><Btn size="sm" icon="refresh" disabled={checking[e.endpoint_id]} onClick={() => check(e)}>{checking[e.endpoint_id] ? "점검 중" : "점검"}</Btn></td>
              </tr>))}
            </tbody>
          </table></div>
          <p className="muted mt">키는 <code>.env</code>의 NVIDIA_API_KEY / GEMINI_API_KEY 에서 읽습니다. 실제 사업에서는 발주기관 GPU 서버의 OpenAI 호환 모델(vLLM 등)을 연결로 추가해 같은 방식으로 씁니다.</p>
        </Card>
      )}

      {tab === "calls" && (
        <Card>
          <div className="table-wrap"><table>
            <thead><tr><th>시각</th><th>업무</th><th>연결</th><th className="num">입력/출력 토큰</th><th className="num">지연</th><th>결과</th></tr></thead>
            <tbody>{calls.map((c) => (
              <tr key={c.call_id}>
                <td className="nowrap">{dt(c.created_at)}</td><td>{c.model_id || <span className="muted">{c.ref_type}</span>}{c.ref_id && <span className="muted"> #{c.ref_id}</span>}</td>
                <td>{c.endpoint_id}{c.fallback_rank > 0 && <> <Badge tone="warn">예비 {c.fallback_rank}</Badge></>}</td>
                <td className="num">{c.tokens_in ?? "-"} / {c.tokens_out ?? "-"}</td><td className="num">{c.latency_ms}ms</td>
                <td>{c.ok ? <Badge tone="ok">성공</Badge> : <><Badge tone="bad">실패</Badge> <span className="muted">{c.error_msg?.slice(0, 120)}</span></>}</td>
              </tr>))}
            </tbody>
          </table></div>
        </Card>
      )}
    </>
  );
}

function Chain({ m, eps, onChange }) {
  const kind = m.model_type === "임베딩" ? "embed" : "chat";
  const avail = eps.filter((e) => e.kind === kind && !m.chain.includes(e.endpoint_id));
  const move = (i, d) => { const c = [...m.chain]; [c[i], c[i + d]] = [c[i + d], c[i]]; onChange(c); };
  return (
    <div>
      {m.chain.map((id, i) => {
        const e = eps.find((x) => x.endpoint_id === id);
        return (
          <div key={id} className="row small" style={{ marginBottom: 3 }}>
            <Badge tone={i === 0 ? "primary" : ""}>{i === 0 ? "주력" : `예비${i}`}</Badge>
            <span className={e?.status === "중지" ? "muted" : ""}>{id}</span>
            {e?.last_check_ok === false && <Icon n="alert" className="ic" style={{ width: 14, color: "var(--bad)" }} />}
            <span className="spacer" />
            {i > 0 && <a onClick={() => move(i, -1)} title="위로">↑</a>}
            {i < m.chain.length - 1 && <a onClick={() => move(i, 1)} title="아래로">↓</a>}
            {(kind === "chat" || m.chain.length > 1) && <a onClick={() => onChange(m.chain.filter((x) => x !== id))} title="빼기">✕</a>}
          </div>
        );
      })}
      {avail.length > 0 && (kind === "chat" || !m.chain.length) && (
        <select value="" onChange={(e) => e.target.value && onChange([...m.chain, e.target.value])} style={{ fontSize: 12, padding: "3px 6px" }}>
          <option value="">+ 연결 추가</option>{avail.map((e) => <option key={e.endpoint_id} value={e.endpoint_id}>{e.endpoint_id}</option>)}
        </select>
      )}
    </div>
  );
}
