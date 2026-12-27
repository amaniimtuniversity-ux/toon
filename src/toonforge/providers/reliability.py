"""Retries, rate limits, circuit breaking, timeouts, and call provenance."""

from __future__ import annotations

import json
import random
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar, cast

from toonforge.config.secrets import redact, redact_text
from toonforge.core.errors import CircuitOpenError, ProviderError, RateLimitError
from toonforge.core.events import EventBus
from toonforge.core.ids import new_id
from toonforge.core.models import Capability, ProviderCall, ProviderSpec

T = TypeVar("T")


def utcnow() -> datetime:
    "Perform the utcnow operation."
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class RetryPolicy:
    "Public contract for RetryPolicy."

    max_retries: int = 3
    base_seconds: float = 0.25
    max_seconds: float = 30.0
    jitter: bool = True

    def delay(self, attempt: int, *, rng: random.Random | None = None) -> float:
        "Perform the delay operation."
        if attempt < 0:
            raise ValueError("attempt must be non-negative")
        delay = min(self.max_seconds, self.base_seconds * (2**attempt))
        if self.jitter:
            delay *= (rng or random).random()
        return delay


class TokenBucket:
    """A thread-safe token bucket scoped to one provider/user pair."""

    def __init__(
        self, requests_per_minute: float, burst: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.rate = requests_per_minute / 60.0
        self.capacity = float(burst)
        self.tokens = self.capacity
        self.clock = clock
        self.updated = clock()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        "Perform the acquire operation."
        with self.lock:
            now = self.clock()
            self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            if self.tokens < 1:
                raise RateLimitError("Provider rate limit reached")
            self.tokens -= 1


class CircuitBreaker:
    """Close after failures, open temporarily, then allow one probe."""

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self.clock = clock
        self.failures = 0
        self.opened_at: float | None = None
        self.half_open = False
        self.lock = threading.Lock()

    def before_call(self) -> None:
        "Perform the before call operation."
        with self.lock:
            if self.opened_at is None:
                return
            if self.clock() - self.opened_at < self.recovery_seconds:
                raise CircuitOpenError("Provider circuit breaker is open")
            self.half_open = True

    def record_success(self) -> None:
        "Perform the record success operation."
        with self.lock:
            self.failures = 0
            self.opened_at = None
            self.half_open = False

    def record_failure(self) -> None:
        "Perform the record failure operation."
        with self.lock:
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = self.clock()
                self.half_open = False


class ProviderRunner:
    """Execute provider operations with bounded retries and automatic fallback."""

    def __init__(
        self,
        *,
        events: EventBus | None = None,
        retry: RetryPolicy | None = None,
        timeout_seconds: float = 120.0,
        call_log: Path | None = None,
        clock: Callable[[], datetime] = utcnow,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.events = events or EventBus()
        self.retry = retry or RetryPolicy()
        self.timeout_seconds = timeout_seconds
        self.call_log = call_log
        self.clock = clock
        self.sleeper = sleeper
        self._buckets: dict[tuple[str, str], TokenBucket] = {}
        self._breakers: dict[tuple[str, str], CircuitBreaker] = {}
        self._idempotent: dict[tuple[str, str, str], Any] = {}
        self._idempotency_lock = threading.Lock()
        self._rng = random.Random(7)

    def _bucket(self, spec: ProviderSpec, user_id: str) -> TokenBucket:
        key = (spec.name, user_id)
        if key not in self._buckets:
            self._buckets[key] = TokenBucket(
                spec.rate_limit.requests_per_minute, spec.rate_limit.burst
            )
        return self._buckets[key]

    def _breaker(self, spec: ProviderSpec, user_id: str) -> CircuitBreaker:
        key = (spec.name, user_id)
        if key not in self._breakers:
            self._breakers[key] = CircuitBreaker()
        return self._breakers[key]

    def _record(self, call: ProviderCall) -> None:
        if not self.call_log:
            return
        self.call_log.parent.mkdir(parents=True, exist_ok=True)
        with self.call_log.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(call.model_dump(mode="json"), ensure_ascii=False, default=str) + "\n"
            )

    def execute(
        self,
        capability: Capability,
        specs: Sequence[ProviderSpec],
        operation: Callable[[str], T],
        *,
        user_id: str = "solo",
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        asset_id: str | None = None,
        input_hash: str | None = None,
    ) -> T:
        """Try feasible providers with optional idempotent replay and provenance."""
        if not specs:
            raise ProviderError(f"No providers available for {capability.value}")
        replay_key = (user_id, capability.value, idempotency_key) if idempotency_key else None
        if replay_key is not None:
            with self._idempotency_lock:
                if replay_key in self._idempotent:
                    return cast(T, self._idempotent[replay_key])
        last_error: Exception | None = None
        fallback_from: str | None = None
        for spec in specs:
            breaker = self._breaker(spec, user_id)
            try:
                breaker.before_call()
                self._bucket(spec, user_id).acquire()
            except (CircuitOpenError, RateLimitError) as exc:
                last_error = exc
                fallback_from = spec.name
                self.events.publish(
                    "provider.fallback",
                    {"from": spec.name, "reason": redact_text(str(exc))},
                )
                continue
            for attempt in range(self.retry.max_retries + 1):
                started = self.clock()
                try:
                    # A worker thread lets us enforce a timeout even for a
                    # blocking third-party SDK call.
                    executor = ThreadPoolExecutor(max_workers=1)
                    future = executor.submit(operation, spec.name)
                    try:
                        value = future.result(timeout=self.timeout_seconds)
                    except FutureTimeoutError as exc:
                        future.cancel()
                        executor.shutdown(wait=False, cancel_futures=True)
                        raise ProviderError(f"Provider timeout: {spec.name}") from exc
                    except Exception:
                        executor.shutdown(wait=True, cancel_futures=True)
                        raise
                    else:
                        executor.shutdown(wait=True)
                    breaker.record_success()
                    call = ProviderCall(
                        id=new_id("call"),
                        capability=capability,
                        provider=spec.name,
                        model=spec.version,
                        user_id=user_id,
                        status="succeeded",
                        started_at=started,
                        finished_at=self.clock(),
                        duration_ms=(self.clock() - started).total_seconds() * 1000,
                        asset_id=asset_id,
                        idempotency_key=idempotency_key,
                        input_hash=input_hash,
                        attempt=attempt + 1,
                        fallback_from=fallback_from,
                        metadata=redact(metadata or {}),
                    )
                    if replay_key is not None:
                        with self._idempotency_lock:
                            self._idempotent[replay_key] = value
                    self._record(call)
                    self.events.publish("provider.call", call.model_dump(mode="json"))
                    return value
                except Exception as exc:  # provider SDK exceptions are normalized here
                    last_error = exc
                    breaker.record_failure()
                    call = ProviderCall(
                        id=new_id("call"),
                        capability=capability,
                        provider=spec.name,
                        model=spec.version,
                        user_id=user_id,
                        status="failed",
                        started_at=started,
                        finished_at=self.clock(),
                        error=redact_text(str(exc)),
                        asset_id=asset_id,
                        idempotency_key=idempotency_key,
                        input_hash=input_hash,
                        attempt=attempt + 1,
                        fallback_from=fallback_from,
                        metadata=redact(metadata or {}),
                    )
                    self._record(call)
                    if attempt < self.retry.max_retries:
                        self.sleeper(self.retry.delay(attempt, rng=self._rng))
            fallback_from = spec.name
            self.events.publish(
                "provider.fallback",
                {"from": spec.name, "reason": redact_text(str(last_error))},
            )
            # Try the next provider after this one is exhausted.
        raise ProviderError(
            f"All providers failed for {capability.value}: {redact_text(str(last_error))}"
        )


class ModelManager:
    """Lazy model loading with an LRU memory budget and explicit unloading."""

    def __init__(self, memory_budget_bytes: int) -> None:
        if memory_budget_bytes <= 0:
            raise ValueError("Memory budget must be positive")
        self.memory_budget_bytes = memory_budget_bytes
        self._loaded: dict[str, tuple[Any, int]] = {}
        self._used: deque[str] = deque()

    def acquire(self, name: str, loader: Callable[[], tuple[Any, int]]) -> Any:
        "Perform the acquire operation."
        if name in self._loaded:
            value, _ = self._loaded[name]
            self._used.remove(name)
            self._used.append(name)
            return value
        value, size = loader()
        if size > self.memory_budget_bytes:
            raise ProviderError(f"Model {name} exceeds memory budget")
        while (
            self._loaded
            and sum(item[1] for item in self._loaded.values()) + size > self.memory_budget_bytes
        ):
            oldest = self._used[0]
            # Eviction is an explicit lifecycle operation: release SDK resources
            # before dropping the last reference to the model.
            self.unload(oldest)
        self._loaded[name] = (value, size)
        self._used.append(name)
        return value

    def unload(self, name: str) -> None:
        "Perform the unload operation."
        value, _ = self._loaded.pop(name, (None, 0))
        if value is not None:
            for method_name in ("unload", "close"):
                method = getattr(value, method_name, None)
                if callable(method):
                    method()
                    break
        if name in self._used:
            self._used.remove(name)

    def loaded(self) -> list[str]:
        "Perform the loaded operation."
        return list(self._used)
