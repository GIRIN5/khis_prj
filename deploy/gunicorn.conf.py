"""gunicorn 설정 (WAS 4vCPU · 32GB 기준, A4 설명서 2쪽) — systemd hdp-api.service 가 사용"""
import multiprocessing
import os

bind = os.getenv("HDP_BIND", "0.0.0.0:8000")
worker_class = "uvicorn.workers.UvicornWorker"
workers = int(os.getenv("HDP_WORKERS", str(min(multiprocessing.cpu_count() * 2, 8))))
timeout = 120               # 대화형 AI 응답 대기를 고려 (검색 API 자체는 3초 목표)
graceful_timeout = 30       # 순차 배포 때 처리 중인 요청을 끝내고 내려감
keepalive = 5
max_requests = 2000         # 메모리 누적 방지를 위해 일정 요청마다 워커 교체
max_requests_jitter = 200
accesslog = None            # 요청 기록은 앱(backend/core/ops.py)이 JSON 한 줄로 남김 → journald
errorlog = "-"
forwarded_allow_ips = "*"   # Nginx(WEB) 뒤에서 X-Forwarded-For 신뢰 — WAS 보안 그룹이 WEB 서버만 허용하므로 안전
