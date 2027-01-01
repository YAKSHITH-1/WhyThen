from dataclasses import asdict, dataclass, field
import json
import logging
import re
import time
from typing import Any, Dict, Generic, List, Optional, Tuple, Type, TypeVar
import httpx
from pydantic import BaseModel, ValidationError
from app.config import settings
from app.observability import log_event, metrics_registry

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


@dataclass
class LLMUsageMetrics:
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_eval_ms: float = 0.0
    eval_ms: float = 0.0
    load_ms: float = 0.0
    total_ms: float = 0.0
    ttft_ms: Optional[float] = None
    prompt_eval_tok_per_sec: float = 0.0
    eval_tok_per_sec: float = 0.0
    streamed: bool = False
    retries_used: int = 0
    schema_constrained: bool = False
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StructuredGenerationResult(Generic[T]):
    parsed: Optional[T]
    attempts: int
    repair_retries: int
    validation_errors: List[str] = field(default_factory=list)
    used_fallback: bool = False
    last_raw: str = ""
    metrics_history: List[LLMUsageMetrics] = field(default_factory=list)

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "attempts": self.attempts,
            "repair_retries": self.repair_retries,
            "schema_validated": self.parsed is not None,
            "used_fallback": self.used_fallback,
            "validation_errors": self.validation_errors,
        }


def extract_json_text(raw_output: str) -> str:
    """Extract JSON payload from plain text or fenced markdown code block."""
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_output, re.DOTALL)
    if match:
        return match.group(1).strip()
    stripped = raw_output.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    # Fallback: span from first '{' to last '}' if surrounded by chatter
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


def build_ollama_metrics(
    model: str,
    payload: Dict[str, Any],
    wall_ms: float,
    ttft_ms: Optional[float] = None,
    streamed: bool = False,
    retries_used: int = 0,
    schema_constrained: bool = False,
) -> LLMUsageMetrics:
    """Convert Ollama /api/generate telemetry (nanoseconds) into structured metrics."""
    prompt_tokens = int(payload.get("prompt_eval_count") or 0)
    completion_tokens = int(payload.get("eval_count") or 0)
    prompt_eval_ns = float(payload.get("prompt_eval_duration") or 0.0)
    eval_ns = float(payload.get("eval_duration") or 0.0)
    load_ns = float(payload.get("load_duration") or 0.0)
    total_ns = float(payload.get("total_duration") or 0.0)

    prompt_eval_ms = prompt_eval_ns / 1_000_000.0
    eval_ms = eval_ns / 1_000_000.0
    load_ms = load_ns / 1_000_000.0
    total_ms = (total_ns / 1_000_000.0) if total_ns > 0 else wall_ms

    prompt_tok_s = (prompt_tokens / (prompt_eval_ns / 1_000_000_000.0)) if prompt_eval_ns > 0 else 0.0
    eval_tok_s = (completion_tokens / (eval_ns / 1_000_000_000.0)) if eval_ns > 0 else 0.0

    return LLMUsageMetrics(
        provider="ollama",
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        prompt_eval_ms=round(prompt_eval_ms, 2),
        eval_ms=round(eval_ms, 2),
        load_ms=round(load_ms, 2),
        total_ms=round(total_ms, 2),
        ttft_ms=round(ttft_ms, 2) if ttft_ms is not None else None,
        prompt_eval_tok_per_sec=round(prompt_tok_s, 2),
        eval_tok_per_sec=round(eval_tok_s, 2),
        streamed=streamed,
        retries_used=retries_used,
        schema_constrained=schema_constrained,
    )


