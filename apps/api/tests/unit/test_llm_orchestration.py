"""Unit tests for services.llm_orchestration (SPEC-ROUTE-001 R2).

Uses a mock ``llm_call`` injected into ``call_llm_for_reasons`` so no real
network calls are made. Fixture payloads live in
tests/fixtures/llm_responses/*.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from models.route import RankedCandidateStore
from models.store import Category, Corridor, ScoreBreakdown
from services.llm_orchestration import (
    REASON_GENERATION_TEMPERATURE,
    SYSTEM_PROMPT_TEMPLATE,
    call_llm_for_reasons,
    render_system_prompt,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "llm_responses"


def load_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def make_ranked_store(store_id: str = "STORE_014") -> RankedCandidateStore:
    return RankedCandidateStore(
        store_id=store_id,
        name="영일대 브레드하우스",
        category=Category.BAKERY,
        distance_m=420.0,
        eta_walk_min=6,
        tags=["sea view", "local bakery"],
        review_score=4.6,
        closed=False,
        corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
        score_breakdown=ScoreBreakdown(
            proximity=0.9,
            dwell_fit=0.7,
            category_diversity=0.6,
            travel_friction=0.85,
            review_quality=0.8,
        ),
    )


class TestRenderSystemPrompt:
    def test_substitutes_all_context_variables(self):
        stores = [make_ranked_store()]

        rendered = render_system_prompt(
            tourist_spot="스페이스워크",
            corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE",
            time_of_day="14:30",
            theme_preference=["sea view", "local bakery"],
            ranked_candidate_stores=stores,
        )

        assert "스페이스워크" in rendered
        assert "CORRIDOR_01_SPACEWALK_YEONGILDAE" in rendered
        assert "14:30" in rendered
        assert "STORE_014" in rendered
        assert "No Hallucination" in rendered

    def test_template_placeholders_are_all_consumed(self):
        # Ensure SYSTEM_PROMPT_TEMPLATE only uses the 5 documented placeholders.
        import string

        formatter = string.Formatter()
        field_names = {
            field_name
            for _, field_name, _, _ in formatter.parse(SYSTEM_PROMPT_TEMPLATE)
            if field_name
        }
        assert field_names == {
            "tourist_spot",
            "corridor_id",
            "time_of_day",
            "theme_preference",
            "ranked_candidate_stores",
        }


class TestCallLlmForReasons:
    @pytest.mark.asyncio
    async def test_returns_parsed_json_from_injected_mock(self):
        mock_response = load_fixture("normal_two_stops.json")

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            assert temperature == REASON_GENERATION_TEMPERATURE
            return mock_response

        result = await call_llm_for_reasons(
            tourist_spot="스페이스워크",
            corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE",
            time_of_day="14:30",
            theme_preference=["sea view"],
            ranked_candidate_stores=[make_ranked_store()],
            llm_call=fake_llm_call,
        )

        assert result == json.loads(mock_response)
        assert result["stops"][0]["store_id"] == "STORE_014"

    @pytest.mark.asyncio
    async def test_passes_reason_generation_temperature_to_llm_call(self):
        captured_temperature = None

        async def capturing_llm_call(system_prompt, user_prompt, temperature, model):
            nonlocal captured_temperature
            captured_temperature = temperature
            return load_fixture("normal_two_stops.json")

        await call_llm_for_reasons(
            tourist_spot="스페이스워크",
            corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE",
            time_of_day="14:30",
            theme_preference=[],
            ranked_candidate_stores=[make_ranked_store()],
            llm_call=capturing_llm_call,
        )

        assert captured_temperature == pytest.approx(0.25)
        assert 0.2 <= captured_temperature <= 0.3

    @pytest.mark.asyncio
    async def test_raises_on_malformed_json_response(self):
        async def broken_llm_call(system_prompt, user_prompt, temperature, model):
            return "not valid json {"

        with pytest.raises(json.JSONDecodeError):
            await call_llm_for_reasons(
                tourist_spot="스페이스워크",
                corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE",
                time_of_day="14:30",
                theme_preference=[],
                ranked_candidate_stores=[make_ranked_store()],
                llm_call=broken_llm_call,
            )
