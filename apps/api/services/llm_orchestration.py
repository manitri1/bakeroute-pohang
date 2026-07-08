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
from models.merchant import (
    LocalizedOfferingItem,
    MerchantContentResponse,
    MerchantProfile,
    OfferingLocalization,
    Phase3Status,
    RecentReview,
    ResponsePolicy,
    ReviewReply,
    SnsDraft,
    SnsDraftType,
)
from models.route import RankedCandidateStore, RouteDetail
from models.store import Category
from services.validation import (
    normalize_theme_tags,
    validate_localized_text_no_hallucination,
    validate_merchant_content_no_hallucination,
    validate_no_distorted_eta,
    validate_no_exaggeration_phrases,
    validate_response_policy_compliance,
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


#
# --- SPEC-MERCHANT-001 (Phase 3 merchant multilingual content) additions ---
#
# Everything below reproduces refs/bakeroute_phase_03.md §2 and implements
# the offering/SNS/review-reply 3-triad pipeline (R1, R2). Unlike
# SYSTEM_PROMPT_TEMPLATE/LOCALIZE_SYSTEM_PROMPT_TEMPLATE above (a single
# system prompt per phase), Phase 3's master prompt bundles 3 steps with 3
# different Temperatures (0.3 / 0.6~0.7 / 0.3~0.4) into ONE prompt; a single
# LLM call cannot honor 3 different Temperatures, so plan.md §1.3 (option A)
# splits it into 3 independently-callable system prompts/functions below,
# each excerpting only its own Step + the CONSTRAINTS relevant to it. Each
# triad follows the exact same DI pattern as call_llm_for_reasons /
# call_llm_for_localization above (render_* -> call_llm_for_* ->
# _default_*_llm_call). Nothing above this point is modified (DDD PRESERVE
# requirement).

# --- Step 1: offering localization (per target language) ---

MERCHANT_OFFERING_SYSTEM_PROMPT_TEMPLATE = """# [SYSTEM ROLE]
당신은 포항 로컬 카페·베이커리·독립서점 사장님을 위한 'BakeRoute 소상공인 AX 어시스턴트'입니다.
당신의 임무는 사장님이 입력한 매장 정보만을 근거로, 관광객 대응용 다국어 상품 설명을 작성하는 것입니다. 당신이 만든 모든 결과물은 사장님의 승인 전까지 외부에 노출되지 않습니다.

# [CONTEXT VARIABLES]
- 매장 프로필 (Merchant Profile): {{ MERCHANT_PROFILE }} (매장명, 업종(business_type: cafe/bakery/bookstore), 상품 리스트)
- 업종별 설명 지침 (Offering Focus Instruction): {{ OFFERING_FOCUS_INSTRUCTION }}
- 브랜드 톤 (Brand Tone): {{ BRAND_TONE }}
- 대상 언어 (Target Language): {{ TARGET_LANGUAGE }}

# [CORE TASK - Step 1: 다국어 상품 설명 생성]
{{ MERCHANT_PROFILE }}의 offerings 목록 각 항목을 {{ TARGET_LANGUAGE }}로 번역·설명하십시오. {{ OFFERING_FOCUS_INSTRUCTION }} 제공되지 않은 원재료, 알레르기 정보, 원산지, 저자·출판 정보를 추가하지 마십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ MERCHANT_PROFILE }}에 없는 사실(원산지, 수상 이력, 고객 수, 저자·출판사 정보 등)을 임의로 생성하지 마십시오. (No Hallucination)
2. 모든 최종 출력은 승인 대기열 UI가 즉시 렌더링할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
"""

OFFERING_LOCALIZATION_TEMPERATURE = 0.3

_MERCHANT_OFFERING_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "name": "merchant_offering_localization",
    "schema": {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "item": {"type": "string"},
                        "description": {"type": "string"},
                    },
                    "required": ["item", "description"],
                },
            }
        },
        "required": ["items"],
    },
}


