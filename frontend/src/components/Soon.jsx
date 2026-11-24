// '준비 중' 표시 (11/24 운영 구조)
import { go } from "../router";
import { Btn, Empty } from "./ui";
import { SOON } from "../features";

export function SoonPage({ title }) {
  return (
    <div className="content">
      <Empty title={title ? `${title} — ${SOON}` : SOON}>
        1차 오픈에서는 데이터 검색(메인 · 검색 결과 · 데이터셋 상세)을 제공합니다. 이 기능은 이후 단계에서 열립니다.
        <div className="mt"><Btn kind="primary" onClick={() => go("/home")}>메인으로</Btn> <Btn onClick={() => go("/search?tab=dataset")}>데이터셋 검색</Btn></div>
      </Empty>
    </div>
  );
}

/** 메뉴 항목: 꺼져 있으면 누를 수 없는 회색 글씨 + '준비 중' */
export function SoonLink({ off, href, className, children, ...rest }) {
  if (off) return <a className={`${className || ""} soon`} title={SOON} aria-disabled="true">{children}<em className="soon-tag">준비 중</em></a>;
  return <a href={href} className={className} {...rest}>{children}</a>;
}
