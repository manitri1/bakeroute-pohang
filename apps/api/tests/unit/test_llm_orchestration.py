"""Unit tests for services.llm_orchestration (SPEC-ROUTE-001 R2).

Uses a mock ``llm_call`` injected into ``call_llm_for_reasons`` so no real
network calls are made. Fixture payloads live in
tests/fixtures/llm_responses/*.json.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from models.localize import PhaseTwoStatus, TargetLanguage
from models.route import RankedCandidateStore, RecommendedStop, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown
from services.llm_orchestration import (
    LOCALIZE_SYSTEM_PROMPT_TEMPLATE,
    LOCALIZE_TEMPERATURE,
    REASON_GENERATION_TEMPERATURE,
    SYSTEM_PROMPT_TEMPLATE,
    call_llm_for_localization,
    call_llm_for_reasons,
    localize_all_languages,
    localize_one_language,
    render_localize_system_prompt,
    render_system_prompt,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "llm_responses"
LOCALIZE_FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "localize_responses"


def load_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def load_localize_fixture(name: str) -> str:
    return (LOCALIZE_FIXTURES_DIR / name).read_text(encoding="utf-8")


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


def make_route_json(*, eta_walk_min: int = 6) -> RouteDetail:
    return RouteDetail(
        origin="스페이스워크",
        recommended_stops=[
            RecommendedStop(
                store_id="STORE_014",
                name="영일대 브레드하우스",
                eta_walk_min=eta_walk_min,
                reason=(
                    "스페이스워크에서 도보 6분 거리에 있고, "
                    "바다뷰 테라스 좌석으로 체류 목적에 잘 맞습니다."
                ),
                theme_match=["sea view", "local bakery"],
                category=Category.BAKERY,
            )
        ],
        route_summary=(
            "스페이스워크 관람 후 도보 6분 거리의 영일대 브레드하우스에서 "
            "바다를 보며 휴식하는 동선입니다."
        ),
    )


class TestRenderLocalizeSystemPrompt:
    def test_substitutes_all_context_variables(self):
        rendered = render_localize_system_prompt(
            make_route_json(), TargetLanguage.KO, brand_tone="warm & inviting"
        )

        assert "STORE_014" in rendered
        assert "ko" in rendered
        assert "warm & inviting" in rendered
        assert "No Hallucination" in rendered
        assert "{{ ROUTE_JSON }}" not in rendered
        assert "{{ TARGET_LANGUAGE }}" not in rendered
        assert "{{ BRAND_TONE }}" not in rendered

    def test_template_reproduces_refs_doc_verbatim_markers(self):
        # Sanity check that LOCALIZE_SYSTEM_PROMPT_TEMPLATE still contains the
        # Jinja-style placeholders refs/bakeroute_phase_02.md §2 documents,
        # i.e. it has not been accidentally rewritten to str.format() style.
        assert "{{ ROUTE_JSON }}" in LOCALIZE_SYSTEM_PROMPT_TEMPLATE
        assert "{{ TARGET_LANGUAGE }}" in LOCALIZE_SYSTEM_PROMPT_TEMPLATE
        assert "{{ BRAND_TONE }}" in LOCALIZE_SYSTEM_PROMPT_TEMPLATE
        assert "No Hallucination" in LOCALIZE_SYSTEM_PROMPT_TEMPLATE


class TestCallLlmForLocalization:
    @pytest.mark.asyncio
    async def test_returns_parsed_json_from_injected_mock_ko(self):
        mock_response = load_localize_fixture("normal_ko.json")

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            assert temperature == LOCALIZE_TEMPERATURE
            assert 0.5 <= temperature <= 0.6
            return mock_response

        result = await call_llm_for_localization(
            make_route_json(), TargetLanguage.KO, llm_call=fake_llm_call
        )

        assert result == json.loads(mock_response)
        assert result["sns_caption"]

    @pytest.mark.asyncio
    async def test_raises_on_malformed_json_response(self):
        async def broken_llm_call(system_prompt, user_prompt, temperature, model):
            return "not valid json {"

        with pytest.raises(json.JSONDecodeError):
            await call_llm_for_localization(
                make_route_json(), TargetLanguage.KO, llm_call=broken_llm_call
            )


class TestLocalizeOneLanguage:
    @pytest.mark.asyncio
    async def test_returns_success_result_for_clean_ko_response(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_localize_fixture("normal_ko.json")

        result = await localize_one_language(
            make_route_json(), TargetLanguage.KO, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.SUCCESS
        assert result.language == TargetLanguage.KO
        assert result.summary
        assert result.sns_caption
        assert "sea view" in result.theme_tags

    @pytest.mark.asyncio
    async def test_returns_error_status_when_exaggeration_phrase_present(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_localize_fixture("exaggeration_en.json")

        result = await localize_one_language(
            make_route_json(), TargetLanguage.EN, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.ERROR
        assert result.summary == ""

    @pytest.mark.asyncio
    async def test_returns_error_status_when_hallucinated_store_present(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_localize_fixture("hallucinated_store_ko.json")

        result = await localize_one_language(
            make_route_json(), TargetLanguage.KO, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.ERROR

    @pytest.mark.asyncio
    async def test_returns_error_status_when_llm_call_raises(self):
        async def broken_llm_call(system_prompt, user_prompt, temperature, model):
            raise RuntimeError("simulated network failure")

        result = await localize_one_language(
            make_route_json(), TargetLanguage.KO, llm_call=broken_llm_call
        )

        assert result.status == PhaseTwoStatus.ERROR
        assert result.language == TargetLanguage.KO


class TestLocalizeAllLanguages:
    @pytest.mark.asyncio
    async def test_parallel_success_across_ko_en_ja(self):
        fixture_by_language = {
            TargetLanguage.KO: "normal_ko.json",
            TargetLanguage.EN: "normal_en.json",
            TargetLanguage.JA: "normal_ja.json",
        }

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            # The substituted target_language value appears right after the
            # "대상 언어 (Target Language): " label in the rendered prompt.
            match = re.search(r"대상 언어 \(Target Language\): (\w+)", system_prompt)
            assert match is not None
            language = TargetLanguage(match.group(1))
            return load_localize_fixture(fixture_by_language[language])

        results = await localize_all_languages(
            make_route_json(),
            [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA],
            llm_call=fake_llm_call,
        )

        assert len(results) == 3
        expected_languages = {TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA}
        assert {r.language for r in results} == expected_languages
        assert all(r.status == PhaseTwoStatus.SUCCESS for r in results)

    @pytest.mark.asyncio
    async def test_partial_failure_does_not_abort_other_languages(self):
        async def selective_llm_call(system_prompt, user_prompt, temperature, model):
            match = re.search(r"대상 언어 \(Target Language\): (\w+)", system_prompt)
            assert match is not None
            if TargetLanguage(match.group(1)) == TargetLanguage.JA:
                raise RuntimeError("simulated ja failure")
            return load_localize_fixture("normal_ko.json")

        results = await localize_all_languages(
            make_route_json(),
            [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA],
            llm_call=selective_llm_call,
        )

        by_language = {r.language: r for r in results}
        assert by_language[TargetLanguage.JA].status == PhaseTwoStatus.ERROR
        assert by_language[TargetLanguage.KO].status == PhaseTwoStatus.SUCCESS
        assert by_language[TargetLanguage.EN].status == PhaseTwoStatus.SUCCESS

    @pytest.mark.asyncio
    async def test_preserves_requested_language_order_in_result_count(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_localize_fixture("normal_ko.json")

        results = await localize_all_languages(
            make_route_json(), [TargetLanguage.EN, TargetLanguage.KO], llm_call=fake_llm_call
        )

        assert [r.language for r in results] == [TargetLanguage.EN, TargetLanguage.KO]
