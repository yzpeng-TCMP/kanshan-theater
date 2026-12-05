"""单工作进程唯一后台生成消费线程（写事务外调 DeepSeek，校验通过单事务落库）。"""

from __future__ import annotations

import logging
import os
import threading
from typing import Callable, Optional

from generation.client import ModelClient
from generation.contracts import (
    ERROR_PROVIDER_UNAVAILABLE,
    STATUS_ERROR,
    GenerationReport,
    GenerationTelemetry,
    make_error_response,
)
from generation.pipeline import generate_with_report
from storage.repository import ClaimedJob, SQLiteRepository

logger = logging.getLogger(__name__)

GeneratorFn = Callable[..., GenerationReport]


def should_start_worker_in_process() -> bool:
    """防止 Flask debug reloader 父进程重复拉起消费者线程。"""
    if os.environ.get("FLASK_DEBUG") == "1" and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return False
    return True


class GenerationWorker:
    """从 SQLite 领取 queued/超时任务并在事务外调用 generation 的单线程消费者。"""

    def __init__(
        self,
        repository: SQLiteRepository,
        *,
        model_client: Optional[ModelClient] = None,
        generator_fn: GeneratorFn = generate_with_report,
        poll_interval: float = 0.5,
        stale_lease_seconds: float = 180.0,
        max_invalid_output_retries: int = 1,
    ) -> None:
        self.repository = repository
        self.model_client = model_client
        self.generator_fn = generator_fn
        self.poll_interval = poll_interval
        self.stale_lease_seconds = stale_lease_seconds
        self.max_invalid_output_retries = max_invalid_output_retries

        self._wakeup = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="standpoint-generation-worker",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wakeup.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def notify(self) -> None:
        self._wakeup.set()

    def run_once(self) -> Optional[str]:
        """同步消费至多一条任务，返回处理过的 request_id（无任务时返回 None）。"""
        job = self.repository.claim_next_job(
            stale_lease_seconds=self.stale_lease_seconds
        )
        if job is None:
            return None
        self._execute_job(job)
        return job.request_id

    def _execute_job(self, job: ClaimedJob) -> None:
        input_pkg = job.snapshot.to_generation_input(
            request_id=job.request_id,
            stance_id=job.stance_id,
            reason=job.reason,
        )
        try:
            report = self.generator_fn(
                input_pkg,
                client=self.model_client,
                max_invalid_output_retries=self.max_invalid_output_retries,
            )
        except Exception as exc:  # pragma: no cover - 兜底防消费者线程退出
            logger.exception("generation_worker_unhandled_error request_id=%s", job.request_id)
            response = make_error_response(
                request_id=job.request_id,
                material_version=job.material_version,
                code=ERROR_PROVIDER_UNAVAILABLE,
                retryable=True,
                message="后台生成任务执行异常，请重试。",
            )
            telemetry = GenerationTelemetry(
                request_id=job.request_id,
                material_version=job.material_version,
                evidence_ids=tuple(item["id"] for item in job.snapshot.evidence),
                status=STATUS_ERROR,
                error_code=ERROR_PROVIDER_UNAVAILABLE,
                validation_errors=[type(exc).__name__],
            )
            report = GenerationReport(response=response, telemetry=telemetry)

        self.repository.commit_job_result(job=job, report=report)

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                processed = self.run_once()
                if processed is not None:
                    continue
            except Exception:  # pragma: no cover
                logger.exception("generation_worker_loop_error")
            self._wakeup.wait(timeout=self.poll_interval)
            self._wakeup.clear()
