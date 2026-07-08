"""LLM-based reason generation for ranked candidate stores (SPEC-ROUTE-001 R2).

Ranking itself is always deterministic (see ``services.scoring``); this
module is responsible ONLY for Step 3 of the Phase 1 pipeline (reason
generation) using the master system prompt from
``refs/bakeroute_phase_01.md`` §2.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

from openai import AsyncOpenAI

from models.localize import (
    DEFAULT_BRAND_TONE,
    LocalizedRouteCopy,
    PhaseTwoStatus,
    TargetLanguage,
)
from models.route import RankedCandidateStore, RouteDetail
from models.store import Category
from services.validation import (
    normalize_theme_tags,
    validate_localized_text_no_hallucination,
    validate_no_distorted_eta,
    validate_no_exaggeration_phrases,
)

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


#
# --- SPEC-LOCALE-001 (Phase 2 multilingual route copy) additions ---
#
# Everything below reproduces refs/bakeroute_phase_02.md §2 and implements
# the 3-language (ko/en/ja) asyncio.gather pipeline (R1, R4). It follows the
# exact same DI pattern as call_llm_for_reasons above (an injectable
# LLMCallFn plus a private ``_default_*`` OpenAI SDK wrapper) so unit tests
# never touch the real network. Nothing above this point is modified
# (DDD PRESERVE requirement).

# Master system prompt, reproduced verbatim from refs/bakeroute_phase_02.md
# §2. Unlike SYSTEM_PROMPT_TEMPLATE above (which uses single-brace
# str.format() placeholders), this text uses the doc's original Jinja-style
# "{{ NAME }}" placeholders; render_localize_system_prompt therefore
# substitutes them via str.replace (see that function's docstring for why).
LOCALIZE_SYSTEM_PROMPT_TEMPLATE = """# [SYSTEM ROLE]
당신은 여행 콘텐츠를 다국어로 각색하는 'BakeRoute 다국어 카피라이터 에이전트'입니다.
당신의 임무는 Phase 1에서 확정된 동선 데이터를 사실 그대로 유지하면서, 여행객이 3초 안에 매력을 느낄 수 있는 한국어/영어/일본어 카피로 재작성하는 것입니다.

# [CONTEXT VARIABLES]
- 동선 데이터 (Route Data): {{ ROUTE_JSON }} (Phase 1 출력, origin/recommended_stops/route_summary 포함)
- 대상 언어 (Target Language): {{ TARGET_LANGUAGE }} (ko, en, ja 중 하나)
- 브랜드 톤 (Brand Tone): {{ BRAND_TONE }} (기본값: warm & inviting)

# [CORE TASK PIPELINE - 단계별 수행 지침]

### Step 1: 테마 태그 번역/정규화
{{ ROUTE_JSON }}의 theme_match 값을 {{ TARGET_LANGUAGE }}에 맞는 표준 태그 표현으로 변환하십시오. 새로운 테마를 창작하지 마십시오.

### Step 2: 동선 요약 각색
route_summary와 각 stop의 reason을 결합해 {{ TARGET_LANGUAGE }}로 자연스러운 1문단(2~3문장) 요약을 작성하십시오. 거리·시간 등 수치 정보는 원본 값을 그대로 유지하십시오.