def _offering_focus_instruction(business_type: Category) -> str:
    """Pure function: cafe/bakery -> ingredient/taste focus, bookstore ->
    plot-summary/recommendation-reason focus (plan.md §1.1, spec.md R1).

    Deliberately a data-driven return-value lookup, not an if/else branch
    threaded through the calling code, per manager-strategy's approved
    design decision #2.
    """
    if business_type == Category.BOOKSTORE:
        return "독립서점이므로 큐레이션 도서의 줄거리 요약과 추천 이유를 중심으로 작성하십시오."
    return "카페/베이커리이므로 메뉴의 재료·맛 특징을 중심으로 작성하십시오."


def render_merchant_offering_system_prompt(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    target_language: TargetLanguage,
) -> str:
    """Substitute CONTEXT VARIABLES into MERCHANT_OFFERING_SYSTEM_PROMPT_TEMPLATE.

    Uses ``str.replace`` (not ``str.format``), matching
    ``render_localize_system_prompt``'s reasoning: the rendered payload
    embeds a JSON-serialized ``MerchantProfile``, which would require
    escaping literal braces for ``str.format()``. Pure function.
    """
    merchant_profile_json = json.dumps(merchant_profile.model_dump(mode="json"), ensure_ascii=False)
    rendered = MERCHANT_OFFERING_SYSTEM_PROMPT_TEMPLATE.replace(
        "{{ MERCHANT_PROFILE }}", merchant_profile_json
    )
    rendered = rendered.replace(
        "{{ OFFERING_FOCUS_INSTRUCTION }}",
        _offering_focus_instruction(merchant_profile.business_type),
    )
    rendered = rendered.replace("{{ BRAND_TONE }}", brand_tone)
    rendered = rendered.replace("{{ TARGET_LANGUAGE }}", target_language.value)
    return rendered


async def _default_merchant_offering_llm_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    model: str,
) -> str:
    """Thin OpenAI Chat Completions wrapper for Step 1 (offering localization).

    Kept separate from the other ``_default_*_llm_call`` functions because it
    must attach ``_MERCHANT_OFFERING_RESPONSE_JSON_SCHEMA`` specifically.
    Swappable via dependency injection (``call_llm_for_merchant_offering(...,
    llm_call=fake)``) in unit tests.
    """
    client = AsyncOpenAI()
    response = await client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": _MERCHANT_OFFERING_RESPONSE_JSON_SCHEMA,
        },
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM response contained no content")
    return content


