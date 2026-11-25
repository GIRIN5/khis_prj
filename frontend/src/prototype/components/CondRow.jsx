// 조건 편집: 표준 개념 + 세부 조건(하위 포함·횟수·검사값 범위·처방일수·인덱스일 기준 기간)
import { Btn } from "../../components/ui";
import ConceptPicker from "./ConceptPicker";

const ALL = ["Condition", "Measurement", "Drug", "Procedure", "Visit"];

/** 서버의 item_name 과 같은 규칙으로 조건을 글로 */
export function itemLabel(it, concepts) {
  if (!it?.concept_id) return "-";
  const c = concepts.find((x) => x.concept_id === it.concept_id);
  if (!c) return `?${it.concept_id}`;
  let nm = c.concept_kor;
  if (c.child_cnt > 0 && c.concept_class !== "계열") nm += it.descendants === false ? " (해당 코드만)" : " (하위 포함)";
  const u = c.unit || "";
  const lo = it.value_min ?? (it.op && [">=", ">"].includes(it.op) ? it.value : null);
  const hi = it.value_max ?? (it.op && ["<=", "<"].includes(it.op) ? it.value : null);
  if (lo != null && hi != null) nm += ` ${lo}~${hi}${u}`;
  else if (lo != null) nm += ` ≥ ${lo}${u}`;
  else if (hi != null) nm += ` ≤ ${hi}${u}`;
  if (it.min_count > 1) nm += ` ${it.min_count}회 이상`;
  if (it.min_days) nm += ` 총 ${it.min_days}일 이상 처방`;
  if (it.window) nm += ` (인덱스일 ${it.window.dir === "before" ? "전" : "후"} ${it.window.days}일 이내)`;
  return nm;
}

const num = (v) => (v === "" || v == null ? undefined : Number(v));

export default function CondRow({ item, concepts, onChange, onDelete, allowWindow, domains = ALL }) {
  const c = item.concept_id ? concepts.find((x) => x.concept_id === item.concept_id) : null;
  const set = (patch) => {
    const x = { ...item, ...patch };
    Object.keys(x).forEach((k) => x[k] === undefined && delete x[k]);
    onChange(x);
  };
  const pick = (r) => onChange({ domain: r.domain_id, concept_id: r.concept_id, ...(r.child_cnt > 0 ? { descendants: true } : {}) });
  return (
    <div className="cond">
      <div className="top">
        <ConceptPicker value={item} concepts={concepts} domains={domains} onPick={pick} autoOpen={!item.concept_id} />
        {onDelete && <Btn size="sm" kind="ghost" icon="x" onClick={onDelete} title="삭제" />}
      </div>
      {c && (
        <div className="quals">
          {c.child_cnt > 0 && c.concept_class !== "계열" && (
            <label><input type="checkbox" checked={item.descendants !== false} onChange={(e) => set({ descendants: e.target.checked })} />하위 개념 {c.child_cnt}개 포함</label>
          )}
          {c.concept_class === "계열" && <span className="muted">계열 개념 - 하위 {c.child_cnt}개 모두 포함</span>}
          {c.domain_id === "Measurement" && (
            <label>값 <input type="number" step="any" placeholder="최소" value={item.value_min ?? ""} onChange={(e) => set({ value_min: num(e.target.value), op: undefined, value: undefined })} />
              ~ <input type="number" step="any" placeholder="최대" value={item.value_max ?? ""} onChange={(e) => set({ value_max: num(e.target.value), op: undefined, value: undefined })} /> {c.unit}</label>
          )}
          {c.domain_id === "Drug" ? (
            <label>총 처방 <input type="number" min="0" placeholder="-" value={item.min_days ?? ""} onChange={(e) => set({ min_days: num(e.target.value) })} />일 이상</label>
          ) : (
            <label><input type="number" min="1" placeholder="1" value={item.min_count ?? ""} onChange={(e) => set({ min_count: num(e.target.value) })} />회 이상</label>
          )}
          {allowWindow && (
            <label>기간
              <select value={item.window?.dir || ""} onChange={(e) => set({ window: e.target.value ? { dir: e.target.value, days: item.window?.days || 365 } : undefined })}>
                <option value="">전체 기간</option><option value="before">인덱스일 이전</option><option value="after">인덱스일 이후</option>
              </select>
              {item.window && <><input type="number" min="1" value={item.window.days} onChange={(e) => set({ window: { ...item.window, days: num(e.target.value) || 365 } })} />일 이내</>}
            </label>
          )}
        </div>
      )}
    </div>
  );
}

export function CondList({ items, concepts, onChange, label, allowWindow, domains }) {
  return (
    <div>
      {label && <div className="sub-label">{label}</div>}
      {items.map((it, i) => (
        <CondRow key={i} item={it} concepts={concepts} allowWindow={allowWindow} domains={domains}
                 onChange={(x) => onChange(items.map((y, j) => (j === i ? x : y)))}
                 onDelete={() => onChange(items.filter((_, j) => j !== i))} />
      ))}
      {!items.length && <div className="muted" style={{ marginBottom: 6 }}>없음</div>}
      <Btn size="sm" kind="ghost" icon="plus" onClick={() => onChange([...items, { domain: null, concept_id: null }])}>조건 추가</Btn>
    </div>
  );
}

/** 저장·질의 전에 아직 개념을 고르지 않은 빈 줄을 뺀다 */
export const filled = (items) => (items || []).filter((i) => i.concept_id);
