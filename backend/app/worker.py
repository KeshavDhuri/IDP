"""
Standalone Background Processing Worker (Phase 14).

Executes durable database-backed `ProcessingJob` tasks independently of the FastAPI
HTTP request lifecycle using isolated per-task SQLAlchemy sessions, worker leases,
periodic heartbeats, stale-lease crash recovery, bounded concurrency, and graceful
signal shutdown.

Usage (from K:\\Project\\backend):
    .\\.venv\\Scripts\\python.exe -m app.worker
"""
from __future__ import annotations

import argparse
from concurrent.futures import Future, ThreadPoolExecutor
import logging
import os
import signal
import socket
import sys
import threading
import uuid
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.database.session import SessionLocal
from app.processors.ai import BaseAIProvider
from app.services.job_service import job_service
from app.services.processing_pipeline import processing_pipeline

logger = logging.getLogger("idp.worker")


class WorkerRunner:
    """
    Polling background worker managing bounded thread concurrency, per-job sessions,
    lease heartbeats, stale job recovery, and clean shutdown on Windows/POSIX.
    """

    def __init__(
        self,
        *,
        concurrency: Optional[int] = None,
        poll_interval: Optional[float] = None,
        lease_timeout: Optional[float] = None,
        heartbeat_interval: Optional[float] = None,
        worker_prefix: str = "idp-worker",
        session_factory: Callable[[], Session] = SessionLocal,
        provider_override: Optional[BaseAIProvider] = None,
    ) -> None:
        cfg = get_settings()
        self.concurrency = max(1, int(concurrency if concurrency is not None else cfg.WORKER_CONCURRENCY))
        self.poll_interval = max(0.05, float(poll_interval if poll_interval is not None else cfg.JOB_POLL_INTERVAL_SECONDS))
        self.lease_timeout = max(5.0, float(lease_timeout if lease_timeout is not None else cfg.JOB_LEASE_TIMEOUT_SECONDS))
        self.heartbeat_interval = float(
            heartbeat_interval if heartbeat_interval is not None else cfg.WORKER_HEARTBEAT_INTERVAL_SECONDS
        )
        host = socket.gethostname() or "host"
        pid = os.getpid()
        self.base_worker_id = f"{worker_prefix}-{host}-{pid}-{uuid.uuid4().hex[:6]}"
        self._session_factory = session_factory
        self._provider_override = provider_override
        self._stop_event = threading.Event()

    def stop(self) -> None:
        """Signals the worker loop to exit cleanly after finishing current stages."""
        self._stop_event.set()

    def recover_stale_leases(self) -> int:
        """Recovers jobs whose previous worker lease expired and retries deferred file cleanups."""
        db = self._session_factory()
        try:
            recovered = job_service.recover_stale_jobs(db)
            try:
                from app.services.document_service import document_service
                document_service.recover_pending_cleanups(db)
            except Exception as cleanup_exc:
                logger.warning("Pending storage cleanup maintenance failed: %s", cleanup_exc)
            return recovered
        except Exception as exc:
            logger.error("Stale lease recovery check failed: %s", exc, exc_info=True)
            db.rollback()
            return 0
        finally:
            db.close()

    def _run_heartbeat_loop(self, job_id: int, slot_worker_id: str, done_event: threading.Event) -> None:
        if self.heartbeat_interval <= 0:
            return
        while not done_event.wait(timeout=self.heartbeat_interval):
            if self._stop_event.is_set():
                break
            hb_db = self._session_factory()
            try:
                still_owned = job_service.refresh_heartbeat(
                    hb_db,
                    job_id,
                    slot_worker_id,
                    lease_seconds=self.lease_timeout,
                )
                if not still_owned:
                    break
            except Exception as exc:
                logger.warning("Heartbeat refresh error for job #%d: %s", job_id, exc)
                try:
                    hb_db.rollback()
                except Exception:
                    pass
            finally:
                hb_db.close()

    def process_one_slot(self, slot_worker_id: str) -> Optional[int]:
        """
        Claims at most one queued/due job in a dedicated session, executes it through
        `UnifiedProcessingPipeline` while maintaining heartbeats, and closes cleanly.
        """
        claim_db = self._session_factory()
        claimed_job_id: Optional[int] = None
        try:
            claimed = job_service.claim_next_job(
                claim_db,
                slot_worker_id,
                lease_seconds=self.lease_timeout,
            )
            if claimed is not None:
                claimed_job_id = claimed.id
        except Exception as exc:
            logger.error("Job claiming error on worker '%s': %s", slot_worker_id, exc, exc_info=True)
            claim_db.rollback()
            return None
        finally:
            claim_db.close()

        if claimed_job_id is None:
            return None

        logger.info("Worker '%s' claimed job #%d", slot_worker_id, claimed_job_id)
        done_event = threading.Event()
        hb_thread: Optional[threading.Thread] = None
        if self.heartbeat_interval > 0:
            hb_thread = threading.Thread(
                target=self._run_heartbeat_loop,
                args=(claimed_job_id, slot_worker_id, done_event),
                daemon=True,
            )
            hb_thread.start()

        exec_db = self._session_factory()
        try:
            result_job = processing_pipeline.execute_job(
                exec_db,
                claimed_job_id,
                slot_worker_id,
                provider_override=self._provider_override,
            )
            logger.info(
                "Worker '%s' finished job #%d -> status='%s' (stage='%s', progress=%s%%)",
                slot_worker_id,
                claimed_job_id,
                result_job.status if result_job else "unknown",
                result_job.current_stage if result_job else "unknown",
                result_job.progress_percentage if result_job else 0,
            )
            return claimed_job_id
        except Exception as exc:
            logger.error("Unhandled pipeline execution failure for job #%d: %s", claimed_job_id, exc, exc_info=True)
            try:
                exec_db.rollback()
            except Exception:
                pass
            return claimed_job_id
        finally:
            done_event.set()
            if hb_thread is not None:
                hb_thread.join(timeout=1.0)
            exec_db.close()

    def run_once(self, *, slot_suffix: str = "0") -> Optional[int]:
        """Recovers expired leases and processes a single queued job synchronously."""
        self.recover_stale_leases()
        return self.process_one_slot(f"{self.base_worker_id}-{slot_suffix}")

    def run_until_idle(self, *, max_cycles: int = 50) -> int:
        """
        Processes queued/due jobs sequentially up to `max_cycles` until no runnable
        job remains. Primarily useful for deterministic tests and CLI `--once` runs.
        """
        processed = 0
        for cycle in range(max_cycles):
            if self._stop_event.is_set():
                break
            job_id = self.run_once(slot_suffix=str(cycle))
            if job_id is None:
                break
            processed += 1
        return processed

    def run_forever(self) -> None:
        """
        Continuously polls and executes queued jobs across a bounded thread pool
        until stopped cleanly via SIGINT/SIGTERM.
        """
        logger.info(
            "Starting IDP background worker '%s' (concurrency=%d, poll=%.2fs, lease=%.1fs)",
            self.base_worker_id,
            self.concurrency,
            self.poll_interval,
            self.lease_timeout,
        )
        in_flight: dict[Future[Optional[int]], str] = {}
        recovery_counter = 0

        with ThreadPoolExecutor(max_workers=self.concurrency, thread_name_prefix="idp-job") as executor:
            while not self._stop_event.is_set():
                # Reap completed worker futures
                completed_futures = [f for f in in_flight if f.done()]
                for fut in completed_futures:
                    slot_id = in_flight.pop(fut)
                    try:
                        fut.result()
                    except Exception as exc:
                        logger.error("Worker slot '%s' raised unhandled exception: %s", slot_id, exc, exc_info=True)

                # Periodically check for abandoned leases
                if recovery_counter % 5 == 0:
                    self.recover_stale_leases()
                recovery_counter += 1

                # Dispatch available concurrency slots
                dispatched_any = False
                while len(in_flight) < self.concurrency and not self._stop_event.is_set():
                    slot_id = f"{self.base_worker_id}-s{len(in_flight)}-{uuid.uuid4().hex[:4]}"
                    # Peek claim on main poll loop only by spawning slot if queue likely non-empty,
                    # or directly check quickly inside pool
                    fut = executor.submit(self.process_one_slot, slot_id)
                    in_flight[fut] = slot_id
                    dispatched_any = True
                    # If single concurrency or queue may only have 1 item, allow poll wait after round
                    if len(in_flight) >= self.concurrency:
                        break

                wait_time = 0.05 if dispatched_any and any(f.done() for f in in_flight) else self.poll_interval
                self._stop_event.wait(timeout=wait_time)

            logger.info("Worker shutdown requested; awaiting %d in-flight task(s)...", len(in_flight))
            for fut in list(in_flight):
                try:
                    fut.result(timeout=self.lease_timeout)
                except Exception as exc:
                    logger.warning("Task failed while draining during shutdown: %s", exc)

        logger.info("Worker '%s' stopped cleanly.", self.base_worker_id)


