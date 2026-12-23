"""보호 장치 — AI 연결 차단기(Breaker) · 대화형 AI 호출 횟수 제한(RateLimit)

프로세스 메모리에서 셈 → worker 가 2개면 실제 한도는 최대 2배 (정확한 과금용이 아니라 남용 방지용)
"""
import ipaddress
import threading
import time
from collections import deque


class Breaker:
    """바깥 AI 가 연달아 실패하면 잠시 부르지 않음 — 막힌 곳을 검색마다 기다리지 않게"""

    def __init__(self, fails: int = 2, pause: float = 60):
        self.fails, self.pause = fails, pause
        self._n, self._until = 0, 0.0

    def is_open(self) -> bool:
        return time.monotonic() < self._until

    def ok(self):
        self._n = 0

    def fail(self):
        self._n += 1
        if self._n >= self.fails:
            self._until, self._n = time.monotonic() + self.pause, 0


def is_private(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return True


class RateLimit:
    """접속 주소(IP)별 1분 · 하루 횟수. 0 이면 제한 없음
    내부망 주소는 세지 않음 — 앞단 서버가 이용자 주소를 넘겨주지 않으면 모두 같은 내부 주소로 보여 전체가 막히기 때문"""

    def __init__(self, per_min: int, per_day: int):
        self.per_min, self.per_day = per_min, per_day
        self._hits: dict[str, deque] = {}
        self._day: dict[str, list] = {}
        self._lock = threading.Lock()

    def allow(self, ip: str | None) -> bool:
        if not ip or is_private(ip) or not (self.per_min or self.per_day):
            return True
        now, today = time.monotonic(), time.strftime("%Y%m%d")
        with self._lock:
            if len(self._day) > 20000:          # 오래된 주소 정리
                self._day = {k: v for k, v in self._day.items() if v[0] == today}
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < 60}
            q = self._hits.setdefault(ip, deque())
            while q and now - q[0] >= 60:
                q.popleft()
            d = self._day.setdefault(ip, [today, 0])
            if d[0] != today:
                d[0], d[1] = today, 0
            if (self.per_min and len(q) >= self.per_min) or (self.per_day and d[1] >= self.per_day):
                return False
            q.append(now)
            d[1] += 1
            return True
