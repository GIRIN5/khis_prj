// 백엔드 API 호출 + 공통 포맷 함수
import { toast } from "./components/ui";

// 이용자에게 보일 문구 — 원인(서버 · 모델 · 키)은 서버 로그에만 남김 (12/23)
const MSG_NET = "서비스에 연결하지 못했습니다.\n인터넷 연결을 확인하고 잠시 후 다시 시도해 주세요.";
const MSG_ERR = "일시적인 문제로 처리하지 못했습니다.\n잠시 후 다시 시도해 주세요.";
const MSG_AI = "지금은 AI 기능을 사용할 수 없습니다.\n잠시 후 다시 시도해 주세요.";

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : detail?.message || JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
  }
}

/** quiet: 오류를 토스트로 띄우지 않음(호출한 쪽에서 처리) */
export async function api(path, { method = "GET", body, quiet = false } = {}) {
  let r;
  try {
    r = await fetch(path, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (!quiet) toast(MSG_NET, "error");
    throw e;
  }
  if (!r.ok) {
    let detail, body;
    try { body = await r.json(); detail = body.detail; } catch { detail = r.statusText; }
    const err = new ApiError(r.status, detail);
    err.body = body;
    if (!quiet) toast(errText(err), "error");
    throw err;
  }
  return r.status === 204 ? null : r.json();
}

export function errText(e) {
  const d = e?.detail;
  if (d?.problems) return `${d.message}\n· ${d.problems.join("\n· ")}`;
  if (e?.status === 503 && d?.attempts) return MSG_AI;
  if (!(e instanceof ApiError)) return MSG_NET;
  if (e.status >= 500 && e.status !== 503) return MSG_ERR;      // 503 은 "준비 중인 기능입니다"처럼 서버가 이용자용으로 쓴 문장
  return d?.message || (typeof d === "string" && /[가-힣]/.test(d) ? d : MSG_ERR);
}

export const fmt = (n) => (n === null || n === undefined ? "<10" : Number(n).toLocaleString());
export const num = (n) => (n === null || n === undefined ? "-" : Number(n).toLocaleString());
export const pct = (v, d = 0) => (v === null || v === undefined ? "-" : `${(v * 100).toFixed(d)}%`);
export const dt = (s) => (s ? new Date(s).toLocaleString("ko-KR", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "-");
export const day = (s) => (s ? new Date(s).toLocaleDateString("ko-KR") : "-");
export const scoreCls = (s) => (s >= 90 ? "hi" : s >= 75 ? "mid" : "lo");
export const DOMAIN_KOR = { Condition: "진단", Measurement: "검사", Drug: "약품", Procedure: "처치·시술", Visit: "방문" };

/** 대화형 AI 실시간 답변 (11/26) — POST /api/v2/ask/stream 의 Server-Sent Events 를 읽어 차례로 콜백.
 *  on.meta(근거 데이터셋·논문) → on.delta(글 조각) 여러 번 → on.done(AI 정보) 또는 on.error(메시지). 반환값: 중단 함수 */
export function askStream(q, on, history = []) {
  const ctl = new AbortController();
  (async () => {
    let r;
    try {
      r = await fetch("/api/v2/ask/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ q, history }), signal: ctl.signal });
    } catch (e) { if (e.name !== "AbortError") on.error?.(MSG_NET); return; }
    if (!r.ok) { let d; try { d = (await r.json()).detail; } catch { d = r.statusText; } on.error?.(errText(new ApiError(r.status, d))); return; }
    const rd = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { done, value } = await rd.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const blk = buf.slice(0, i); buf = buf.slice(i + 2);
          const ev = (blk.match(/^event: (.*)$/m) || [])[1];
          const raw = (blk.match(/^data: (.*)$/m) || [])[1];
          if (!ev || raw === undefined) continue;
          const d = JSON.parse(raw);
          if (ev === "meta") on.meta?.(d); else if (ev === "delta") on.delta?.(d.t); else if (ev === "done") on.done?.(d.ai); else if (ev === "error") on.error?.(d.message);
        }
      }
    } catch (e) { if (e.name !== "AbortError") on.error?.("답변을 받는 중 연결이 끊겼습니다."); }
  })();
  return () => ctl.abort();
}
