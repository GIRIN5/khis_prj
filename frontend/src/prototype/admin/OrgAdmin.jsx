// 관리자 - 기관 관리 (11/27): 처음 보는 기관명은 '미확정'으로 들어오고, 여기서 한 번 확인하면 다음부터는 자동 연결
//   화면 이름 = 표기명 1개 · 그 기관을 부르는 다른 이름(공식 목록 이름 · 줄임말 · 표기변형 …)은 이름 목록
import { useEffect, useMemo, useState } from "react";
import { api, dt, errText } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Empty, Field, PageHead, Tabs, toast } from "../../components/ui";

const SRC = ["행정", "심평원", "대학", "KCI", "사람 판단"];
const SRC_KO = { 행정: "행정표준코드", 심평원: "심평원 요양기관", 대학: "대학알리미", KCI: "KCI 발행기관", "사람 판단": "공식 목록에 없음" };
const TYPES = ["의료기관", "공공기관", "연구기관", "교육기관", "학회·협회", "산업체", "컨소시엄", "기타"];
const FOUND = ["공공", "민간 비영리", "민간 영리"];
const ALIAS_TYPES = ["줄임말", "표기변형", "옛이름", "영문"];
// 설립 구분 자동: 상위 기관 값 → 공공기관은 공공 → 산업체는 민간 영리 (서버도 같은 규칙)
const autoFound = (type, parent) => parent?.found_type_cd || (type === "공공기관" ? "공공" : type === "산업체" ? "민간 영리" : "");
const ST_TONE = { 미확정: "warn", 확정: "ok", 합쳐짐: "", "사용 안 함": "" };

export default function OrgAdmin({ route }) {
  const [, , id] = route.parts;     // /admin/orgs/:id
  return id ? <Detail orgId={Number(id)} /> : <List />;
}

function List() {
  const [rows, setRows] = useState(null);
  const [st, setSt] = useState("미확정");
  const [q, setQ] = useState("");
  useEffect(() => { api("/api/admin/meta/orgs").then(setRows).catch(() => setRows([])); }, []);
  const cnt = useMemo(() => { const c = { 미확정: 0, 확정: 0, 합쳐짐: 0, "사용 안 함": 0 }; (rows || []).forEach((r) => { c[r.status] += 1; }); return c; }, [rows]);
  const shown = (rows || []).filter((r) => (!st || r.status === st)
    && (!q || `${r.org_nm} ${r.names.map((n) => n.name).join(" ")}`.replace(/\s/g, "").toLowerCase().includes(q.replace(/\s/g, "").toLowerCase())));
  return (
    <>
      <PageHead title="기관 관리" desc="데이터셋 등록·엑셀 적재·Agent 로 들어온 기관명 중 처음 보는 이름은 '미확정'으로 등록됩니다. 한 번 확인(확정 또는 기존 기관에 합치기)하면 그 이름은 다음부터 자동으로 연결됩니다." />
      <div className="row mb">
        <Tabs cur={st} onPick={setSt} tabs={[["미확정", "미확정", cnt.미확정], ["확정", "확정", cnt.확정], ["합쳐짐", "합쳐짐", cnt.합쳐짐], ["사용 안 함", "사용 안 함", cnt["사용 안 함"]], ["", "전체", (rows || []).length]]} />
        <span className="spacer" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="기관명·다른 이름으로 거르기" style={{ width: 260 }} />
      </div>
      <div className="card" style={{ padding: 0 }}>
        {!rows ? <Empty>불러오는 중…</Empty> : !shown.length ? <Empty>{st === "미확정" ? "확인할 기관이 없습니다" : "해당하는 기관이 없습니다"}</Empty> :
          <div className="table-wrap"><table>
            <thead><tr><th>기관코드</th><th>표기명 (화면 이름)</th><th>상태</th><th>유형 · 설립</th><th>상위 기관</th><th>공식 근거</th><th>다른 이름</th><th>데이터셋</th></tr></thead>
            <tbody>{shown.map((r) => (
              <tr key={r.org_id} className="click" onClick={() => go(`/admin/orgs/${r.org_id}`)}>
                <td className="nowrap">{r.org_cd}</td>
                <td><b>{r.org_nm}</b>{r.successor_nm && <div className="muted small">→ {r.successor_nm}</div>}</td>
                <td><Badge tone={ST_TONE[r.status]}>{r.status}</Badge>{r.confirmed_dt && <div className="muted small">{dt(r.confirmed_dt)} {r.confirmed_by}</div>}</td>
                <td className="muted">{r.org_type_cd}{r.found_type_cd && <div className="small">{r.found_type_cd}</div>}</td>
                <td>{r.parent_nm || "-"}</td>
                <td>{r.registry && !r.registry.current && <Badge tone="bad">{r.registry.close_dt ? "근거 폐지" : "근거 목록에서 빠짐"}</Badge>}{r.official_src_cd ? <><Badge>{r.official_src_cd}</Badge> <span className="muted small">{r.official_src_key && r.official_src_key.length > 16 ? r.official_src_key.slice(0, 16) + "…" : r.official_src_key}</span></> : "-"}</td>
                <td className="small">{r.names.slice(0, 4).map((n) => <div key={n.name}>{n.name} <span className="muted">· {n.type}</span></div>)}{r.names.length > 4 && <div className="muted">외 {r.names.length - 4}개</div>}</td>
                <td>{r.datasets || "-"}</td>
              </tr>))}
            </tbody></table></div>}
      </div>
    </>
  );
}