async def call_llm_for_merchant_offering(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    target_language: TargetLanguage,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> dict[str, Any]:
    """Call the LLM to localize ``merchant_profile.offerings`` into a single
    ``target_language`` (SPEC-MERCHANT-001 R1, Step 1).

    Returns the parsed JSON dict:
    ``{"items": [{"item": str, "description": str}, ...]}``.
    """
    system_prompt = render_merchant_offering_system_prompt(
        merchant_profile, brand_tone, target_language
    )
    user_prompt = (
        "위 컨텍스트를 바탕으로 지정된 JSON 스키마에 맞춰 다국어 상품 설명을 생성하십시오."
    )

    call_fn = llm_call or _default_merchant_offering_llm_call
    raw_content = await call_fn(
        system_prompt, user_prompt, OFFERING_LOCALIZATION_TEMPERATURE, model
    )
    return json.loads(raw_content)


async def _generate_offering_localization_for_language(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    target_language: TargetLanguage,
    recent_reviews: list[RecentReview],
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> OfferingLocalization:
    """Run Step 1 for a single language: LLM call -> hallucination validation.

    Never raises: any failure (LLM error, malformed JSON, missing keys,
    hallucination) is caught and reported as
    ``OfferingLocalization(status=ERROR)`` so a single language's failure
    cannot abort the other languages' ``asyncio.gather`` batch in
    ``generate_offering_localization_all_languages`` (SPEC-MERCHANT-001
    plan.md §1.3, mirroring SPEC-LOCALE-001's partial-success handling).
    """
    try:
        raw = await call_llm_for_merchant_offering(
            merchant_profile, brand_tone, target_language, model=model, llm_call=llm_call
        )
        items: list[LocalizedOfferingItem] = []
        for raw_item in raw["items"]:
            description = raw_item["description"]
            validate_merchant_content_no_hallucination(
                description, merchant_profile, recent_reviews
            )
            items.append(LocalizedOfferingItem(item=raw_item["item"], description=description))

        return OfferingLocalization(
            language=target_language, items=items, status=Phase3Status.SUCCESS
        )
    except Exception:
        return OfferingLocalization(language=target_language, status=Phase3Status.ERROR)


async def generate_offering_localization_all_languages(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    target_languages: list[TargetLanguage],
    recent_reviews: list[RecentReview],
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> list[OfferingLocalization]:
    """Localize ``merchant_profile.offerings`` into every language in
    ``target_languages`` in parallel via ``asyncio.gather`` (SPEC-MERCHANT-001
    R1), mirroring ``localize_all_languages``.

    ``return_exceptions=True`` is defensive:
    ``_generate_offering_localization_for_language`` already catches all of
    its own errors and returns a ``status=ERROR`` result, but ``gather`` is
    still configured this way so an unexpected exception escaping that
    try/except cannot abort sibling language tasks.
    """
    tasks = [
        _generate_offering_localization_for_language(
            merchant_profile, brand_tone, language, recent_reviews, model=model, llm_call=llm_call
        )
        for language in target_languages
    ]
    gathered = await asyncio.gather(*tasks, return_exceptions=True)

    results: list[OfferingLocalization] = []
    for language, item in zip(target_languages, gathered, strict=True):
        if isinstance(item, BaseException):
            results.append(OfferingLocalization(language=language, status=Phase3Status.ERROR))
        else:
            results.append(item)
    return results


# --- Step 2: SNS draft generation (3 types, brand-tone driven, not per-language) ---

MERCHANT_SNS_SYSTEM_PROMPT_TEMPLATE = """# [SYSTEM ROLE]
당신은 포항 로컬 카페·베이커리·독립서점 사장님을 위한 'BakeRoute 소상공인 AX 어시스턴트'입니다.
당신의 임무는 사장님이 입력한 매장 정보만을 근거로, 관광객 대응용 SNS 게시글 초안을 작성하는 것입니다. 당신이 만든 모든 결과물은 사장님의 승인 전까지 외부에 노출되지 않습니다.

# [CONTEXT VARIABLES]
- 매장 프로필 (Merchant Profile): {{ MERCHANT_PROFILE }}
- 브랜드 톤 (Brand Tone): {{ BRAND_TONE }}

# [CORE TASK - Step 2: SNS 게시글 초안 3종 생성]
{{ BRAND_TONE }}에 맞춰 관광객 타깃 SNS 게시글 3종(짧은 홍보형 short_promo, 시즌 이벤트형 seasonal_event, 스토리텔링형 storytelling)을 작성하십시오. 검증되지 않은 수상 이력·순위·통계는 언급하지 마십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ MERCHANT_PROFILE }}에 없는 사실(원산지, 수상 이력, 고객 수 등)을 임의로 생성하지 마십시오. (No Hallucination)
2. 모든 최종 출력은 승인 대기열 UI가 즉시 렌더링할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
"""

SNS_DRAFT_TEMPERATURE = 0.65

_MERCHANT_SNS_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "name": "merchant_sns_drafts",
    "schema": {
        "type": "object",
        "properties": {
            "drafts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {
                            "type": "string",
                            "enum": ["short_promo", "seasonal_event", "storytelling"],
                        },
                        "text": {"type": "string"},
                    },
                    "required": ["type", "text"],
                },
            }
        },
        "required": ["drafts"],
    },
}


def render_merchant_sns_system_prompt(merchant_profile: MerchantProfile, brand_tone: str) -> str:
    """Substitute CONTEXT VARIABLES into MERCHANT_SNS_SYSTEM_PROMPT_TEMPLATE. Pure function."""
    merchant_profile_json = json.dumps(merchant_profile.model_dump(mode="json"), ensure_ascii=False)
    rendered = MERCHANT_SNS_SYSTEM_PROMPT_TEMPLATE.replace(
        "{{ MERCHANT_PROFILE }}", merchant_profile_json
    )
    rendered = rendered.replace("{{ BRAND_TONE }}", brand_tone)
    return rendered


