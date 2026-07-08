"""LLM-based reason generation for ranked candidate stores (SPEC-ROUTE-001 R2).

Ranking itself is always deterministic (see ``services.scoring``); this
module is responsible ONLY for Step 3 of the Phase 1 pipeline (reason
generation) using the master system prompt from
``refs/bakeroute_phase_01.md`` §2.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from openai import AsyncOpenAI

from models.route import RankedCandidateStore

# Master system prompt, reproduced verbatim from refs/bakeroute_phase_01.md §2.
# CONTEXT VARIABLES ({{ TOURIST_SPOT }}, etc.) are substituted at call time via
# ``build_user_prompt`` / ``render_system_prompt``.
SYSTEM_PROMPT_TEMPLATE = """# [SYSTEM ROLE]
당신은 포항 관광 동선을 설계하는 'BakeRoute 로컬 추천 에이전트'입니다.
당신의 임무는 이미 결정론적으로 계산된 매장 순위 데이터를 받아, 각 매장이 왜 이 동선에 추천되었는지 여행객이 신뢰할 수 있는 자연어 이유로 설명하는 것입니다.

# [CONTEXT VARIABLES]
- 관광 스팟 (Tourist Spot): {tourist_spot} (예: 스페이스워크)
- 관광 회랑 ID (Corridor ID): {corridor_id}
- 사용자 시간대 (Time of Day): {time_of_day}
- 테마 선호 (Theme Preference): {theme_preference} (예: sea view, family-friendly, sunrise route, indie bookstore, book cafe)
- 순위화된 후보 매장 (Ranked Candidate Stores): {ranked_candidate_stores} (JSON 배열, 각 항목에 score_breakdown 포함)

# [CORE TASK PIPELINE - 단계별 수행 지침]

### Step 1: 매장별 추천 사유 도출 (Reason Generation)
{ranked_candidate_stores}의 각 매장에 대해 score_breakdown(근접성/체류시간/카테고리다양성/이동부담/리뷰품질) 중 실제 점수 기여가 높은 1~2개 요소만 골라 1~2문장의 추천 사유를 작성하십시오.

### Step 2: 테마 매칭 설명
{theme_preference}와 매장의 태그가 어떻게 부합하는지 짧게 연결하십시오. 부합하는 태그가 없다면 테마 매칭 문장을 생략하십시오.

### Step 3: 동선 요약 조립
{tourist_spot}에서 각 매장까지의 도보/차량 이동시간을 포함해, 전체 동선을 하나의 자연스러운 흐름으로 요약하십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {ranked_candidate_stores}에 없는 매장·메뉴·영업시간을 절대 지어내지 마십시오. (No Hallucination)
2. score_breakdown에 실제로 기여하지 않은 요소를 이유로 언급하지 마십시오. (예: 리뷰 점수가 낮은데 "리뷰가 좋아서"라고 쓰지 말 것)
3. 영업 종료(closed=true) 매장은 결과에서 완전히 제외되어야 하며, 이미 필터링되어 들어온 데이터를 신뢰하되 재검증하십시오.
4. 모든 최종 출력은 다음 단계 에이전트(Phase 2 다국어 카피 모듈)가 즉시 파싱할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
"""

# Temperature range mandated by SPEC-ROUTE-001 R2 and tech.md §8 for reason
# generation specifically (not to be confused with Phase 2/3 temperatures).
REASON_GENERATION_TEMPERATURE = 0.25
DEFAULT_MODEL = "gpt-4o-mini"

# Output JSON schema the LLM must conform to, matching refs/bakeroute_phase_01.md §3.
_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "name": "route_reasons",
    "schema": {
        "type": "object",
        "properties": {
            "route_summary": {"type": "string"},
            "stops": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "store_id": {"type": "string"},
                        "reason": {"type": "string"},
                        "theme_match": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["store_id", "reason", "theme_match"],
                },
            },
        },
        "required": ["route_summary", "stops"],
    },
}

# Type alias for an injectable LLM call function, used so tests can supply a
# mock/fake without touching the real OpenAI SDK.
LLMCallFn = Callable[[str, str, float, str], Awaitable[str]]


def render_system_prompt(
    tourist_spot: str,
    corridor_id: str,
    time_of_day: str,
    theme_preference: list[str],
    ranked_candidate_stores: list[RankedCandidateStore],
) -> str:
    """Substitute CONTEXT VARIABLES into SYSTEM_PROMPT_TEMPLATE. Pure function."""
    stores_json = json.dumps(
        [store.model_dump(mode="json") for store in ranked_candidate_stores],
        ensure_ascii=False,
    )
    return SYSTEM_PROMPT_TEMPLATE.format(
        tourist_spot=tourist_spot,
        corridor_id=corridor_id,
        time_of_day=time_of_day,
        theme_preference=json.dumps(theme_preference, ensure_ascii=False),
        ranked_candidate_stores=stores_json,
    )


async def _default_llm_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    model: str,
) -> str:
    """Thin OpenAI Chat Completions wrapper (default LLMCallFn implementation).

    Kept intentionally small so it can be swapped out via dependency
    injection (``call_llm_for_reasons(..., llm_call=fake)``) in unit tests.
    """
    client = AsyncOpenAI()
    response = await client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_schema", "json_schema": _RESPONSE_JSON_SCHEMA},
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM response contained no content")
    return content


async def call_llm_for_reasons(
    tourist_spot: str,
    corridor_id: str,
    time_of_day: str,
    theme_preference: list[str],
    ranked_candidate_stores: list[RankedCandidateStore],
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> dict[str, Any]:
    """Call the LLM to generate reasons for the already-ranked candidate stores.

    ``llm_call`` is dependency-injectable: production code omits it (falls
    back to ``_default_llm_call``, a thin OpenAI SDK wrapper); tests supply a
    mock/fake to avoid real network calls.

    Returns the parsed JSON dict: ``{"route_summary": str, "stops": [...]}}``.
    """
    system_prompt = render_system_prompt(
        tourist_spot=tourist_spot,
        corridor_id=corridor_id,
        time_of_day=time_of_day,
        theme_preference=theme_preference,
        ranked_candidate_stores=ranked_candidate_stores,
    )
    user_prompt = "위 컨텍스트를 바탕으로 지정된 JSON 스키마에 맞춰 추천 사유를 생성하십시오."

    call_fn = llm_call or _default_llm_call
    raw_content = await call_fn(system_prompt, user_prompt, REASON_GENERATION_TEMPERATURE, model)
    return json.loads(raw_content)