const empty = (o) => ({ display_nm: o?.org_nm || "", official_nm: "", official_src_cd: o?.official_src_cd || "", official_src_key: o?.official_src_key || "",
  basis_url: o?.basis?.basis_url || "", basis_file_nm: o?.basis?.basis_file_nm || "", org_type_cd: o?.org_type_cd || "의료기관",
  found_type_cd: o?.found_type_cd || "", parent_org_id: o?.parent_org_id || "", aliases: [] });

function Detail({ orgId }) {
  const [o, setO] = useState(null);
  const [f, setF] = useState(empty());
  const [alias, setAlias] = useState({ name: "", type: "줄임말" });
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api(`/api/admin/meta/orgs/${orgId}`).then((x) => {
    setO(x);
    const off = x.all_names.find((n) => n.type === "공식");
    setF({ ...empty(x), official_nm: off ? off.name : "" });
  });
  useEffect(() => { load(); }, [orgId]); // eslint-disable-line
  if (!o) return <Empty>불러오는 중…</Empty>;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const useOfficial = (c) => setF({ ...f, display_nm: f.display_nm === o.org_nm ? c.suggest_nm : f.display_nm, official_nm: c.official_nm,
    official_src_cd: c.src, official_src_key: c.code, basis_url: c.basis_url, basis_file_nm: c.basis_file_nm,
    aliases: [...f.aliases, ...c.aliases.filter((a) => a !== c.official_nm).map((a) => ({ name: a, type: /^[A-Za-z0-9&.\- ]+$/.test(a) ? "영문" : "표기변형" }))] });
  const confirm = async () => {
    setBusy(true);
    try {
      const r = await api(`/api/admin/meta/orgs/${orgId}/confirm`, { method: "POST", body: { ...f, found_type_cd: auto || f.found_type_cd, parent_org_id: f.parent_org_id ? Number(f.parent_org_id) : null }, quiet: true });
      toast(r.renamed ? `확정 — 화면 이름 '${r.old_nm}' → '${f.display_nm}'${r.search ? ` · 검색 ${r.search}` : ""}` : "확정했습니다", "ok");
      load();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(false); }
  };
  const merge = async (tid, tname) => {
    if (!window.confirm(`'${o.org_nm}' 을(를) '${tname}' 에 합칩니다.\n이 기관을 가리키던 데이터셋·값은 '${tname}' 으로 옮겨지고, 이 기관의 이름들은 '${tname}' 의 다른 이름으로 남습니다.`)) return;
    setBusy(true);
    try {
      const r = await api(`/api/admin/meta/orgs/${orgId}/merge`, { method: "POST", body: { target_org_id: Number(tid) }, quiet: true });
      toast(`합쳤습니다 · 옮긴 행 ${Object.values(r.moved).reduce((a, b) => a + b, 0)}${r.search ? ` · 검색 ${r.search}` : ""}`, "ok");
      go(`/admin/orgs/${tid}`);
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(false); }
  };
  const active = o.status !== "합쳐짐" && o.status !== "사용 안 함";
  const auto = autoFound(f.org_type_cd, o.all_orgs.find((x) => String(x.org_id) === String(f.parent_org_id)));
  const needFound = !auto && !f.found_type_cd && f.org_type_cd !== "컨소시엄";
  const human = f.official_src_cd === "사람 판단";
  return (
    <>
      <PageHead title={o.org_nm} desc={`기관코드 ${o.org_cd} · ${o.status}${o.confirmed_dt ? ` (${dt(o.confirmed_dt)} ${o.confirmed_by})` : ""} · 데이터셋 ${o.datasets}건`}>
        <Btn onClick={() => go("/admin/orgs")}>목록</Btn>
      </PageHead>
      {o.registry && !o.registry.current && <div className="sens"><b>공식 근거 확인 필요</b>이 기관이 가리키는 공식 기록('{o.registry.official_nm}')이 {o.registry.close_dt ? `${o.registry.close_dt}에 폐지됐습니다` : "최신 공식 자료에서 빠졌습니다"}. 이어지는 기관이 있으면 합치거나, 새 공식 기록을 골라 다시 확정하세요.</div>}
      {o.status === "사용 안 함" && <div className="sens"><b>사용 안 함</b>이 기관은 사용하지 않도록 내려 두었습니다. 이 이름으로는 자동 연결되지 않습니다.</div>}
      {o.status === "합쳐짐" && <div className="sens"><b>합쳐진 기관</b>이 기관은 '{o.successor_nm}'(#{o.successor_org_id})로 합쳐져 사용하지 않습니다. <a onClick={() => go(`/admin/orgs/${o.successor_org_id}`)}>이어지는 기관 보기</a></div>}
      <div className="grid2">
        <div>
          <Card title="이 기관을 부르는 이름">
            <p className="muted small mb">자료에 이 중 하나가 적혀 있으면 이 기관으로 자동 연결됩니다.</p>
            <table><tbody>{o.all_names.map((n) => (
              <tr key={n.org_name_id}><td>{n.name}{n.name === o.org_nm && <Badge tone="primary">화면 이름</Badge>}</td><td className="muted nowrap">{n.type}</td></tr>))}
            </tbody></table>
          </Card>
          <Card title={`이 기관 데이터셋 (${o.datasets})`}>
            {o.dataset_list.length ? o.dataset_list.map((d) => <div key={d.dataset_id} className="small"><a onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a> <span className="muted">{d.dataset_cd}</span></div>)
              : <Empty>연결된 데이터셋이 없습니다</Empty>}
          </Card>
        </div>
        {active && <div>
          <Card title="① 이미 있는 기관과 같은가요?">
            <p className="muted small mb">같은 기관이면 합칩니다. 이 기관의 데이터셋은 그 기관으로 옮겨지고, 이름들은 그 기관의 다른 이름으로 남습니다.</p>
            {o.candidates.ours.length ? <table><tbody>{o.candidates.ours.map((c) => (
              <tr key={c.org_id}><td><b>{c.org_nm}</b> {!c.confirmed && <Badge tone="warn">미확정</Badge>}<div className="muted small">'{c.matched_nm}' 과(와) 비슷함</div></td>
                <td className="nowrap"><Btn size="sm" disabled={busy} onClick={() => merge(c.org_id, c.org_nm)}>이 기관에 합치기</Btn></td></tr>))}
            </tbody></table> : <div className="muted small mb">비슷한 이름의 기관이 없습니다</div>}
            <div className="row mt">
              <select value={target} onChange={(e) => setTarget(e.target.value)} style={{ flex: 1 }}>
                <option value="">다른 기관 직접 고르기…</option>{o.all_orgs.map((x) => <option key={x.org_id} value={x.org_id}>{x.org_nm}</option>)}</select>
              <Btn size="sm" disabled={!target || busy} onClick={() => merge(target, o.all_orgs.find((x) => String(x.org_id) === String(target))?.org_nm)}>합치기</Btn>
            </div>
          </Card>
          <Card title="② 공식 목록 후보">
            <p className="muted small mb">고르면 아래 ③의 공식 이름 · 기준 출처 · 코드 · 근거가 채워집니다.</p>
            {o.candidates.official.length ? <table><tbody>{o.candidates.official.map((c) => (
              <tr key={c.src + c.code}><td><b>{c.official_nm}</b> {c.current === false && <Badge tone="bad">{c.close_dt ? `폐지 ${c.close_dt}` : "현재 목록 아님"}</Badge>} <span className="muted small">{c.kind}{c.region ? ` · ${c.region}` : ""}</span>
                <div className="muted small">{SRC_KO[c.src]} · {c.how} · 규칙 표기: {c.suggest_nm}</div></td>
                <td className="nowrap"><Btn size="sm" onClick={() => useOfficial(c)}>이 후보 쓰기</Btn></td></tr>))}
            </tbody></table> : <div className="muted small">공식 자료에서 찾지 못했습니다 — 사업단 · 하위 조직이면 ③에서 '공식 자료에 없음'으로 확정하고 근거 URL 을 남기세요</div>}
          </Card>
          <Card title="③ 확정">
            <p className="muted small mb">표기명 원칙: 기관이 스스로 쓰는 이름(홈페이지·로고) · 법인 이름은 빼기 · '○○대학교병원'은 붙이고 '○○대학교 ○○병원'은 한 칸</p>
            <div className="form-grid">
              <Field label="표기명 (화면 이름)" wide><input value={f.display_nm} onChange={set("display_nm")} /></Field>
              <div className="field wide"><span>공식 이름 — 공식 자료에 기재된 그대로 (바꿀 수 없음 · ② 후보에서 고름)</span>
                <div className="official-box">
                  {human || !f.official_nm ? <span className="muted">{human ? "공식 자료에 없음 (사람 판단)" : "아직 고르지 않음"}</span>
                    : <><b>{f.official_nm}</b><span className="muted small"> · {SRC_KO[f.official_src_cd]} · 코드 {f.official_src_key.length > 24 ? f.official_src_key.slice(0, 24) + "…" : f.official_src_key}</span></>}
                  <span className="spacer" />
                  {!human && f.official_nm && f.display_nm !== f.official_nm && <Btn size="sm" onClick={() => setF({ ...f, display_nm: f.official_nm })}>표기명으로 그대로 쓰기</Btn>}
                  {!human ? <Btn size="sm" onClick={() => setF({ ...f, official_src_cd: "사람 판단", official_nm: "", official_src_key: "", basis_file_nm: "" })}>공식 자료에 없음</Btn>
                    : <Btn size="sm" onClick={() => setF({ ...f, official_src_cd: "" })}>공식 자료에서 고르기</Btn>}
                </div>
              </div>
              <Field label={human ? "근거 URL (필수 — 기관 홈페이지·과제 정보 등)" : "근거 URL (기본: 공식 자료 내려받은 곳 · 표기명 근거가 따로 있으면 그 주소)"} wide><input value={f.basis_url} onChange={set("basis_url")} placeholder="https://" /></Field>
              <Field label="유형"><select value={f.org_type_cd} onChange={set("org_type_cd")}>{[...new Set([f.org_type_cd, ...TYPES])].filter(Boolean).map((t) => <option key={t}>{t}</option>)}</select></Field>
              <Field label="설립 구분">{auto ? <input value={auto} disabled />
                : <select value={f.found_type_cd} onChange={set("found_type_cd")}><option value="">{f.org_type_cd === "컨소시엄" ? "비워 둠" : "고르세요"}</option>{FOUND.map((t) => <option key={t}>{t}</option>)}</select>}</Field>
              <Field label="상위 기관"><select value={f.parent_org_id || ""} onChange={set("parent_org_id")}><option value="">없음</option>
                {o.all_orgs.map((x) => <option key={x.org_id} value={x.org_id}>{x.org_nm}</option>)}</select></Field>
              <Field label="다른 이름 추가" wide>
                <div className="row">
                  <input value={alias.name} onChange={(e) => setAlias({ ...alias, name: e.target.value })} placeholder="예: 길병원" style={{ flex: 1 }} />
                  <select value={alias.type} onChange={(e) => setAlias({ ...alias, type: e.target.value })}>{ALIAS_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
                  <Btn size="sm" onClick={() => { if (alias.name.trim()) { setF({ ...f, aliases: [...f.aliases, { ...alias, name: alias.name.trim() }] }); setAlias({ ...alias, name: "" }); } }}>추가</Btn>
                </div>
                {f.aliases.length > 0 && <div className="small mt">{f.aliases.map((a, i) => (
                  <span key={i} className="chip">{a.name} · {a.type} <a onClick={() => setF({ ...f, aliases: f.aliases.filter((_, j) => j !== i) })}>✕</a></span>))}</div>}
              </Field>
            </div>
            <div className="row end mt">{!human && !f.official_nm && <span className="muted small">② 공식 목록 후보에서 고르거나 '공식 자료에 없음'을 누르세요</span>}
              {needFound && <span className="muted small">설립 구분을 고르세요</span>}
              <Btn kind="primary" disabled={busy || (!human && !f.official_nm) || needFound} onClick={confirm}>{o.status === "확정" ? "다시 확정" : "확정"}</Btn></div>
          </Card>
        </div>}
      </div>
    </>
  );
}

// 데이터셋 등록 화면 '제공 기관' 칸 — 고르거나, 새 기관으로 등록 (그냥 적고 저장하면 '미확정' 기관이 됨)
export function OrgPicker({ value, onChange }) {
  // value: { text, org_id, new_org }
  const [res, setRes] = useState(null);
  const [open, setOpen] = useState(false);
  const [nf, setNf] = useState(null);       // 새 기관 입력
  useEffect(() => {
    const t = (value.text || "").trim();
    if (!t || value.org_id) { setRes(null); return undefined; }
    const h = setTimeout(() => api(`/api/admin/meta/orgs/lookup?q=${encodeURIComponent(t)}`, { quiet: true }).then(setRes).catch(() => setRes(null)), 250);
    return () => clearTimeout(h);
  }, [value.text, value.org_id]);
  const pickOrg = (r) => { onChange({ text: r.org_nm, org_id: r.org_id, new_org: null }); setOpen(false); setNf(null); };
  const startNew = (c) => {
    const n = { display_nm: c ? c.suggest_nm : value.text.trim(), official_nm: c ? c.official_nm : "", official_src_cd: c ? c.src : "사람 판단",
      official_src_key: c ? c.code : "", basis_url: c ? c.basis_url : "", basis_file_nm: c ? c.basis_file_nm : "", org_type_cd: "의료기관", found_type_cd: "", raw_nm: value.text.trim(),
      aliases: c ? c.aliases.filter((a) => a !== c.official_nm).map((a) => ({ name: a, type: "표기변형" })) : [] };
    setNf(n); onChange({ ...value, org_id: null, new_org: n }); setOpen(false);
  };
  const upd = (k) => (e) => { const n = { ...nf, [k]: e.target.value }; setNf(n); onChange({ ...value, new_org: n }); };
  return (
    <div className="org-picker">
      <input value={value.text} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 200)}
        onChange={(e) => { onChange({ text: e.target.value, org_id: null, new_org: null }); setNf(null); setOpen(true); }} placeholder="기관명을 입력해 고르세요" />
      {value.org_id && <div className="small mt"><Badge tone="ok">기존 기관</Badge> #{value.org_id} 로 연결</div>}
      {!value.org_id && !nf && value.text.trim() && res && !res.ours.length && <div className="small mt muted">목록에 없는 이름 — 아래에서 '새 기관으로 등록'을 고르거나, 그대로 저장하면 '미확정' 기관으로 등록되어 기관 관리에서 확인합니다</div>}
      {open && res && (res.ours.length > 0 || res.official.length > 0 || value.text.trim()) && (
        <div className="org-drop">
          {res.ours.map((r) => <a key={r.org_id} onMouseDown={() => pickOrg(r)}><b>{r.org_nm}</b>{r.matched_nm !== r.org_nm && <span className="muted"> · {r.matched_nm}</span>}{!r.confirmed && <Badge tone="warn">미확정</Badge>}</a>)}
          {!res.exact_org_id && <>
            {res.official.length > 0 && <div className="org-drop-h">공식 목록 후보 → 새 기관으로 등록</div>}
            {res.official.map((c) => <a key={c.src + c.code} onMouseDown={() => startNew(c)}>{c.suggest_nm} {c.current === false && <Badge tone="bad">{c.close_dt ? `폐지 ${c.close_dt}` : "현재 목록 아님"}</Badge>} <span className="muted">· {SRC_KO[c.src]} '{c.official_nm}'{c.region ? ` · ${c.region}` : ""}</span></a>)}
            <a className="org-new" onMouseDown={() => startNew(null)}>+ '{value.text.trim()}' 새 기관으로 등록 (공식 목록에 없음)</a>
          </>}
        </div>)}
      {nf && <div className="org-newbox">
        <div className="small muted mb">새 기관 — 저장하면 확정 상태로 등록됩니다</div>
        <div className="form-grid">
          <Field label="표기명 (화면 이름)"><input value={nf.display_nm} onChange={upd("display_nm")} /></Field>
          <Field label="유형"><select value={nf.org_type_cd} onChange={upd("org_type_cd")}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
          <Field label="설립 구분">{autoFound(nf.org_type_cd) ? <input value={autoFound(nf.org_type_cd)} disabled />
            : <select value={nf.found_type_cd} onChange={upd("found_type_cd")}><option value="">{nf.org_type_cd === "컨소시엄" ? "비워 둠" : "고르세요"}</option>{FOUND.map((t) => <option key={t}>{t}</option>)}</select>}</Field>
          <div className="field wide"><span>공식 이름 — 공식 자료에 기재된 그대로 (바꿀 수 없음)</span>
            <div className="official-box">{nf.official_src_cd === "사람 판단" ? <span className="muted">공식 자료에 없음 (사람 판단)</span>
              : <><b>{nf.official_nm}</b><span className="muted small"> · {SRC_KO[nf.official_src_cd]}</span><span className="spacer" />
                {nf.display_nm !== nf.official_nm && <Btn size="sm" onClick={() => { const n = { ...nf, display_nm: nf.official_nm }; setNf(n); onChange({ ...value, new_org: n }); }}>표기명으로 그대로 쓰기</Btn>}</>}</div></div>
          <Field label={nf.official_src_cd === "사람 판단" ? "근거 URL (필수)" : "근거 URL"} wide><input value={nf.basis_url} onChange={upd("basis_url")} placeholder="https://" /></Field>
        </div>
      </div>}
    </div>
  );
}