async def _default_merchant_sns_llm_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    model: str,
) -> str:
    """Thin OpenAI Chat Completions wrapper for Step 2 (SNS drafts).

    Kept separate from the other ``_default_*_llm_call`` functions because it
    must attach ``_MERCHANT_SNS_RESPONSE_JSON_SCHEMA`` specifically.
    """
    client = AsyncOpenAI()
    response = await client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_schema", "json_schema": _MERCHANT_SNS_RESPONSE_JSON_SCHEMA},
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM response contained no content")
    return content


async def call_llm_for_merchant_sns(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> dict[str, Any]:
    """Call the LLM to generate the 3 SNS drafts (SPEC-MERCHANT-001 R2, Step 2).

    Returns the parsed JSON dict: ``{"drafts": [{"type": str, "text": str}, ...]}``.
    """
    system_prompt = render_merchant_sns_system_prompt(merchant_profile, brand_tone)
    user_prompt = (
        "위 컨텍스트를 바탕으로 지정된 JSON 스키마에 맞춰 SNS 게시글 초안 3종을 생성하십시오."
    )

    call_fn = llm_call or _default_merchant_sns_llm_call
    raw_content = await call_fn(system_prompt, user_prompt, SNS_DRAFT_TEMPERATURE, model)
    return json.loads(raw_content)


async def generate_merchant_sns_drafts(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    recent_reviews: list[RecentReview] | None = None,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> list[SnsDraft]:
    """Run Step 2 end-to-end: LLM call -> hallucination validation per draft.

    Unlike Step 1 (per-language partial success), Step 2 is a single call
    covering all 3 draft types; any hallucination raises and propagates
    (caller -- ``generate_merchant_content`` -- surfaces this as a total
    Step 2 failure, per manager-strategy's approved design decision #6).
    ``recent_reviews`` (optional) only widens the hallucination whitelist so
    a draft that legitimately paraphrases a customer review is not
    incorrectly flagged; it does not change what Step 2 generates.
    """
    raw = await call_llm_for_merchant_sns(
        merchant_profile, brand_tone, model=model, llm_call=llm_call
    )
    whitelist_reviews = recent_reviews or []
    drafts: list[SnsDraft] = []
    for raw_draft in raw["drafts"]:
        text = raw_draft["text"]
        validate_merchant_content_no_hallucination(text, merchant_profile, whitelist_reviews)
        drafts.append(SnsDraft(type=SnsDraftType(raw_draft["type"]), text=text))
    return drafts


# --- Step 3: review-reply drafting ---

MERCHANT_REVIEW_REPLY_SYSTEM_PROMPT_TEMPLATE = """# [SYSTEM ROLE]
당신은 포항 로컬 카페·베이커리·독립서점 사장님을 위한 'BakeRoute 소상공인 AX 어시스턴트'입니다.
당신의 임무는 사장님이 입력한 매장 정보와 실제 대응 방침만을 근거로, 최근 리뷰에 대한 정중한 응대 문안을 작성하는 것입니다. 당신이 만든 모든 결과물은 사장님의 승인 전까지 외부에 노출되지 않습니다.

# [CONTEXT VARIABLES]
- 매장 프로필 (Merchant Profile): {{ MERCHANT_PROFILE }}
- 최근 리뷰 (Recent Reviews): {{ RECENT_REVIEWS }} (각 항목에 review_ref, rating, text, sentiment 포함)
- 매장 대응 방침 (Response Policy): {{ RESPONSE_POLICY }} (사장님이 실제로 약속 가능한 조치만 포함)

# [CORE TASK - Step 3: 리뷰 응대 문안 제안]
{{ RECENT_REVIEWS }}의 각 항목에 대해 review_ref를 그대로 사용해 감정 라벨(긍정/부정)에 따라 정중한 응대 문안을 작성하십시오. 부정 리뷰 응대 시 {{ RESPONSE_POLICY }}에 명시된 조치만 언급하고, 사장님이 약속하지 않은 보상·조치를 임의로 제안하지 마십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ MERCHANT_PROFILE }}과 {{ RECENT_REVIEWS }}에 없는 사실을 임의로 생성하지 마십시오. (No Hallucination)
2. 리뷰 응대 문안에서 법적/금전적 약속(환불율, 손해배상 등)은 {{ RESPONSE_POLICY }}에 명시된 범위를 초과하지 마십시오.
3. 모든 최종 출력은 승인 대기열 UI가 즉시 렌더링할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
"""

REVIEW_REPLY_TEMPERATURE = 0.35

_MERCHANT_REVIEW_REPLY_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "name": "merchant_review_replies",
    "schema": {
        "type": "object",
        "properties": {
            "replies": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "review_ref": {"type": "string"},
                        "reply": {"type": "string"},
                    },
                    "required": ["review_ref", "reply"],
                },
            }
        },
        "required": ["replies"],
    },
}