class LLMClient:
    def __init__(self):
        self.provider = settings.LLM_PROVIDER
        self.model = settings.LLM_MODEL
        self.ollama_url = settings.OLLAMA_BASE_URL
        self.openai_key = settings.OPENAI_API_KEY
        self.openai_url = settings.OPENAI_BASE_URL or "https://api.openai.com/v1"
        self.temperature = settings.LLM_TEMPERATURE
        self.seed = settings.LLM_SEED
        self.max_retries = settings.LLM_MAX_RETRIES
        self.schema_retries = settings.LLM_SCHEMA_RETRIES
        self.retry_backoff = settings.LLM_RETRY_BACKOFF_SECONDS
        self.last_metrics: Optional[LLMUsageMetrics] = None

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        text, _ = self.generate_with_metrics(system_prompt, user_prompt)
        return text

    def generate_with_metrics(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        stream: bool = False,
        options: Optional[Dict[str, Any]] = None,
        response_schema: Optional[Dict[str, Any]] = None,
        schema_name: str = "structured_output",
        max_retries: Optional[int] = None,
        timeout: float = 180.0,
    ) -> Tuple[str, LLMUsageMetrics]:
        effective_retries = self.max_retries if max_retries is None else max(0, max_retries)

        if self.provider == "ollama":
            text, metrics = self._call_ollama(
                system_prompt,
                user_prompt,
                stream=stream,
                options=options,
                response_schema=response_schema,
                max_retries=effective_retries,
                timeout=timeout,
            )
        elif self.provider == "openai":
            text, metrics = self._call_openai(
                system_prompt,
                user_prompt,
                response_schema=response_schema,
                schema_name=schema_name,
                max_retries=effective_retries,
                timeout=min(timeout, 120.0),
            )
        else:
            t0 = time.perf_counter()
            text = self._call_mock(system_prompt, user_prompt)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            metrics = LLMUsageMetrics(
                provider="mock",
                model="mock",
                total_ms=round(elapsed_ms, 2),
                schema_constrained=response_schema is not None,
            )

        self.last_metrics = metrics
        metrics_registry.record_llm_call(
            provider=metrics.provider,
            prompt_tokens=metrics.prompt_tokens,
            completion_tokens=metrics.completion_tokens,
            total_ms=metrics.total_ms,
            eval_tok_per_sec=metrics.eval_tok_per_sec,
            ttft_ms=metrics.ttft_ms,
            retries_used=metrics.retries_used,
            error=metrics.error,
        )
        log_event(
            logger,
            "llm_generate",
            level=logging.WARNING if metrics.error else logging.INFO,
            provider=metrics.provider,
            model=metrics.model,
            prompt_tokens=metrics.prompt_tokens,
            completion_tokens=metrics.completion_tokens,
            total_ms=metrics.total_ms,
            ttft_ms=metrics.ttft_ms,
            eval_tok_per_sec=metrics.eval_tok_per_sec,
            retries_used=metrics.retries_used,
            schema_constrained=metrics.schema_constrained,
            error=metrics.error,
        )
        return text, metrics

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[T],
        *,
        max_schema_retries: Optional[int] = None,
        max_transport_retries: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
        timeout: float = 180.0,
    ) -> StructuredGenerationResult[T]:
        """
        Enforce deterministic JSON schema output with bounded validation-feedback retries.
        Never raises on malformed LLM output; reports used_fallback=True after exhaustion.
        """
        schema = schema_model.model_json_schema()
        allowed_schema_retries = (
            self.schema_retries if max_schema_retries is None else max(0, max_schema_retries)
        )
        validation_errors: List[str] = []
        metrics_history: List[LLMUsageMetrics] = []
        current_prompt = user_prompt
        last_raw = ""
        attempts = 0

        for attempt in range(allowed_schema_retries + 1):
            attempts = attempt + 1
            raw_output, metrics = self.generate_with_metrics(
                system_prompt,
                current_prompt,
                stream=False,
                options=options,
                response_schema=schema,
                schema_name=schema_model.__name__,
                max_retries=max_transport_retries,
                timeout=timeout,
            )
            last_raw = raw_output
            metrics_history.append(metrics)

            # Do not burn schema-repair attempts when the backend daemon itself failed
            if metrics.error:
                validation_errors.append(f"Transport error: {metrics.error}")
                break

            # Mock provider cannot self-repair schema output; fall back immediately
            if metrics.provider == "mock":
                validation_errors.append("Mock provider does not generate schema-constrained JSON.")
                break

            json_text = extract_json_text(raw_output)
            try:
                data = json.loads(json_text)
                parsed = schema_model.model_validate(data)
                metrics_registry.record_structured_outcome(
                    validated=True,
                    used_fallback=False,
                    repair_retries=attempt,
                )
                log_event(
                    logger,
                    "structured_generation_validated",
                    schema=schema_model.__name__,
                    attempts=attempts,
                    repair_retries=attempt,
                )
                return StructuredGenerationResult(
                    parsed=parsed,
                    attempts=attempts,
                    repair_retries=attempt,
                    validation_errors=validation_errors,
                    used_fallback=False,
                    last_raw=last_raw,
                    metrics_history=metrics_history,
                )
            except (json.JSONDecodeError, ValidationError) as exc:
                err_msg = f"Attempt {attempts} failed {type(exc).__name__}: {exc}"
                validation_errors.append(err_msg)
                log_event(
                    logger,
                    "structured_generation_retry",
                    level=logging.WARNING,
                    schema=schema_model.__name__,
                    attempt=attempts,
                    max_attempts=allowed_schema_retries + 1,
                    error_type=type(exc).__name__,
                )
                if attempt < allowed_schema_retries:
                    current_prompt = (
                        f"{user_prompt}\n\n"
                        f"Your previous response did not satisfy the required JSON schema.\n"
                        f"Error:\n{exc}\n\n"
                        f"Respond with ONLY valid JSON strictly matching this schema:\n"
                        f"{json.dumps(schema)}"
                    )

        metrics_registry.record_structured_outcome(
            validated=False,
            used_fallback=True,
            repair_retries=max(0, attempts - 1),
        )
        return StructuredGenerationResult(
            parsed=None,
            attempts=attempts,
            repair_retries=max(0, attempts - 1),
            validation_errors=validation_errors,
            used_fallback=True,
            last_raw=last_raw,
            metrics_history=metrics_history,
        )

    def _build_ollama_options(self, caller_options: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        opts: Dict[str, Any] = {
            "temperature": self.temperature,
            "seed": self.seed,
        }
        if caller_options:
            opts.update(caller_options)
        return opts

    def _call_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        stream: bool = False,
        options: Optional[Dict[str, Any]] = None,
        response_schema: Optional[Dict[str, Any]] = None,
        max_retries: int = 0,
        timeout: float = 180.0,
    ) -> Tuple[str, LLMUsageMetrics]:
        url = f"{self.ollama_url.rstrip('/')}/api/generate"
        payload: Dict[str, Any] = {
            "model": self.model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": stream,
            "options": self._build_ollama_options(options),
        }
        if response_schema is not None:
            payload["format"] = response_schema

        last_error: Optional[Exception] = None
        retries_used = 0
        t0_all = time.perf_counter()

        for attempt in range(max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout) as client:
                    if stream:
                        chunks = []
                        final_data: Dict[str, Any] = {}
                        ttft_ms: Optional[float] = None
                        with client.stream("POST", url, json=payload) as res:
                            if res.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
                                retries_used += 1
                                time.sleep(self.retry_backoff * (2 ** attempt))
                                continue
                            res.raise_for_status()
                            for line in res.iter_lines():
                                if not line:
                                    continue
                                data = json.loads(line)
                                piece = data.get("response", "")
                                if piece:
                                    if ttft_ms is None:
                                        ttft_ms = (time.perf_counter() - t0) * 1000.0
                                    chunks.append(piece)
                                if data.get("done"):
                                    final_data = data
                                    break
                        wall_ms = (time.perf_counter() - t0) * 1000.0
                        metrics = build_ollama_metrics(
                            model=self.model,
                            payload=final_data,
                            wall_ms=wall_ms,
                            ttft_ms=ttft_ms,
                            streamed=True,
                            retries_used=retries_used,
                            schema_constrained=response_schema is not None,
                        )
                        return "".join(chunks), metrics

                    res = client.post(url, json=payload)
                    if res.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
                        retries_used += 1
                        time.sleep(self.retry_backoff * (2 ** attempt))
                        continue
                    res.raise_for_status()
                    wall_ms = (time.perf_counter() - t0) * 1000.0
                    data = res.json()
                    metrics = build_ollama_metrics(
                        model=self.model,
                        payload=data,
                        wall_ms=wall_ms,
                        streamed=False,
                        retries_used=retries_used,
                        schema_constrained=response_schema is not None,
                    )
                    return data.get("response", ""), metrics
            except httpx.ConnectError as exc:
                last_error = exc
                break  # Daemon is unreachable locally; fail fast to fallback
            except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.TransportError) as exc:
                last_error = exc
                should_retry = (
                    attempt < max_retries
                    and (
                        isinstance(exc, (httpx.TimeoutException, httpx.TransportError))
                        or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in _RETRYABLE_STATUS_CODES)
                    )
                )
                if should_retry:
                    retries_used += 1
                    time.sleep(self.retry_backoff * (2 ** attempt))
                    continue
                break
            except Exception as exc:
                last_error = exc
                break

        wall_ms = (time.perf_counter() - t0_all) * 1000.0
        metrics = LLMUsageMetrics(
            provider="ollama",
            model=self.model,
            total_ms=round(wall_ms, 2),
            streamed=stream,
            retries_used=retries_used,
            schema_constrained=response_schema is not None,
            error=str(last_error),
        )
        fallback = (
            f"[Note: Local Ollama daemon at {self.ollama_url} was unreachable: {last_error}. "
            f"Falling back to grounded extraction]\n\n"
            + self._call_mock(system_prompt, user_prompt)
        )
        return fallback, metrics

    def _call_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_schema: Optional[Dict[str, Any]] = None,
        schema_name: str = "structured_output",
        max_retries: int = 0,
        timeout: float = 60.0,
    ) -> Tuple[str, LLMUsageMetrics]:
        url = f"{self.openai_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.openai_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "seed": self.seed,
        }
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": response_schema,
                },
            }

        last_error: Optional[Exception] = None
        retries_used = 0
        t0_all = time.perf_counter()

        for attempt in range(max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout) as client:
                    res = client.post(url, headers=headers, json=payload)
                    if res.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
                        retries_used += 1
                        time.sleep(self.retry_backoff * (2 ** attempt))
                        continue
                    res.raise_for_status()
                    wall_ms = (time.perf_counter() - t0) * 1000.0
                    data = res.json()
                    usage = data.get("usage") or {}
                    prompt_tokens = int(usage.get("prompt_tokens") or 0)
                    completion_tokens = int(usage.get("completion_tokens") or 0)
                    eval_tok_s = (completion_tokens / (wall_ms / 1000.0)) if wall_ms > 0 else 0.0
                    metrics = LLMUsageMetrics(
                        provider="openai",
                        model=self.model,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_ms=round(wall_ms, 2),
                        eval_tok_per_sec=round(eval_tok_s, 2),
                        retries_used=retries_used,
                        schema_constrained=response_schema is not None,
                    )
                    return data["choices"][0]["message"]["content"], metrics
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_error = exc
                should_retry = (
                    attempt < max_retries
                    and (
                        isinstance(exc, (httpx.TimeoutException, httpx.TransportError))
                        or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in _RETRYABLE_STATUS_CODES)
                    )
                )
                if should_retry:
                    retries_used += 1
                    time.sleep(self.retry_backoff * (2 ** attempt))
                    continue
                break
            except Exception as exc:
                last_error = exc
                break

        wall_ms = (time.perf_counter() - t0_all) * 1000.0
        metrics = LLMUsageMetrics(
            provider="openai",
            model=self.model,
            total_ms=round(wall_ms, 2),
            retries_used=retries_used,
            schema_constrained=response_schema is not None,
            error=str(last_error),
        )
        return f"Error contacting API: {last_error}", metrics

    def _call_mock(self, system_prompt: str, user_prompt: str) -> str:
        """Deterministic fallback when no LLM is available, ensuring grounding and honest citations."""
        if "Context Excerpts:" in user_prompt:
            parts = user_prompt.split("Context Excerpts:")[1].split("User Question:")
            excerpts_part = parts[0]
            question_part = parts[1].strip() if len(parts) > 1 else ""

            q_words = [w.lower() for w in re.findall(r"\b[A-Za-z0-9_-]{3,}\b", question_part)]
            stopwords = {
                "what", "when", "where", "which", "who", "whom", "whose", "why",
                "how", "did", "the", "and", "for", "with", "about", "your", "our",
                "are", "was", "were", "you", "not", "have", "had",
            }
            meaningful_words = [w for w in q_words if w not in stopwords]

            excerpts_lower = excerpts_part.lower()
            overlap = [w for w in meaningful_words if w in excerpts_lower]

            if not overlap:
                return "Based on your notes, no supporting record or explanation was found."

            chunk_matches = re.findall(r"\[Excerpt ([^\s|\]]+)", excerpts_part)
            if not chunk_matches:
                return "Based on your notes, no supporting record or explanation was found."

            first_chunk_id = chunk_matches[0]
            return (
                f"According to your recorded notes [{first_chunk_id}], "
                f"the relevant decision and details regarding {', '.join(overlap[:3])} were documented. "
                f"Refer to the cited excerpts for the complete context."
            )

        return "Based on your notes, no supporting record or explanation was found."


llm_client = LLMClient()
