"""Best-effort per-language tone convention checks (SPEC-LOCALE-001 R4, acceptance.md §2).

These are regex/keyword-based heuristics, not a semantic/NLU tone classifier
-- exactly the same documented limitation style as
``services.validation.validate_reason_grounding``. They exercise
``services.llm_orchestration.localize_one_language`` end-to-end with an
injected mock LLM response per acceptance.md's tone table:

| 언어 | 관례                         | 검증 방법                                   |
|------|------------------------------|----------------------------------------------|
| ko   | 존댓말 (합니다/입니다체)      | 반말 어미(-야, -어, -지) 미검출 확인          |
| en   | 친근한 2인칭 (you 기반)       | "you"/"your" 포함 여부                        |
| ja   | 정중체 (です・ます)          | 반말체(だ・である) 미검출 확인                |
"""

from __future__ import annotations

import re

import pytest

from models.localize import PhaseTwoStatus, TargetLanguage
from models.route import RecommendedStop, RouteDetail
from models.store import Category
from services.llm_orchestration import localize_one_language

# Casual/plain-form Korean sentence-final endings that should NOT appear in
# polite (합니다/입니다체) output. Best-effort substring/regex check only.
_KO_CASUAL_ENDING_PATTERN = re.compile(r"(야|어\.|지\.)$", re.MULTILINE)

# Plain-form (だ・である) Japanese sentence endings that should NOT appear in
# polite (です・ます) output.
_JA_CASUAL_ENDING_PATTERN = re.compile(r"(だ|である)[。.]?$", re.MULTILINE)


def make_route_json() -> RouteDetail:
    return RouteDetail(
        origin="스페이스워크",
        recommended_stops=[
            RecommendedStop(
                store_id="STORE_014",
                name="영일대 브레드하우스",
                eta_walk_min=6,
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


class TestKoreanPoliteToneConvention:
    @pytest.mark.asyncio
    async def test_polite_ending_produces_success_and_no_casual_endings_detected(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return (
                '{"summary": "스페이스워크 관람 후 도보 6분 거리의 '
                "영일대 브레드하우스에서 바다를 보며 휴식하실 수 있습니다. "
                '신선한 빵과 함께 여유로운 시간을 즐기실 수 있습니다.", '
                '"theme_tags": ["sea view", "local bakery"], '
                '"sns_caption": "바다뷰와 빵, 도보 6분입니다"}'
            )

        result = await localize_one_language(
            make_route_json(), TargetLanguage.KO, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.SUCCESS
        assert not _KO_CASUAL_ENDING_PATTERN.search(result.summary)
        assert not _KO_CASUAL_ENDING_PATTERN.search(result.sns_caption)

    def test_casual_ending_pattern_detects_banmal(self):
        # Sanity check for the heuristic itself: a plain banmal sentence
        # should be flagged by the pattern used above.
        assert _KO_CASUAL_ENDING_PATTERN.search("오늘 날씨가 좋지.")


class TestEnglishFriendlySecondPersonConvention:
    @pytest.mark.asyncio
    async def test_summary_and_caption_address_reader_as_you(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return (
                '{"summary": "After exploring Spacewalk, you can take a 6-minute walk to '
                'Yeongildae Bread House for a sea-view break -- your perfect stop to relax.", '
                '"theme_tags": ["sea view", "local bakery"], '
                '"sns_caption": "Sea views for you, 6 min away"}'
            )

        result = await localize_one_language(
            make_route_json(), TargetLanguage.EN, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.SUCCESS
        combined = f"{result.summary} {result.sns_caption}".lower()
        assert "you" in combined or "your" in combined


class TestJapanesePoliteDesuMasuConvention:
    @pytest.mark.asyncio
    async def test_polite_ending_produces_success_and_no_casual_endings_detected(self):
        async def fake_llm_call(system_prompt, user_prompt, temperature, model):
            return (
                '{"summary": "スペースウォークを見学した後、徒歩6分の永日台ブレッドハウスで '
                '海を眺めながら休憩できます。焼きたてパンの香りが旅の疲れを癒してくれます。", '
                '"theme_tags": ["sea view", "local bakery"], '
                '"sns_caption": "海を眺めて徒歩6分です"}'
            )

        result = await localize_one_language(
            make_route_json(), TargetLanguage.JA, llm_call=fake_llm_call
        )

        assert result.status == PhaseTwoStatus.SUCCESS
        assert not _JA_CASUAL_ENDING_PATTERN.search(result.summary)
        assert not _JA_CASUAL_ENDING_PATTERN.search(result.sns_caption)

    def test_casual_ending_pattern_detects_da_dearu(self):
        assert _JA_CASUAL_ENDING_PATTERN.search("今日はいい天気だ。")
        assert _JA_CASUAL_ENDING_PATTERN.search("これは重要である。")
