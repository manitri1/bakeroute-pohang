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
from models.merchant import (
    MerchantProfile,
    Offering,
    Phase3Status,
    RecentReview,
    ResponsePolicy,
    ReviewSentiment,
    SnsDraftType,
)
from models.route import RankedCandidateStore, RecommendedStop, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown
from services.llm_orchestration import (
    LOCALIZE_SYSTEM_PROMPT_TEMPLATE,
    LOCALIZE_TEMPERATURE,
    MERCHANT_OFFERING_SYSTEM_PROMPT_TEMPLATE,
    OFFERING_LOCALIZATION_TEMPERATURE,
    REASON_GENERATION_TEMPERATURE,
    REVIEW_REPLY_TEMPERATURE,
    SNS_DRAFT_TEMPERATURE,
    SYSTEM_PROMPT_TEMPLATE,
    _offering_focus_instruction,
    call_llm_for_localization,
    call_llm_for_merchant_offering,
    call_llm_for_reasons,
    generate_merchant_content,
    generate_merchant_review_replies,
    generate_merchant_sns_drafts,
    generate_offering_localization_all_languages,
    localize_all_languages,
    localize_one_language,
    render_localize_system_prompt,
    render_merchant_offering_system_prompt,
    render_merchant_review_reply_system_prompt,
    render_merchant_sns_system_prompt,
    render_system_prompt,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "llm_responses"
LOCALIZE_FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "localize_responses"
MERCHANT_FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "merchant_responses"


def load_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def load_localize_fixture(name: str) -> str:
    return (LOCALIZE_FIXTURES_DIR / name).read_text(encoding="utf-8")


def load_merchant_fixture(name: str) -> str:
    return (MERCHANT_FIXTURES_DIR / name).read_text(encoding="utf-8")


def make_ranked_store(store_id: str = "STORE_014") -> RankedCandidateStore:
    return RankedCandidateStore(
        store_id=store_id,
        name="영일대 브레드하우스",
        category=Category.BAKERY,
        distance_m=420.0,
        eta_walk_min=6,
        tags=["sea view", "local bakery"],
        review_score=4.6,
        lat=36.05,
        lon=129.38,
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
                review_score=4.6,
                lat=36.05,
                lon=129.38,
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


#
# --- SPEC-MERCHANT-001 (Phase 3 merchant multilingual content) unit tests ---
#


def make_bakery_profile() -> MerchantProfile:
    return MerchantProfile(
        store_id="STORE_014",
        name="영일대 브레드하우스",
        business_type=Category.BAKERY,
        offerings=[Offering(item="소금빵", features=["매일 아침 직접 반죽", "겉바속촉"])],
    )


def make_bookstore_profile() -> MerchantProfile:
    return MerchantProfile(
        store_id="STORE_031",
        name="구룡포 책방골목",
        business_type=Category.BOOKSTORE,
        offerings=[
            Offering(
                item="제철 시집: 바다의 계절",
                features=["구룡포 근대문화역사거리를 배경으로 한 시집", "사장님 강력 추천"],
            )
        ],
    )


def make_recent_reviews() -> list[RecentReview]:
    return [
        RecentReview(
            rating=5, text="바다뷰가 정말 좋고 빵이 맛있어요", sentiment=ReviewSentiment.POSITIVE
        ),
        RecentReview(rating=2, text="웨이팅이 너무 길었어요", sentiment=ReviewSentiment.NEGATIVE),
    ]


def make_response_policy() -> ResponsePolicy:
    return ResponsePolicy(allowed_actions=["다음 방문 시 음료 1잔 제공 쿠폰 안내"])


class TestOfferingFocusInstruction:
    def test_bookstore_focuses_on_plot_and_recommendation(self):
        instruction = _offering_focus_instruction(Category.BOOKSTORE)
        assert "줄거리" in instruction
        assert "추천 이유" in instruction

    def test_cafe_and_bakery_focus_on_ingredient_and_taste(self):
        cafe_instruction = _offering_focus_instruction(Category.CAFE)
        bakery_instruction = _offering_focus_instruction(Category.BAKERY)
        assert "재료" in cafe_instruction
        assert "맛" in cafe_instruction
        assert cafe_instruction == bakery_instruction


class TestRenderMerchantOfferingSystemPrompt:
    def test_substitutes_all_context_variables(self):
        rendered = render_merchant_offering_system_prompt(
            make_bakery_profile(), "친근하고 캐주얼한 톤", TargetLanguage.KO
        )

        assert "STORE_014" in rendered
        assert "소금빵" in rendered
        assert "친근하고 캐주얼한 톤" in rendered
        assert "ko" in rendered
        assert "재료" in rendered  # bakery focus instruction substituted
        assert "{{ MERCHANT_PROFILE }}" not in rendered
        assert "{{ OFFERING_FOCUS_INSTRUCTION }}" not in rendered
        assert "{{ BRAND_TONE }}" not in rendered
        assert "{{ TARGET_LANGUAGE }}" not in rendered

    def test_bookstore_profile_gets_plot_focus_instruction(self):
        rendered = render_merchant_offering_system_prompt(
            make_bookstore_profile(), "친근하고 캐주얼한 톤", TargetLanguage.KO
        )
        assert "줄거리" in rendered

    def test_template_reproduces_no_hallucination_marker(self):
        assert "No Hallucination" in MERCHANT_OFFERING_SYSTEM_PROMPT_TEMPLATE


class TestCallLlmForMerchantOffering:
    @pytest.mark.asyncio
    async def test_returns_parsed_json_from_injected_mock(self):
        mock_response = load_merchant_fixture("offering_localization_ko.json")

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            assert temperature == OFFERING_LOCALIZATION_TEMPERATURE
            assert 0.2 <= temperature <= 0.3
            return mock_response

        result = await call_llm_for_merchant_offering(
            make_bakery_profile(), "친근하고 캐주얼한 톤", TargetLanguage.KO, llm_call=fake_llm_call
        )

        assert result == json.loads(mock_response)
        assert result["items"][0]["item"] == "소금빵"

    @pytest.mark.asyncio
    async def test_raises_on_malformed_json_response(self):
        async def broken_llm_call(system_prompt, user_prompt, temperature, model):
            return "not valid json {"

        with pytest.raises(json.JSONDecodeError):
            await call_llm_for_merchant_offering(
                make_bakery_profile(),
                "친근하고 캐주얼한 톤",
                TargetLanguage.KO,
                llm_call=broken_llm_call,
            )


class TestGenerateOfferingLocalizationAllLanguages:
    @pytest.mark.asyncio
    async def test_all_three_languages_succeed(self):
        fixture_by_language = {
            TargetLanguage.KO: "offering_localization_ko.json",
            TargetLanguage.EN: "offering_localization_en.json",
            TargetLanguage.JA: "offering_localization_ja.json",
        }

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            match = re.search(r"대상 언어 \(Target Language\): (\w+)", system_prompt)
            assert match is not None
            language = TargetLanguage(match.group(1))
            return load_merchant_fixture(fixture_by_language[language])

        results = await generate_offering_localization_all_languages(
            make_bakery_profile(),
            "친근하고 캐주얼한 톤",
            [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA],
            make_recent_reviews(),
            llm_call=fake_llm_call,
        )

        assert len(results) == 3
        assert all(r.status == Phase3Status.SUCCESS for r in results)
        by_language = {r.language: r for r in results}
        assert by_language[TargetLanguage.KO].items[0].item == "소금빵"

    @pytest.mark.asyncio
    async def test_bookstore_business_type_yields_plot_focused_description(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_merchant_fixture("offering_localization_bookstore_ko.json")

        results = await generate_offering_localization_all_languages(
            make_bookstore_profile(),
            "격식 있는 톤",
            [TargetLanguage.KO],
            [],
            llm_call=fake_llm_call,
        )

        assert results[0].status == Phase3Status.SUCCESS
        description = results[0].items[0].description
        assert "줄거리" in description or "추천" in description
        assert "재료" not in description
        assert "원재료" not in description

    @pytest.mark.asyncio
    async def test_partial_failure_does_not_abort_other_languages(self):
        async def selective_llm_call(system_prompt, user_prompt, temperature, model):
            match = re.search(r"대상 언어 \(Target Language\): (\w+)", system_prompt)
            assert match is not None
            if TargetLanguage(match.group(1)) == TargetLanguage.JA:
                raise RuntimeError("simulated ja failure")
            return load_merchant_fixture("offering_localization_ko.json")

        results = await generate_offering_localization_all_languages(
            make_bakery_profile(),
            "친근하고 캐주얼한 톤",
            [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA],
            [],
            llm_call=selective_llm_call,
        )

        by_language = {r.language: r for r in results}
        assert by_language[TargetLanguage.JA].status == Phase3Status.ERROR
        assert by_language[TargetLanguage.KO].status == Phase3Status.SUCCESS
        assert by_language[TargetLanguage.EN].status == Phase3Status.SUCCESS

    @pytest.mark.asyncio
    async def test_hallucinated_origin_claim_yields_error_status_for_that_language(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_merchant_fixture("offering_localization_hallucinated_origin.json")

        results = await generate_offering_localization_all_languages(
            make_bakery_profile(),
            "친근하고 캐주얼한 톤",
            [TargetLanguage.KO],
            [],
            llm_call=fake_llm_call,
        )

        assert results[0].status == Phase3Status.ERROR
        assert results[0].items == []


class TestRenderMerchantSnsSystemPrompt:
    def test_substitutes_context_variables(self):
        rendered = render_merchant_sns_system_prompt(make_bakery_profile(), "친근하고 캐주얼한 톤")
        assert "STORE_014" in rendered
        assert "친근하고 캐주얼한 톤" in rendered
        assert "short_promo" in rendered
        assert "seasonal_event" in rendered
        assert "storytelling" in rendered
        assert "{{ MERCHANT_PROFILE }}" not in rendered
        assert "{{ BRAND_TONE }}" not in rendered


class TestGenerateMerchantSnsDrafts:
    @pytest.mark.asyncio
    async def test_returns_three_drafts_with_expected_types(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            assert temperature == SNS_DRAFT_TEMPERATURE
            assert 0.6 <= temperature <= 0.7
            return load_merchant_fixture("sns_drafts_normal.json")

        drafts = await generate_merchant_sns_drafts(
            make_bakery_profile(), "친근하고 캐주얼한 톤", llm_call=fake_llm_call
        )

        assert len(drafts) == 3
        assert {d.type for d in drafts} == {
            SnsDraftType.SHORT_PROMO,
            SnsDraftType.SEASONAL_EVENT,
            SnsDraftType.STORYTELLING,
        }
        assert all(d.language == TargetLanguage.KO for d in drafts)

    @pytest.mark.asyncio
    async def test_raises_hallucination_error_on_unverified_customer_count(self):
        from services.validation import HallucinationError

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_merchant_fixture("sns_drafts_hallucinated.json")

        with pytest.raises(HallucinationError):
            await generate_merchant_sns_drafts(
                make_bakery_profile(), "친근하고 캐주얼한 톤", llm_call=fake_llm_call
            )


class TestRenderMerchantReviewReplySystemPrompt:
    def test_substitutes_context_variables_and_assigns_review_refs(self):
        rendered = render_merchant_review_reply_system_prompt(
            make_bakery_profile(), make_recent_reviews(), make_response_policy()
        )
        assert "positive_01" in rendered
        assert "negative_01" in rendered
        assert "다음 방문 시 음료 1잔 제공 쿠폰 안내" in rendered
        assert "{{ MERCHANT_PROFILE }}" not in rendered
        assert "{{ RECENT_REVIEWS }}" not in rendered
        assert "{{ RESPONSE_POLICY }}" not in rendered


class TestGenerateMerchantReviewReplies:
    @pytest.mark.asyncio
    async def test_returns_replies_matching_review_refs(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            assert temperature == REVIEW_REPLY_TEMPERATURE
            assert 0.3 <= temperature <= 0.4
            return load_merchant_fixture("review_replies_normal.json")

        replies = await generate_merchant_review_replies(
            make_bakery_profile(),
            make_recent_reviews(),
            make_response_policy(),
            llm_call=fake_llm_call,
        )

        assert len(replies) == 2
        assert {r.review_ref for r in replies} == {"positive_01", "negative_01"}

    @pytest.mark.asyncio
    async def test_raises_response_policy_violation_on_unapproved_refund_promise(self):
        from services.validation import ResponsePolicyViolationError

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return load_merchant_fixture("review_replies_policy_violation.json")

        with pytest.raises(ResponsePolicyViolationError):
            await generate_merchant_review_replies(
                make_bakery_profile(),
                make_recent_reviews(),
                make_response_policy(),
                llm_call=fake_llm_call,
            )


class TestGenerateMerchantContent:
    @pytest.mark.asyncio
    async def test_full_pipeline_returns_success_response_with_approval_status(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            if "다국어 상품 설명 생성" in system_prompt:
                return load_merchant_fixture("offering_localization_ko.json")
            if "SNS 게시글 초안 3종 생성" in system_prompt:
                return load_merchant_fixture("sns_drafts_normal.json")
            return load_merchant_fixture("review_replies_normal.json")

        response = await generate_merchant_content(
            make_bakery_profile(),
            "친근하고 캐주얼한 톤",
            [TargetLanguage.KO],
            make_recent_reviews(),
            make_response_policy(),
            llm_call=fake_llm_call,
        )

        assert response.phase_3_status == Phase3Status.SUCCESS
        assert response.approval_status == "pending_owner_review"
        assert len(response.offering_localization) == 1
        assert len(response.sns_drafts) == 3
        assert len(response.review_replies) == 2

    @pytest.mark.asyncio
    async def test_step1_partial_failure_still_yields_response_with_error_phase_status(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            if "다국어 상품 설명 생성" in system_prompt:
                match = re.search(r"대상 언어 \(Target Language\): (\w+)", system_prompt)
                assert match is not None
                if TargetLanguage(match.group(1)) == TargetLanguage.JA:
                    raise RuntimeError("simulated ja failure")
                return load_merchant_fixture("offering_localization_ko.json")
            if "SNS 게시글 초안 3종 생성" in system_prompt:
                return load_merchant_fixture("sns_drafts_normal.json")
            return load_merchant_fixture("review_replies_normal.json")

        response = await generate_merchant_content(
            make_bakery_profile(),
            "친근하고 캐주얼한 톤",
            [TargetLanguage.KO, TargetLanguage.JA],
            make_recent_reviews(),
            make_response_policy(),
            llm_call=fake_llm_call,
        )

        assert response.phase_3_status == Phase3Status.ERROR
        assert response.approval_status == "pending_owner_review"
        by_language = {item.language: item for item in response.offering_localization}
        assert by_language[TargetLanguage.KO].status == Phase3Status.SUCCESS
        assert by_language[TargetLanguage.JA].status == Phase3Status.ERROR
        # Step 2/3 still succeeded despite Step 1's partial failure.
        assert len(response.sns_drafts) == 3
        assert len(response.review_replies) == 2

    @pytest.mark.asyncio
    async def test_step2_total_failure_raises_and_does_not_return_a_response(self):
        from services.validation import HallucinationError

        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            if "다국어 상품 설명 생성" in system_prompt:
                return load_merchant_fixture("offering_localization_ko.json")
            if "SNS 게시글 초안 3종 생성" in system_prompt:
                return load_merchant_fixture("sns_drafts_hallucinated.json")
            return load_merchant_fixture("review_replies_normal.json")

        with pytest.raises(HallucinationError):
            await generate_merchant_content(
                make_bakery_profile(),
                "친근하고 캐주얼한 톤",
                [TargetLanguage.KO],
                make_recent_reviews(),
                make_response_policy(),
                llm_call=fake_llm_call,
            )