def _assign_review_refs(recent_reviews: list[RecentReview]) -> list[dict[str, Any]]:
    """Deterministically assign ``{sentiment}_{NN}`` refs (e.g. ``positive_01``),
    matching refs/bakeroute_phase_03.md §3 Output Data's ``review_ref`` naming.

    Computed here (not left to the LLM) so ``review_ref`` values are always
    stable/reproducible; the LLM is only asked to echo the ref it was given
    (see MERCHANT_REVIEW_REPLY_SYSTEM_PROMPT_TEMPLATE Step 3 instruction).
    """
    counters: dict[str, int] = {}
    enriched: list[dict[str, Any]] = []
    for review in recent_reviews:
        sentiment_key = review.sentiment.value
        counters[sentiment_key] = counters.get(sentiment_key, 0) + 1
        enriched.append(
            {
                "review_ref": f"{sentiment_key}_{counters[sentiment_key]:02d}",
                "rating": review.rating,
                "text": review.text,
                "sentiment": sentiment_key,
            }
        )
    return enriched


def render_merchant_review_reply_system_prompt(
    merchant_profile: MerchantProfile,
    recent_reviews: list[RecentReview],
    response_policy: ResponsePolicy,
) -> str:
    """Substitute CONTEXT VARIABLES into MERCHANT_REVIEW_REPLY_SYSTEM_PROMPT_TEMPLATE.

    ``recent_reviews`` is enriched with deterministic ``review_ref`` values
    (``_assign_review_refs``) before being embedded, so the LLM only needs to
    echo the given ref rather than invent one. Pure function.
    """
    merchant_profile_json = json.dumps(merchant_profile.model_dump(mode="json"), ensure_ascii=False)
    recent_reviews_json = json.dumps(_assign_review_refs(recent_reviews), ensure_ascii=False)
    response_policy_json = json.dumps(response_policy.model_dump(mode="json"), ensure_ascii=False)

    rendered = MERCHANT_REVIEW_REPLY_SYSTEM_PROMPT_TEMPLATE.replace(
        "{{ MERCHANT_PROFILE }}", merchant_profile_json
    )
    rendered = rendered.replace("{{ RECENT_REVIEWS }}", recent_reviews_json)
    rendered = rendered.replace("{{ RESPONSE_POLICY }}", response_policy_json)
    return rendered


async def _default_merchant_review_reply_llm_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    model: str,
) -> str:
    """Thin OpenAI Chat Completions wrapper for Step 3 (review replies).

    Kept separate from the other ``_default_*_llm_call`` functions because it
    must attach ``_MERCHANT_REVIEW_REPLY_RESPONSE_JSON_SCHEMA`` specifically.
    """
    client = AsyncOpenAI()
    response = await client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": _MERCHANT_REVIEW_REPLY_RESPONSE_JSON_SCHEMA,
        },
    )
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("LLM response contained no content")
    return content


