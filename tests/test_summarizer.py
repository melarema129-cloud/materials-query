"""Summarizer determinism and hallucination-guard tests."""

from types import SimpleNamespace

from agent.summarizer import (
    ZERO_RESULT_MESSAGE,
    build_deterministic_summary,
    build_summary_prompt_payload,
    summarize_results,
)
from tools.mp_client import QueryStats


class FakeCompletions:
    def __init__(self, text: str):
        self.text = text
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        message = SimpleNamespace(content=self.text, tool_calls=None)
        choice = SimpleNamespace(message=message)
        return SimpleNamespace(choices=[choice])


class FakeClient:
    def __init__(self, text: str):
        self.chat = SimpleNamespace(completions=FakeCompletions(text))


def _stats(**overrides) -> QueryStats:
    payload = dict(
        total_matched=6,
        sampled_count=6,
        returned_count=6,
        is_truncated=False,
        band_gap_mean=1.225,
        band_gap_values=[1.20, 1.30, 1.15, 1.40, 1.25, 1.05],
        most_stable_formula="Li2S",
        most_stable_formation_energy=-1.512,
    )
    payload.update(overrides)
    return QueryStats(**payload)


def test_zero_result_fixed_message_does_not_call_llm():
    client = FakeClient("should not be used")
    stats = QueryStats(
        total_matched=0,
        sampled_count=0,
        returned_count=0,
        band_gap_mean=None,
        band_gap_values=[],
        most_stable_formula=None,
        most_stable_formation_energy=None,
    )
    summary = summarize_results(stats, llm_client=client, request_id="sum-0")
    assert summary == ZERO_RESULT_MESSAGE
    assert "放宽" in summary or "晶系" in summary
    assert client.chat.completions.calls == []


def test_deterministic_template_contains_python_stats():
    stats = _stats()
    summary = summarize_results(stats, llm_client=None, request_id="sum-template")
    assert summary == build_deterministic_summary(stats)
    assert "6" in summary
    assert "1.23" in summary or "1.22" in summary
    assert "Li2S" in summary
    assert "-1.512" in summary


def test_prompt_payload_only_exposes_allowed_fields():
    stats = _stats(is_truncated=True, sampled_count=6, total_matched=20)
    payload = build_summary_prompt_payload(stats)
    assert set(payload) == {
        "total_matched",
        "band_gap_mean",
        "most_stable_formula",
        "most_stable_formation_energy",
        "sampled_count",
    }
    stats2 = _stats()
    payload2 = build_summary_prompt_payload(stats2)
    assert "sampled_count" not in payload2


def test_llm_hallucination_guard_falls_back_when_numbers_or_formula_change():
    stats = _stats()
    bad_client = FakeClient("共找到 99 条材料，最稳定的是 Fakeite（0.000 eV/atom）。")
    summary = summarize_results(stats, llm_client=bad_client, request_id="sum-guard")
    assert summary == build_deterministic_summary(stats)
    assert "Fakeite" not in summary
    assert "99" not in summary


def test_llm_polish_accepted_when_numbers_and_formula_match():
    stats = _stats()
    good = "共找到 6 条材料，平均带隙 1.23 eV，形成能最稳定的是 Li2S（-1.512 eV/atom）。"
    # 1.225 rounds to 1.23 with .2f; verification should accept formatted mean.
    client = FakeClient(good)
    summary = summarize_results(stats, llm_client=client, request_id="sum-llm")
    assert "Li2S" in summary
    assert "6" in summary
