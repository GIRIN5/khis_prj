// 관리자 - 표준 항목(속성) 관리: HealthDCAT-KR 55개 + 관리용 확장 항목 추가 (11/04: 구조 변경 대응, 관리자가 항목 추가·관리)
import { useEffect, useState } from "react";
import { api, dt, errText } from "../../api";
import { Badge, Btn, Card, Empty, Field, Overlay, PageHead, toast } from "../../components/ui";

const CLASS_KO = { Catalog: "카탈로그", Dataset: "데이터셋", DataService: "데이터서비스", Distribution: "배포", CatalogRecord: "카탈로그 레코드",
  DataProduct: "데이터상품(ndi)", Extension: "관리용 확장" };
const STORE_KO = { METADATA_VALUE: "값 테이블(행)", CATALOG: "카탈로그 컬럼", DATASET_VERSION: "버전 컬럼", DATASET: "데이터셋·통계 컬럼" };

export default function AttributeAdmin() {
  const [d, setD] = useState(null);
  const [edit, setEdit] = useState(null);
  const load = () => api("/api/admin/meta/attributes").then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return <Empty>불러오는 중…</Empty>;
  const by = {};
  d.attributes.forEach((a) => (by[a.class_name] ??= []).push(a));
  const prof = d.profiles.find((p) => p.status === "적용");
  return (
    <>
      <PageHead title="표준 항목 관리" desc="메타데이터 항목은 테이블 컬럼이 아니라 '속성 정의' 행으로 관리합니다. 항목을 추가·수정해도 DB 구조는 바뀌지 않고, 이후 등록·수정하는 버전부터 반영됩니다.">
        <Btn kind="primary" icon="plus" onClick={() => setEdit({ class_name: "Extension", value_type: "TEXT", requirement: "선택", search_weight: 1 })}>항목 추가</Btn>
      </PageHead>
      <div className="callout mb">기준 표준: <b>{prof ? `${prof.profile_name} ${prof.ver_major}.${prof.ver_minor}` : "-"}</b> · 항목 {d.attributes.length}개 ·
        검색 가중치는 「검색 데이터양식 정의서」 기준(데이터명·기관명 5, 키워드 4, 소개·항목 2, 그 밖 1)</div>
      {Object.entries(by).map(([cls, items]) => (
        <Card key={cls} title={CLASS_KO[cls] || cls} sub={`${items.length}개`}>
          <div className="table-wrap"><table>
            <thead><tr><th>코드</th><th>항목</th><th>RDF 속성</th><th>요구</th><th>값 형식</th><th>저장 위치</th><th className="num">가중치</th><th className="num">사용 버전</th><th>상태</th><th /></tr></thead>
            <tbody>{items.map((a) => (
              <tr key={a.attribute_id} style={a.is_active ? {} : { opacity: .5 }}>
                <td><code>{a.attr_code}</code></td><td><b>{a.label_ko}</b><div className="muted small">{(a.definition || "").slice(0, 50)}</div></td>
                <td><code>{a.rdf_property}</code></td><td>{a.requirement === "필수" ? <Badge tone="bad">필수</Badge> : a.requirement}</td>
                <td>{a.value_type}{a.is_repeatable ? " · 여러 값" : ""}{a.code_set_name ? ` · ${a.code_set_name}` : ""}</td>
                <td className="muted small">{STORE_KO[a.store_target]}</td><td className="num">{a.search_weight}</td><td className="num">{a.used}</td>
                <td>{a.is_active ? <Badge tone="ok">사용</Badge> : <Badge>중지</Badge>}</td>
                <td><Btn size="sm" kind="ghost" onClick={() => setEdit(a)}>수정</Btn></td>
              </tr>))}
            </tbody></table></div>
        </Card>
      ))}
      <Card title="변경 이력">
        {d.history.length ? <table><tbody>{d.history.map((h) => <tr key={h.hist_id}><td className="nowrap">{dt(h.changed_at)}</td><td>{h.action}</td>
          <td className="muted small">{JSON.stringify(h.after_json).slice(0, 160)}</td></tr>)}</tbody></table> : <Empty>변경 이력이 없습니다</Empty>}
      </Card>
      {edit && <Editor a={edit} sets={d.code_sets} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}
    </>
  );
}

function Editor({ a, sets, onClose, onSaved }) {
  const [f, setF] = useState({ ...a });
  const isNew = !a.attribute_id;
  const save = async () => {
    try {
      if (isNew) await api("/api/admin/meta/attributes", { method: "POST", body: f, quiet: true });
      else await api(`/api/admin/meta/attributes/${a.attribute_id}`, { method: "PUT", quiet: true,
        body: { label_ko: f.label_ko, definition: f.definition, requirement: f.requirement, value_type: f.value_type, is_repeatable: !!f.is_repeatable,
                code_set_id: f.code_set_id || null, search_weight: Number(f.search_weight), display_order: Number(f.display_order), is_active: !!f.is_active } });
      toast("저장했습니다", "ok"); onSaved();
    } catch (e) { toast(errText(e), "error"); }
  };
  const inp = (k, p = {}) => <input value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...p} />;
  return (
    <Overlay onClose={onClose} center>
      <div className="modal" style={{ width: 640 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        <h3>{isNew ? "항목 추가 (관리용 확장)" : `항목 수정 · ${a.attr_code}`}</h3>
        {!isNew && a.store_target !== "METADATA_VALUE" && <div className="callout warn mt">이 항목은 {STORE_KO[a.store_target]}에 저장됩니다. 이름·설명만 바꾸는 것을 권장합니다.</div>}
        <div className="form-grid mt">
          {isNew && <Field label="항목 코드 (영문, 고유)">{inp("attr_code", { placeholder: "예: EXT_TABLE_COUNT" })}</Field>}
          {isNew && <Field label="RDF 속성 (없으면 hdp:코드)">{inp("rdf_property", { placeholder: "예: hdp:tableCount" })}</Field>}
          <Field label="한글 항목명">{inp("label_ko")}</Field>
          <Field label="요구 수준"><select value={f.requirement || "선택"} onChange={(e) => setF({ ...f, requirement: e.target.value })}>{["필수", "권장", "선택"].map((x) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="설명" wide><textarea rows={2} value={f.definition || ""} onChange={(e) => setF({ ...f, definition: e.target.value })} /></Field>
          <Field label="값 형식"><select value={f.value_type} onChange={(e) => setF({ ...f, value_type: e.target.value })}>{["TEXT", "NUM", "DATE", "PERIOD", "URI", "CODE"].map((x) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="허용값 (코드 형식일 때)"><select value={f.code_set_id || ""} onChange={(e) => setF({ ...f, code_set_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">-</option>{sets.map((s) => <option key={s.code_set_id} value={s.code_set_id}>{s.code_set_name}</option>)}</select></Field>
          <Field label="검색 가중치 (1~5)">{inp("search_weight", { type: "number", min: 0, max: 5, step: 0.5 })}</Field>
          <Field label="표시 순서">{inp("display_order", { type: "number" })}</Field>
          <label className="row"><input type="checkbox" checked={!!f.is_repeatable} onChange={(e) => setF({ ...f, is_repeatable: e.target.checked })} />여러 값 허용</label>
          {!isNew && <label className="row"><input type="checkbox" checked={!!f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />사용</label>}
        </div>
        <div className="row end mt"><Btn onClick={onClose}>취소</Btn><Btn kind="primary" onClick={save}>저장</Btn></div>
      </div>
    </Overlay>
  );
}