### Step 3: SNS 캡션 파생
Step 2의 요약에서 핵심 매력 포인트만 뽑아 {{ TARGET_LANGUAGE }} 기준 15자(영어는 8단어) 내외의 짧은 SNS 캡션을 작성하십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ ROUTE_JSON }}에 없는 매장명, 거리, 이동시간, 영업시간을 새로 만들어내지 마십시오. (No Hallucination)
2. 과장 광고성 표현("최고", "무조건", "100% 만족")을 사용하지 마십시오.
3. 언어별 어투 관례를 지키십시오: 한국어는 존댓말, 영어는 친근한 2인칭, 일본어는 정중체(です・ます).
4. 모든 최종 출력은 프론트엔드 캐시 테이블에 바로 저장될 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
"""

# Temperature hardcoded to the middle of the 0.5~0.6 range mandated by
# refs/bakeroute_phase_02.md §4 (copy generation, higher than Phase 1's
# REASON_GENERATION_TEMPERATURE since this step is creative rewriting, not
# factual reason generation). Not exposed as a caller-configurable parameter,
# per SPEC-LOCALE-001 plan.md §2.3 ("Temperature 0.5~0.6 고정").
LOCALIZE_TEMPERATURE = 0.55

# Output JSON schema the LLM must conform to, matching
# refs/bakeroute_phase_02.md §3 Output Data's `localized_route` shape.
_LOCALIZE_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "name": "localized_route_copy",
    "schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "theme_tags": {"type": "array", "items": {"type": "string"}},
            "sns_caption": {"type": "string"},
        },
        "required": ["summary", "theme_tags", "sns_caption"],
    },
}


def render_localize_system_prompt(
    route_json: RouteDetail,
    target_language: TargetLanguage,
    brand_tone: str = DEFAULT_BRAND_TONE,
) -> str:
    """Substitute CONTEXT VARIABLES into LOCALIZE_SYSTEM_PROMPT_TEMPLATE.

    Uses ``str.replace`` rather than ``str.format`` because
    LOCALIZE_SYSTEM_PROMPT_TEMPLATE reproduces refs/bakeroute_phase_02.md §2
    verbatim, which uses Jinja-style ``{{ NAME }}`` placeholders (not
    ``{name}``). The template contains no other literal braces, so plain
    substring replacement is safe and avoids having to double-escape braces
    for ``str.format``. Pure function.
    """
    route_json_str = json.dumps(route_json.model_dump(mode="json"), ensure_ascii=False)
    rendered = LOCALIZE_SYSTEM_PROMPT_TEMPLATE.replace("{{ ROUTE_JSON }}", route_json_str)
    rendered = rendered.replace("{{ TARGET_LANGUAGE }}", target_language.value)
    rendered = rendered.replace("{{ BRAND_TONE }}", brand_tone)
    return rendered


async def _default_localize_llm_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    model: str,
) -> str:
    """Thin OpenAI Chat Completions wrapper for the localize pipeline.

    Kept separate from ``_default_llm_call`` (used by Phase 1's
    ``call_llm_for_reasons``) because it must attach
    ``_LOCALIZE_RESPONSE_JSON_SCHEMA`` instead of Phase 1's
    ``_RESPONSE_JSON_SCHEMA``; reusing ``_default_llm_call`` here would send
    the wrong response schema. Swappable via dependency injection
    (``call_llm_for_localization(..., llm_call=fake)``) in unit tests.
    """
    client = AsyncOpenAI()
    response = await client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_schema", "json_schema": _LOCALIZE_RESPONSE_JSON_SCHEMA},
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM response contained no content")
    return content


async def call_llm_for_localization(
    route_json: RouteDetail,
    target_language: TargetLanguage,
    brand_tone: str = DEFAULT_BRAND_TONE,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> dict[str, Any]:
    """Call the LLM to localize ``route_json`` into a single ``target_language``.

    Same DI pattern as ``call_llm_for_reasons``: production code omits
    ``llm_call`` (falls back to ``_default_localize_llm_call``); tests supply
    a mock/fake to avoid real network calls.

    Returns the parsed JSON dict:
    ``{"summary": str, "theme_tags": [...], "sns_caption": str}``.
    """
    system_prompt = render_localize_system_prompt(route_json, target_language, brand_tone)
    user_prompt = (
        "위 컨텍스트를 바탕으로 지정된 JSON 스키마에 맞춰 로컬라이즈드 카피를 생성하십시오."
    )

    call_fn = llm_call or _default_localize_llm_call
    raw_content = await call_fn(system_prompt, user_prompt, LOCALIZE_TEMPERATURE, model)
    return json.loads(raw_content)


def _uniform_stop_category(route_json: RouteDetail) -> Category | None:
    """Return the single category shared by every stop, or ``None``.

    ``normalize_theme_tags`` filters out tags exclusive to *other*
    categories, so it only makes sense to apply when the whole route is
    unambiguously about one business category. A route with no stops, or
    with stops spanning more than one category, falls back to ``None``
    (no category-based filtering -- deduplication only), which preserves
    prior behavior rather than guessing which category should "win".
    """
    categories = {stop.category for stop in route_json.recommended_stops}
    if len(categories) == 1:
        return next(iter(categories))
    return None


async def localize_one_language(
    route_json: RouteDetail,
    target_language: TargetLanguage,
    brand_tone: str = DEFAULT_BRAND_TONE,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> LocalizedRouteCopy:
    """Run the full Phase 2 pipeline for a single language.

    Pipeline: LLM call (``call_llm_for_localization``) -> theme tag
    normalization (``services.validation.normalize_theme_tags``) ->
    hallucination / distorted-eta / exaggeration-phrase validation
    (``services.validation``).

    Never raises: any failure (LLM error, malformed JSON, missing keys,
    validation failure) is caught and reported as
    ``LocalizedRouteCopy(status=ERROR)`` so that a single language's failure
    cannot abort the other languages' ``asyncio.gather`` batch in
    ``localize_all_languages`` (SPEC-LOCALE-001 plan.md §2.2 partial success
    handling).
    """
    try:
        raw = await call_llm_for_localization(
            route_json, target_language, brand_tone, model=model, llm_call=llm_call
        )
        summary = raw["summary"]
        sns_caption = raw["sns_caption"]
        theme_tags = normalize_theme_tags(
            raw.get("theme_tags", []), category=_uniform_stop_category(route_json)
        )

        validate_localized_text_no_hallucination(summary, route_json)
        validate_localized_text_no_hallucination(sns_caption, route_json)
        validate_no_distorted_eta(summary, route_json)
        validate_no_distorted_eta(sns_caption, route_json)
        if not validate_no_exaggeration_phrases(summary) or not validate_no_exaggeration_phrases(
            sns_caption
        ):
            raise ValueError(
                f"exaggeration phrase detected in localized copy (language={target_language.value})"
            )

        return LocalizedRouteCopy(
            language=target_language,
            summary=summary,
            theme_tags=theme_tags,
            sns_caption=sns_caption,
            status=PhaseTwoStatus.SUCCESS,
        )
    except Exception:
        return LocalizedRouteCopy(language=target_language, status=PhaseTwoStatus.ERROR)


async def localize_all_languages(
    route_json: RouteDetail,
    target_languages: list[TargetLanguage],
    brand_tone: str = DEFAULT_BRAND_TONE,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> list[LocalizedRouteCopy]:
    """Localize ``route_json`` into every language in ``target_languages`` in
    parallel via ``asyncio.gather`` (SPEC-LOCALE-001 R1, R4).

    ``return_exceptions=True`` is defensive: ``localize_one_language`` already
    catches all of its own errors and returns a ``status=ERROR`` result, but
    ``gather`` is still configured this way so that an unexpected exception
    escaping that try/except cannot abort sibling language tasks.
    """
    tasks = [
        localize_one_language(route_json, language, brand_tone, model=model, llm_call=llm_call)
        for language in target_languages
    ]
    gathered = await asyncio.gather(*tasks, return_exceptions=True)

    results: list[LocalizedRouteCopy] = []
    for language, item in zip(target_languages, gathered, strict=True):
        if isinstance(item, BaseException):
            results.append(LocalizedRouteCopy(language=language, status=PhaseTwoStatus.ERROR))
        else:
            results.append(item)
    return results
