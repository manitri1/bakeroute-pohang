"""Contract test for services.llm_orchestration's real HTTP call shape.

Uses respx to intercept the actual HTTP request the OpenAI SDK sends when
``call_llm_for_reasons`` is invoked WITHOUT an injected ``llm_call`` (i.e.
exercising ``_default_llm_call``), verifying model/temperature/prompt
substitution end-to-end without hitting the real OpenAI API. A dummy API key
is used since respx intercepts the transport layer before any real network
call would occur.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from models.localize import TargetLanguage
from models.route import RankedCandidateStore, RecommendedStop, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown
from services.llm_orchestration import (
    DEFAULT_MODEL,
    LOCALIZE_TEMPERATURE,
    REASON_GENERATION_TEMPERATURE,
    call_llm_for_localization,
    call_llm_for_reasons,
)


@pytest.fixture(autouse=True)
def dummy_openai_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-dummy-key-not-real")


def make_ranked_store() -> RankedCandidateStore:
    return RankedCandidateStore(
        store_id="STORE_014",
        name="영일대 브레드하우스",
        category=Category.BAKERY,
        distance_m=420.0,
        eta_walk_min=6,
        tags=["sea view"],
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


@pytest.mark.asyncio
@respx.mock
async def test_default_llm_call_sends_correct_payload_shape():
    captured_payload = {}

    def capture_request(request: httpx.Request) -> httpx.Response:
        captured_payload.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": DEFAULT_MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "route_summary": "테스트 동선 요약",
                                    "stops": [
                                        {
                                            "store_id": "STORE_014",
                                            "reason": "테스트 사유",
                                            "theme_match": ["sea view"],
                                        }
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    respx.post("https://api.openai.com/v1/chat/completions").mock(side_effect=capture_request)

    result = await call_llm_for_reasons(
        tourist_spot="스페이스워크",
        corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE",
        time_of_day="14:30",
        theme_preference=["sea view"],
        ranked_candidate_stores=[make_ranked_store()],
    )

    assert result["stops"][0]["store_id"] == "STORE_014"

    assert captured_payload["model"] == DEFAULT_MODEL
    assert captured_payload["temperature"] == pytest.approx(REASON_GENERATION_TEMPERATURE)
    assert 0.2 <= captured_payload["temperature"] <= 0.3

    messages = captured_payload["messages"]
    system_message = next(m for m in messages if m["role"] == "system")
    assert "스페이스워크" in system_message["content"]
    assert "CORRIDOR_01_SPACEWALK_YEONGILDAE" in system_message["content"]
    assert "STORE_014" in system_message["content"]
    assert "No Hallucination" in system_message["content"]

    assert captured_payload["response_format"]["type"] == "json_schema"


def make_route_json() -> RouteDetail:
    return RouteDetail(
        origin="스페이스워크",
        recommended_stops=[
            RecommendedStop(
                store_id="STORE_014",
                name="영일대 브레드하우스",
                eta_walk_min=6,
                category=Category.BAKERY,
                reason="스페이스워크에서 도보 6분 거리",
                theme_match=["sea view", "local bakery"],
                review_score=4.6,
                lat=36.05,
                lon=129.38,
            )
        ],
        route_summary="스페이스워크에서 도보 6분 거리의 영일대 브레드하우스 동선입니다.",
    )


@pytest.mark.asyncio
@respx.mock
async def test_default_localize_llm_call_sends_correct_payload_shape():
    captured_payload = {}

    def capture_request(request: httpx.Request) -> httpx.Response:
        captured_payload.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test-localize",
                "object": "chat.completion",
                "created": 0,
                "model": DEFAULT_MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "summary": "테스트 요약",
                                    "theme_tags": ["sea view", "local bakery"],
                                    "sns_caption": "테스트 캡션",
                                },
                                ensure_ascii=False,
                            ),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    respx.post("https://api.openai.com/v1/chat/completions").mock(side_effect=capture_request)

    result = await call_llm_for_localization(make_route_json(), TargetLanguage.KO)

    assert result["sns_caption"] == "테스트 캡션"

    assert captured_payload["model"] == DEFAULT_MODEL
    assert captured_payload["temperature"] == pytest.approx(LOCALIZE_TEMPERATURE)
    assert 0.5 <= captured_payload["temperature"] <= 0.6

    messages = captured_payload["messages"]
    system_message = next(m for m in messages if m["role"] == "system")
    assert "STORE_014" in system_message["content"]
    assert "No Hallucination" in system_message["content"]

    assert captured_payload["response_format"]["type"] == "json_schema"
    assert captured_payload["response_format"]["json_schema"]["name"] == "localized_route_copy"
