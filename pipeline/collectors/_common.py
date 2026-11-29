"""Shared request, archive and reporting utilities for external collectors."""

from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_RETRY_WAIT = 60


class RequestError(Exception):
    """The request failed after applying the client's retry policy."""


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def artifact_path(path):
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


@contextmanager
def dataset_lock(raw_dir, *, name="Wikidata dataset"):
    """Serialize collection and consolidation commands sharing the archive."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    with (raw_dir / ".dataset.lock").open("a+b") as stream:
        # The OS releases this advisory lock if the process exits.
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError(f"Another {name} command is running.") from exc
        yield


@contextmanager
def atomic_output(path, *, binary=False):
    """Publish a complete file with a same-directory atomic replacement."""
    options = {} if binary else {"encoding": "utf-8", "newline": ""}
    with NamedTemporaryFile(mode="wb" if binary else "w", dir=path.parent,
                            prefix=".wikidata-", suffix=".tmp", delete=False,
                            **options) as stream:
        temporary = Path(stream.name)
        try:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def write_json(path, document):
    with atomic_output(path) as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def field_completeness(records, fields):
    count = len(records)
    result = {}
    for field in fields:
        present = sum(bool(record[field]) for record in records.values())
        result[field] = {"present": present, "missing": count - present,
                         "percent": round(100 * present / count, 2) if count else None}
    return result


def retry_after_seconds(header):
    """Read either form of the HTTP Retry-After header."""
    if not header:
        return 0
    header = header.strip()
    try:
        if header.isascii() and header.isdecimal():
            return int(header)
        retry_at = parsedate_to_datetime(header)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0, (retry_at - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return 0


class HttpClient:
    """Sequential HTTP requests with bounded retries and response sizes."""

    def __init__(self, *, user_agent, timeout=25, retries=2, interval=2,
                 opener=urlopen, sleep=time.sleep, clock=time.monotonic,
                 max_response_bytes=MAX_RESPONSE_BYTES):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if not math.isfinite(interval) or interval < 0 or not 0 <= retries <= 4:
            raise ValueError("interval must be finite and nonnegative and retries must be 0–4")
        self.user_agent = user_agent
        self.timeout = timeout
        self.retries = retries
        self.interval = interval
        self.opener = opener
        self.sleep = sleep
        self.clock = clock
        if max_response_bytes < 1:
            raise ValueError("response size limit must be positive")
        self.max_response_bytes = max_response_bytes
        self.next_request = 0
        self.attempt_count = 0
        self.request_errors = []

    def request(self, request, *, stage):
        request.add_header("User-Agent", self.user_agent)
        for attempt in range(self.retries + 1):
            delay = self.next_request - self.clock()
            if delay > 0:
                self.sleep(delay)
            self.attempt_count += 1
            wait_hint = 0
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    body = response.read(self.max_response_bytes + 1)
            except HTTPError as exc:
                status = exc.code
                wait_hint = retry_after_seconds(exc.headers.get("Retry-After")) if exc.headers else 0
                exc.close()
                retryable = status == 429 or 500 <= status < 600
                reason = f"HTTP {status}"
            except (OSError, HTTPException) as exc:
                retryable = True
                reason = f"{type(exc).__name__}: {exc}"
            else:
                self.next_request = self.clock() + self.interval
                if len(body) > self.max_response_bytes:
                    raise RequestError(f"Response exceeded the {self.max_response_bytes}-byte size limit.")
                return body

            wait = max(2 ** attempt, wait_hint)
            will_retry = retryable and attempt < self.retries and wait <= MAX_RETRY_WAIT
            self.request_errors.append({
                "stage": stage, "attempt": attempt + 1, "error": reason,
                "retrying": will_retry,
            })
            if not will_retry:
                if retryable and wait_hint > MAX_RETRY_WAIT:
                    reason += f" (Retry-After exceeds {MAX_RETRY_WAIT}s wait limit)"
                raise RequestError(reason)
            self.next_request = self.clock() + max(self.interval, wait)
