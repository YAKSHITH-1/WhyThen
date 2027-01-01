import json
from unittest.mock import MagicMock, patch

import httpx
import pytest
from pydantic import ValidationError

from app.decisions.timeline import DecisionTimelineBuilder
from app.generation.llm import LLMClient, LLMUsageMetrics, extract_json_text
from app.observability import metrics_registry
from app.schemas.chunk import ChunkRecord
from app.schemas.decision import LLMDecisionTimelineOutput


def _valid_timeline_json(relation: str = "supersedes") -> str:
    return json.dumps({
        "topic": "Database Choice",
        "summary": "Moved from pure similarity to temporal reranking.",
        "timeline": [
            {
                "event_date": "2026-07-25",
                "decision": "Adopted temporal reranking.",
                "chosen_option": "TemporalReranker",
                "rationale": "Date context prevents stale answers.",
                "status_or_relation": relation,
                "citation_ids": ["c1"],
            }
        ],
        "unresolved_questions": [],
    })


def _sample_chunk() -> ChunkRecord:
    return ChunkRecord(
        id="c1",
        document_id="d1",
        chunk_index=0,
        heading="## Supersedes: Static Similarity Reranking",
        text="We decided to supersede pure similarity ranking with temporal reranking.",
        event_date="2026-07-25",
        source_path="sample_notes/2026-07-25_temporal_reranking.md",
        title="Temporal Reranking ADR",
    )


def test_strict_schema_rejects_invalid_relation_date_and_extra_keys():
    # Invalid enum value
    with pytest.raises(ValidationError):
        LLMDecisionTimelineOutput.model_validate(json.loads(_valid_timeline_json(relation="updated")))

    # Invalid date format
    bad_date = json.loads(_valid_timeline_json())
    bad_date["timeline"][0]["event_date"] = "July 25, 2026"
    with pytest.raises(ValidationError):
        LLMDecisionTimelineOutput.model_validate(bad_date)

    # Extra unexpected field (extra="forbid")
    extra_key = json.loads(_valid_timeline_json())
    extra_key["unexpected"] = True
    with pytest.raises(ValidationError):
        LLMDecisionTimelineOutput.model_validate(extra_key)


def test_extract_json_text_handles_fences_and_chatter():
    fenced = f"Here you go:\n```json\n{_valid_timeline_json()}\n```\nDone."
    assert json.loads(extract_json_text(fenced))["topic"] == "Database Choice"


def test_ollama_payload_includes_deterministic_options_and_json_schema():
    client = LLMClient()
    client.provider = "ollama"
    client.model = "llama3.2"
    client.temperature = 0.0
    client.seed = 42

    captured_payloads = []

    def fake_post(url, json=None):
        captured_payloads.append(json)
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "response": _valid_timeline_json(),
            "prompt_eval_count": 100,
            "prompt_eval_duration": 1_000_000_000,
            "eval_count": 50,
            "eval_duration": 5_000_000_000,
            "load_duration": 0,
            "total_duration": 6_000_000_000,
        }
        return resp

    mock_http = MagicMock()
    mock_http.post.side_effect = fake_post
    mock_http.__enter__.return_value = mock_http
    mock_http.__exit__.return_value = False

    with patch("app.generation.llm.httpx.Client", return_value=mock_http):
        res = client.generate_structured("sys", "usr", LLMDecisionTimelineOutput)

    assert res.parsed is not None
    assert res.attempts == 1
    assert res.repair_retries == 0
    assert res.used_fallback is False
    payload = captured_payloads[0]
    assert payload["options"]["temperature"] == 0.0
    assert payload["options"]["seed"] == 42
    assert payload["format"] == LLMDecisionTimelineOutput.model_json_schema()


def test_generate_structured_repairs_malformed_json_and_validation_error():
    metrics_registry.reset()
    client = LLMClient()
    client.provider = "ollama"
    client.schema_retries = 2

    responses = [
        ("not valid json {{{", LLMUsageMetrics(provider="ollama", model="llama3.2")),
        (_valid_timeline_json(relation="updated"), LLMUsageMetrics(provider="ollama", model="llama3.2")),
        (_valid_timeline_json(relation="supersedes"), LLMUsageMetrics(provider="ollama", model="llama3.2")),
    ]
    seen_prompts = []

    def fake_gen(sys_p, usr_p, **kwargs):
        seen_prompts.append(usr_p)
        return responses.pop(0)

    with patch.object(client, "generate_with_metrics", side_effect=fake_gen):
        res = client.generate_structured("sys", "initial prompt", LLMDecisionTimelineOutput)

    assert res.parsed is not None
    assert res.attempts == 3
    assert res.repair_retries == 2
    assert len(res.validation_errors) == 2
    assert "JSONDecodeError" in res.validation_errors[0]
    assert "ValidationError" in res.validation_errors[1]
    assert "did not satisfy the required JSON schema" in seen_prompts[1]
    assert "status_or_relation" in seen_prompts[2]

    so = metrics_registry.snapshot()["structured_output"]
    assert so["schema_validated"] == 1
    assert so["repair_retries_total"] == 2
    assert so["fallbacks_used"] == 0


def test_timeline_builder_falls_back_after_exhausting_schema_retries():
    metrics_registry.reset()
    client = LLMClient()
    client.provider = "ollama"
    client.schema_retries = 1

    bad = ("still bad json", LLMUsageMetrics(provider="ollama", model="llama3.2"))
    with patch.object(client, "generate_with_metrics", side_effect=[bad, bad]):
        builder = DecisionTimelineBuilder(client=client)
        timeline = builder.build_timeline("Temporal Reranking", [_sample_chunk()])

    assert builder.last_generation_metadata["used_fallback"] is True
    assert builder.last_generation_metadata["attempts"] == 2
    assert len(timeline.timeline) == 1
    assert timeline.timeline[0].status_or_relation == "supersedes"


def test_transport_retry_recovers_from_transient_503():
    client = LLMClient()
    client.provider = "ollama"
    client.retry_backoff = 0.0

    resp_503 = MagicMock()
    resp_503.status_code = 503

    resp_ok = MagicMock()
    resp_ok.status_code = 200
    resp_ok.raise_for_status.return_value = None
    resp_ok.json.return_value = {
        "response": "recovered",
        "prompt_eval_count": 10,
        "prompt_eval_duration": 100_000_000,
        "eval_count": 2,
        "eval_duration": 200_000_000,
        "load_duration": 0,
        "total_duration": 300_000_000,
    }

    mock_http = MagicMock()
    mock_http.post.side_effect = [resp_503, resp_ok]
    mock_http.__enter__.return_value = mock_http
    mock_http.__exit__.return_value = False

    with patch("app.generation.llm.httpx.Client", return_value=mock_http):
        text, metrics = client.generate_with_metrics("sys", "usr", max_retries=2)

    assert text == "recovered"
    assert metrics.retries_used == 1
    assert metrics.error is None


def test_generate_structured_stops_immediately_on_transport_error():
    client = LLMClient()
    client.provider = "ollama"
    client.schema_retries = 2

    mock_http = MagicMock()
    mock_http.post.side_effect = httpx.ConnectError("Connection refused")
    mock_http.__enter__.return_value = mock_http
    mock_http.__exit__.return_value = False

    with patch("app.generation.llm.httpx.Client", return_value=mock_http):
        res = client.generate_structured("sys", "usr", LLMDecisionTimelineOutput)

    assert res.parsed is None
    assert res.used_fallback is True
    assert res.attempts == 1
    assert "Transport error" in res.validation_errors[0]