async def call_llm_for_merchant_review_reply(
    merchant_profile: MerchantProfile,
    recent_reviews: list[RecentReview],
    response_policy: ResponsePolicy,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> dict[str, Any]:
    """Call the LLM to draft review replies (SPEC-MERCHANT-001 R2, Step 3).

    Returns the parsed JSON dict:
    ``{"replies": [{"review_ref": str, "reply": str}, ...]}``.
    """
    system_prompt = render_merchant_review_reply_system_prompt(
        merchant_profile, recent_reviews, response_policy
    )
    user_prompt = "위 컨텍스트를 바탕으로 지정된 JSON 스키마에 맞춰 리뷰 응대 문안을 생성하십시오."

    call_fn = llm_call or _default_merchant_review_reply_llm_call
    raw_content = await call_fn(system_prompt, user_prompt, REVIEW_REPLY_TEMPERATURE, model)
    return json.loads(raw_content)


async def generate_merchant_review_replies(
    merchant_profile: MerchantProfile,
    recent_reviews: list[RecentReview],
    response_policy: ResponsePolicy,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> list[ReviewReply]:
    """Run Step 3 end-to-end: LLM call -> hallucination + response_policy validation.

    Any validation failure (hallucination or an out-of-policy commitment)
    raises and propagates -- Step 3, like Step 2, is a single call with no
    per-item partial success (manager-strategy's approved design decision #6).
    """
    raw = await call_llm_for_merchant_review_reply(
        merchant_profile, recent_reviews, response_policy, model=model, llm_call=llm_call
    )
    replies: list[ReviewReply] = []
    for raw_reply in raw["replies"]:
        reply_text = raw_reply["reply"]
        validate_merchant_content_no_hallucination(reply_text, merchant_profile, recent_reviews)
        validate_response_policy_compliance(reply_text, response_policy)
        replies.append(ReviewReply(review_ref=raw_reply["review_ref"], reply=reply_text))
    return replies


# --- Orchestration merge (Step 1 + Step 2 + Step 3 in parallel) ---


async def generate_merchant_content(
    merchant_profile: MerchantProfile,
    brand_tone: str,
    target_languages: list[TargetLanguage],
    recent_reviews: list[RecentReview],
    response_policy: ResponsePolicy,
    *,
    model: str = DEFAULT_MODEL,
    llm_call: LLMCallFn | None = None,
) -> MerchantContentResponse:
    """Run the full Phase 3 pipeline: Step 1 (per-language) + Step 2 + Step 3,
    all concurrently via a single ``asyncio.gather`` (SPEC-MERCHANT-001 R1,
    R2; manager-strategy's approved design decision #6).

    Step 1 allows per-language partial success/failure (its own internal
    ``asyncio.gather`` in ``generate_offering_localization_all_languages``
    never raises). Step 2/Step 3 have no partial-success concept (each is a
    single non-language-partitioned call); a hallucination or
    response_policy violation there raises and propagates out of this
    function entirely, for the router to translate into an HTTP 502.
    """
    offering_task = generate_offering_localization_all_languages(
        merchant_profile,
        brand_tone,
        target_languages,
        recent_reviews,
        model=model,
        llm_call=llm_call,
    )
    sns_task = generate_merchant_sns_drafts(
        merchant_profile, brand_tone, recent_reviews, model=model, llm_call=llm_call
    )
    review_task = generate_merchant_review_replies(
        merchant_profile, recent_reviews, response_policy, model=model, llm_call=llm_call
    )

    offering_result, sns_result, review_result = await asyncio.gather(
        offering_task, sns_task, review_task, return_exceptions=True
    )

    # Step 1 (generate_offering_localization_all_languages) never raises by
    # design (each language's failure is caught individually); re-raising
    # here if it somehow ever does is defensive, not expected in practice.
    if isinstance(offering_result, BaseException):
        raise offering_result
    if isinstance(sns_result, BaseException):
        raise sns_result
    if isinstance(review_result, BaseException):
        raise review_result

    phase_3_status = (
        Phase3Status.SUCCESS
        if all(item.status == Phase3Status.SUCCESS for item in offering_result)
        else Phase3Status.ERROR
    )

    return MerchantContentResponse(
        phase_3_status=phase_3_status,
        offering_localization=offering_result,
        sns_drafts=sns_result,
        review_replies=review_result,
    )