def _install_signal_handlers(runner: WorkerRunner) -> None:
    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("Received signal %s; initiating graceful worker shutdown...", signum)
        runner.stop()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)


def main(argv: Optional[list[str]] = None) -> int:
    cfg = get_settings()
    setup_logging(debug=cfg.DEBUG)

    parser = argparse.ArgumentParser(description="IDP Background Processing Pipeline Worker")
    parser.add_argument("--concurrency", type=int, default=cfg.WORKER_CONCURRENCY, help="Worker thread concurrency")
    parser.add_argument("--poll-interval", type=float, default=cfg.JOB_POLL_INTERVAL_SECONDS, help="Polling interval (seconds)")
    parser.add_argument("--lease-timeout", type=float, default=cfg.JOB_LEASE_TIMEOUT_SECONDS, help="Job lease timeout (seconds)")
    parser.add_argument("--once", action="store_true", help="Process queued jobs until idle, then exit")
    args = parser.parse_args(argv)

    runner = WorkerRunner(
        concurrency=args.concurrency,
        poll_interval=args.poll_interval,
        lease_timeout=args.lease_timeout,
    )
    _install_signal_handlers(runner)

    try:
        if args.once:
            count = runner.run_until_idle()
            logger.info("Worker --once finished after processing %d job(s).", count)
        else:
            runner.run_forever()
    except KeyboardInterrupt:
        runner.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
