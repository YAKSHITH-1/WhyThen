import json
from unittest.mock import MagicMock, patch

from app.generation.llm import LLMClient, build_ollama_metrics
from scripts.benchmark_inference import compute_stats, percentile


def test_build_ollama_metrics_computes_tokens_per_second():
    payload = {
        "prompt_eval_count": 200,
        "prompt_eval_duration": 2_000_000_000,  # 2s -> 100 tok/s
        "eval_count": 50,
        "eval_duration": 5_000_000_000,  # 5s -> 10 tok/s
        "load_duration": 500_000_000,  # 500 ms
        "total_duration": 7_500_000_000,  # 7500 ms
    }
    m = build_ollama_metrics("llama3.2", payload, wall_ms=7600.0, ttft_ms=2150.5, streamed=True)

    assert m.provider == "ollama"
    assert m.model == "llama3.2"
    assert m.prompt_tokens == 200
    assert m.completion_tokens == 50
    assert m.prompt_eval_tok_per_sec == 100.0
    assert m.eval_tok_per_sec == 10.0
    assert m.load_ms == 500.0
    assert m.total_ms == 7500.0
    assert m.ttft_ms == 2150.5
    assert m.streamed is True


def test_build_ollama_metrics_handles_zero_durations():
    m = build_ollama_metrics("llama3.2", {}, wall_ms=123.45)
    assert m.prompt_eval_tok_per_sec == 0.0
    assert m.eval_tok_per_sec == 0.0
    assert m.total_ms == 123.45
    assert m.ttft_ms is None


def test_llm_client_streaming_captures_ttft_and_metrics():
    client = LLMClient()
    client.provider = "ollama"
    client.model = "llama3.2"
    client.ollama_url = "http://localhost:11434"

    stream_lines = [
        json.dumps({"response": "Hello ", "done": False}),
        json.dumps({"response": "world!", "done": False}),
        json.dumps({
            "response": "",
            "done": True,
            "prompt_eval_count": 40,
            "prompt_eval_duration": 1_000_000_000,
            "eval_count": 2,
            "eval_duration": 200_000_000,
            "load_duration": 0,
            "total_duration": 1_200_000_000,
        }),
    ]

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.iter_lines.return_value = iter(stream_lines)
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    mock_http = MagicMock()
    mock_http.stream.return_value = mock_resp
    mock_http.__enter__.return_value = mock_http
    mock_http.__exit__.return_value = False

    with patch("app.generation.llm.httpx.Client", return_value=mock_http):
        text, metrics = client.generate_with_metrics("sys", "usr", stream=True, options={"num_predict": 32})

    assert text == "Hello world!"
    assert metrics.streamed is True
    assert metrics.ttft_ms is not None and metrics.ttft_ms >= 0.0
    assert metrics.prompt_tokens == 40
    assert metrics.completion_tokens == 2
    assert metrics.eval_tok_per_sec == 10.0
    assert client.last_metrics == metrics


def test_llm_client_generate_remains_backward_compatible():
    client = LLMClient()
    client.provider = "mock"
    text = client.generate("sys", "Context Excerpts:\n[Excerpt c1] SQLite choice\nUser Question: SQLite?")
    assert isinstance(text, str)
    assert client.last_metrics is not None
    assert client.last_metrics.provider == "mock"


def test_compute_stats_and_percentile():
    assert percentile([10.0], 95) == 10.0
    stats = compute_stats([10.0, 20.0, 30.0, 40.0, 50.0])
    assert stats["min"] == 10.0
    assert stats["p50"] == 30.0
    assert stats["p95"] == 48.0
    assert stats["max"] == 50.0
    assert stats["mean"] == 30.0
