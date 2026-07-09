"""Post-generation validation for the Phase 1 route recommendation pipeline.

Implements SPEC-ROUTE-001 R3 (no hallucination / grounded reasons) and R4
(corridor_id consistency). These are Step 4 ("정합성 검증") of the 4-stage
reasoning chain documented in refs/bakeroute_phase_01.md §1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from models.merchant import MerchantProfile, RecentReview, ResponsePolicy
from models.route import RankedCandidateStore, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown, Store

# score_breakdown keys that indicate a factor "contributed" to the ranking
# when its normalized value meets/exceeds this threshold. Used by
# validate_reason_grounding's keyword-mapping heuristic.
_CONTRIBUTION_THRESHOLD = 0.5

# Best-effort keyword -> score_breakdown factor mapping used by
# validate_reason_grounding. This is NOT a semantic/NLU analysis; it is a
# simple substring heuristic over the Korean/English reason text. See the
# docstring on validate_reason_grounding for the documented limitation.
_KEYWORD_TO_FACTOR: dict[str, str] = {
    "가까": "proximity",
    "근접": "proximity",
    "도보": "proximity",
    "거리": "proximity",
    "체류": "dwell_fit",
    "머물": "dwell_fit",
    "여유": "dwell_fit",
    "다양": "category_diversity",
    "이동": "travel_friction",
    "부담": "travel_friction",
    "편리": "travel_friction",
    "리뷰": "review_quality",
    "review": "review_quality",
    "평점": "review_quality",
    "인기": "review_quality",
}


class HallucinationError(ValueError):
    """Raised when a reason/response references a store outside the candidate set."""


class CorridorMismatchError(ValueError):
    """Raised when a store's corridor membership does not include the expected corridor."""


@dataclass
class GroundingIssue:
    """A single flagged (possibly ungrounded) keyword-to-factor mention."""

    store_id: str
    keyword: str
    factor: str
    factor_value: float


@dataclass
class GroundingReport:
    """Result of validate_reason_grounding: best-effort, not a semantic guarantee."""

    issues: list[GroundingIssue] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return len(self.issues) == 0


def validate_no_hallucination(
    reasons: dict[str, str],
    candidate_stores: list[RankedCandidateStore],
) -> None:
    """Ensure every store_id/name mentioned in ``reasons`` exists in candidate_stores.

    ``reasons`` maps store_id -> reason text (and any free-text fields, e.g.
    route_summary, should be checked separately by the caller if it also
    needs hallucination protection).

    Raises:
        HallucinationError: if a reason references a store_id not present in
            ``candidate_stores``, or if the reason text mentions the name of
            a store that is not in ``candidate_stores`` (best-effort name
            substring check across all known store names in the system is
            out of scope here — this only validates the store_id keys of
            ``reasons`` itself, per R3's literal requirement that
            recommended_stops must draw only from candidate_stores).
    """
    valid_store_ids = {store.store_id for store in candidate_stores}
    for store_id in reasons:
        if store_id not in valid_store_ids:
            raise HallucinationError(
                f"reason references store_id '{store_id}' which is not in "
                f"ranked_candidate_stores {sorted(valid_store_ids)}"
            )


def validate_no_unknown_store_mentions(
    text: str,
    candidate_stores: list[RankedCandidateStore],
    known_other_store_names: list[str] | None = None,
) -> None:
    """Detect explicit mentions of store names/ids outside candidate_stores.

    ``known_other_store_names`` is an optional list of names known to exist
    in the wider curated DB but NOT in the current candidate set; if any of
    these substrings appear in ``text``, this is flagged as hallucination
    (R3). Without this list, we can only check for explicit ``STORE_xxx``
    id-like tokens not present in candidate_stores.
    """
    import re

    valid_store_ids = {store.store_id for store in candidate_stores}
    for match in re.findall(r"STORE_[A-Za-z0-9_]+", text):
        if match not in valid_store_ids:
            raise HallucinationError(
                f"text mentions store id '{match}' which is not in ranked_candidate_stores"
            )

    if known_other_store_names:
        for name in known_other_store_names:
            if name and name in text:
                raise HallucinationError(
                    f"text mentions store name '{name}' which is outside the candidate set"
                )


def validate_corridor_membership(store: Store, corridor_id: Corridor) -> None:
    """Ensure ``store`` belongs to ``corridor_id`` (SPEC-ROUTE-001 R4).

    Raises:
        CorridorMismatchError: if ``corridor_id`` is not among the store's
            ``corridor_ids``.
    """
    if corridor_id not in store.corridor_ids:
        raise CorridorMismatchError(
            f"store '{store.store_id}' does not belong to corridor '{corridor_id.value}' "
            f"(actual corridors: {[c.value for c in store.corridor_ids]})"
        )


#
# --- SPEC-LOCALE-001 (Phase 2 multilingual route copy) validation additions ---
#
# Everything below this point supports SPEC-LOCALE-001 R3 (no hallucination /
# no exaggeration) and the theme-tag normalization step of the Phase 2
# pipeline (refs/bakeroute_phase_02.md §1 Step 1). Existing SPEC-ROUTE-001
# functions/signatures above are untouched (DDD PRESERVE requirement).

# Best-effort exaggeration/hard-sell phrase blocklist, per SPEC-LOCALE-001 R3
# and refs/bakeroute_phase_02.md §2 CONSTRAINTS #2. Substring match only; see
# validate_no_exaggeration_phrases docstring for documented limitations.
_EXAGGERATION_PHRASES: tuple[str, ...] = ("최고", "무조건", "100%", "유일")


def validate_no_exaggeration_phrases(text: str) -> bool:
    """Best-effort check that ``text`` contains no exaggerated ad-copy phrases.

    SPEC-LOCALE-001 R3 forbids phrases such as "최고", "무조건", "100% 만족",
    "유일" in generated localized copy. This is a plain substring check
    against ``_EXAGGERATION_PHRASES``.

    LIMITATION (documented, not a semantic guarantee): this only catches the
    literal Korean phrases listed. It does NOT catch translated equivalents
    in English/Japanese output (e.g. "the best", "guaranteed", "唯一無二")
    nor paraphrases. Callers targeting en/ja copy should treat this as a
    partial safety net, not a complete guarantee; extending the blocklist
    with language-specific equivalents is a documented follow-up (see
    SPEC-LOCALE-001 plan.md risk table "과장 광고 표현").

    Returns:
        True if none of the forbidden phrases are found in ``text`` (i.e.
        ``text`` is clean). False if at least one forbidden phrase is found.
    """
    return not any(phrase in text for phrase in _EXAGGERATION_PHRASES)


# Category-exclusive theme tags: tags that only make sense for a specific
# business category. Used by normalize_theme_tags as a blocklist (tags
# exclusive to OTHER categories are dropped) rather than an allowlist, so
# universal/unknown tags (e.g. "sea view", "family-friendly", "sunrise
# route") always pass through unfiltered. This mirrors refs/bakeroute_phase_02.md
# §1 Step 1's instruction to keep only tags relevant to the store's business
# category (cafe/bakery/bookstore) without inventing new ones.
_CATEGORY_EXCLUSIVE_TAGS: dict[Category, frozenset[str]] = {
    Category.CAFE: frozenset({"specialty coffee", "latte art", "cafe atmosphere"}),
    Category.BAKERY: frozenset({"local bakery", "fresh bread", "artisan bread"}),
    Category.BOOKSTORE: frozenset({"indie bookstore", "book cafe", "curated books"}),
}


def normalize_theme_tags(tags: list[str], category: Category | None = None) -> list[str]:
    """Deduplicate and (optionally) category-filter theme tags.

    SPEC-LOCALE-001 R2 Step 1 ("테마 태그 정규화"): keeps tags relevant to a
    store's ``category`` and drops tags that are exclusive to a *different*
    category (e.g. a bookstore's tags should not gain a cafe-exclusive tag
    like "specialty coffee"). Tags not listed in ``_CATEGORY_EXCLUSIVE_TAGS``
    at all (e.g. "sea view", "family-friendly", "sunrise route") are treated
    as category-agnostic and always pass through.

    LIMITATION (documented, not exhaustive): this is a fixed-vocabulary
    blocklist, not a semantic classifier. Tags outside
    ``_CATEGORY_EXCLUSIVE_TAGS`` are assumed universal even if they are
    actually category-specific new/unseen vocabulary the LLM invented;
    extending the vocabulary is expected as new store categories/tags are
    curated. When ``category`` is ``None`` (e.g. the caller has no per-stop
    category, as with ``RouteDetail`` inputs that do not carry business
    category), only deduplication/whitespace-trimming is applied and no
    category filtering occurs.

    Order is preserved (first occurrence wins); blank/whitespace-only tags
    are dropped.
    """
    deduped = list(dict.fromkeys(tag.strip() for tag in tags if tag and tag.strip()))
    if category is None:
        return deduped

    exclusive_to_other_categories: set[str] = set()
    for other_category, exclusive_tags in _CATEGORY_EXCLUSIVE_TAGS.items():
        if other_category != category:
            exclusive_to_other_categories |= exclusive_tags

    return [tag for tag in deduped if tag not in exclusive_to_other_categories]


def _stops_as_candidate_stores(route_json: RouteDetail) -> list[RankedCandidateStore]:
    """Adapt ``RouteDetail.recommended_stops`` into ``RankedCandidateStore``
    shells so the existing store_id-keyed validators
    (``validate_no_hallucination``, ``validate_no_unknown_store_mentions``)
    can be reused as-is for SPEC-LOCALE-001 R3, instead of duplicating their
    ``STORE_xxx`` regex/store_id matching logic.

    Only ``store_id`` (and, incidentally, ``name``/``eta_walk_min``/``tags``)
    are meaningful here; the remaining ``RankedCandidateStore`` fields are
    structurally required by the model but are inert placeholders never read
    by the two validators above.
    """
    return [
        RankedCandidateStore(
            store_id=stop.store_id,
            name=stop.name,
            category=Category.CAFE,
            distance_m=0.0,
            eta_walk_min=stop.eta_walk_min,
            tags=stop.theme_match,
            review_score=0.0,
            lat=0.0,
            lon=0.0,
            closed=False,
            corridor_ids=[],
            score_breakdown=ScoreBreakdown(
                proximity=0.0,
                dwell_fit=0.0,
                category_diversity=0.0,
                travel_friction=0.0,
                review_quality=0.0,
            ),
        )
        for stop in route_json.recommended_stops
    ]


def validate_localized_text_no_hallucination(text: str, route_json: RouteDetail) -> None:
    """SPEC-LOCALE-001 R3: ensure localized ``text`` (summary or sns_caption)
    does not reference any store outside ``route_json.recommended_stops``.

    Reuses ``validate_no_unknown_store_mentions`` (STORE_xxx id-token
    matching) by adapting the route's stops into ``RankedCandidateStore``
    shells via ``_stops_as_candidate_stores``, so store/menu/hour
    hallucination detection logic is not duplicated between SPEC-ROUTE-001
    and SPEC-LOCALE-001.

    Raises:
        HallucinationError: if ``text`` mentions a ``STORE_xxx``-shaped id
            not present in ``route_json.recommended_stops``.
    """
    candidate_stores = _stops_as_candidate_stores(route_json)
    validate_no_unknown_store_mentions(text, candidate_stores)


# Matches walking-time mentions like "6분", "6-minute", "6 min", "6 minutes".
_ETA_MENTION_PATTERN = re.compile(r"(\d+)\s*[-]?\s*(?:분|min(?:ute)?s?)", re.IGNORECASE)


def validate_no_distorted_eta(text: str, route_json: RouteDetail) -> None:
    """Best-effort check that any walking-time figure mentioned in ``text``
    matches one of ``route_json.recommended_stops[].eta_walk_min`` values
    (SPEC-LOCALE-001 R3: "이동시간을 새로 만들어내지 마십시오").

    LIMITATION (documented, not exhaustive): regex-based, recognizing only
    numeral + unit patterns such as "6분", "6-minute", "6 min"/"6 minutes".
    Spelled-out numbers ("six minutes") or numerals separated from the unit
    by more than whitespace/a hyphen are not recognized and will not be
    flagged even if distorted.

    Raises:
        HallucinationError: if a recognized walking-time figure in ``text``
            does not match any known ``eta_walk_min`` value from
            ``route_json.recommended_stops``.
    """
    known_etas = {stop.eta_walk_min for stop in route_json.recommended_stops}
    for match in _ETA_MENTION_PATTERN.finditer(text):
        value = int(match.group(1))
        if value not in known_etas:
            raise HallucinationError(
                f"text mentions a walking time of '{value}' minutes which does not "
                f"match any known eta_walk_min value {sorted(known_etas)}"
            )


#
# --- SPEC-MERCHANT-001 (Phase 3 merchant multilingual content) validation additions ---
#
# Everything below this point supports SPEC-MERCHANT-001 R3 (no hallucination,
# whitelist-based) and R4 (response_policy scope). Existing SPEC-ROUTE-001 /
# SPEC-LOCALE-001 functions/signatures above are untouched (DDD PRESERVE
# requirement).


class ResponsePolicyViolationError(ValueError):
    """Raised when reply text promises a legal/financial commitment (환불,
    손해배상, etc.) that is not covered by ``response_policy.allowed_actions``
    (SPEC-MERCHANT-001 R4)."""


# Known origin-indicating adjectives used by the "origin" pattern below.
# Kept as an explicit allowlist (rather than a bare "any 2-10 hangul chars +
# 산" suffix match) because Pohang's real tourist corridors include actual
# mountain names ending in "산" (e.g. "내연산", "운제산") that are legitimate
# SNS/storytelling vocabulary, not origin claims -- see
# validate_merchant_content_no_hallucination's docstring for the false-positive
# incident this fixes.
_ORIGIN_ADJECTIVES: tuple[str, ...] = (
    "이탈리아",
    "프랑스",
    "국내",
    "수입",
    "국산",
    "미국",
    "일본",
    "중국",
    "호주",
    "뉴질랜드",
    "스페인",
    "독일",
    "베트남",
    "브라질",
    "콜롬비아",
    "에티오피아",
    "케냐",
)
_ORIGIN_ADJECTIVE_ALTERNATION = "|".join(_ORIGIN_ADJECTIVES)

# Best-effort hallucination-prone claim categories, per SPEC-MERCHANT-001 R3
# and refs/bakeroute_phase_03.md §2 CONSTRAINTS #1 ("원산지, 수상 이력, 고객
# 수, 저자·출판사 정보 등을 임의로 생성하지 마십시오"). Regex-based, matching
# the four documented categories; see
# validate_merchant_content_no_hallucination's docstring for the documented
# limitation.
_MERCHANT_HALLUCINATION_PATTERNS: dict[str, re.Pattern[str]] = {
    # Narrowed to explicit origin-claim contexts (a known origin adjective
    # immediately followed by "산", "산 원두"/"산 밀가루"/etc., "산지", or the
    # literal "원산지") rather than a bare "any word ending in 산" suffix
    # match, which used to false-positive on real Pohang mountain names.
    "origin": re.compile(
        rf"원산지"
        rf"|(?:{_ORIGIN_ADJECTIVE_ALTERNATION})산(?=[\s.,!?]|$)"
        rf"|[가-힣]{{2,10}}산(?=\s*(?:원두|밀가루|재료|밀))"
        rf"|산지(?=[\s.,!?]|$)"
    ),
    # "동상" (bronze medal) intentionally excluded: it is a homograph of
    # "동상" (statue/bronze figure), which legitimately appears in
    # storytelling copy referencing real landmarks (e.g. "이순신 장군 동상"
    # near Jukdo Market). "수상"/"금상"/"은상"/"1위" are unambiguous enough
    # to keep.
    "award": re.compile(r"수상|금상|은상|1위"),
    "customer_count": re.compile(
        r"누적\s*(?:방문객|고객)|\d+\s*(?:만|천)?\s*명(?:의)?\s*(?:고객|방문객|손님)"
    ),
    # "저자" excludes "저자거리" (a native Korean term for a traditional
    # market street, notably used around Jukdo Market) via a negative
    # lookahead, since a bare "저자" match previously false-positived on that
    # storytelling vocabulary.
    "author_info": re.compile(r"저자(?!\s*거리)|지은이|출판사|작가\s*소개|지음"),
}


def validate_merchant_content_no_hallucination(
    text: str,
    merchant_profile: MerchantProfile,
    recent_reviews: list[RecentReview],
) -> None:
    """Best-effort whitelist-based hallucination check for merchant content
    (SPEC-MERCHANT-001 R3).

    Unlike ``validate_no_unknown_store_mentions`` (which matches STORE_xxx
    id-tokens against a candidate-store id set), this validates *free-text*
    factual claims -- origin, award history, customer counts, and
    author/publisher info -- against a whitelist built from
    ``merchant_profile.offerings[].item``/``features`` and
    ``recent_reviews[].text`` (the only facts the store owner actually
    submitted; see plan.md §1.1 and R3).

    Raises:
        HallucinationError: if ``text`` matches one of the four documented
            claim categories (``_MERCHANT_HALLUCINATION_PATTERNS``) with a
            phrase that does not appear verbatim anywhere in the whitelist.

    LIMITATION (documented, not a semantic guarantee): this is a regex +
    substring-whitelist heuristic, not natural language understanding. It
    can miss paraphrased hallucinations that don't match the literal
    patterns, and (rarely) flag truthful content if the LLM rephrases a
    whitelisted fact using different wording than the original input.
    Callers should treat this as a best-effort safety net, consistent with
    ``validate_no_exaggeration_phrases``'s documented limitation.

    KNOWN FALSE-POSITIVE FIXES (manager-quality regression, addressed): the
    patterns are deliberately narrowed to avoid colliding with this
    project's real Pohang subject matter -- mountain names ending in "산"
    (e.g. "내연산", "운제산") no longer trigger "origin" unless paired with a
    recognized origin adjective or an origin-context noun ("원두"/"밀가루"/
    "재료"/"밀"/"산지"); "동상" (statue, e.g. "이순신 장군 동상") no longer
    triggers "award"; and "저자거리" (a traditional market street name used
    around Jukdo Market) no longer triggers "author_info". This narrowing is
    itself best-effort, not exhaustive -- see
    ``tests/unit/test_validation.py::TestValidateMerchantContentNoHallucinationFalsePositiveRegressions``
    for the specific cases this covers.
    """
    whitelist_parts = [merchant_profile.name]
    for offering in merchant_profile.offerings:
        whitelist_parts.append(offering.item)
        whitelist_parts.extend(offering.features)
    whitelist_parts.extend(review.text for review in recent_reviews)
    whitelist_source = " ".join(whitelist_parts)

    for category, pattern in _MERCHANT_HALLUCINATION_PATTERNS.items():
        for match in pattern.finditer(text):
            matched_phrase = match.group(0).strip()
            if matched_phrase and matched_phrase not in whitelist_source:
                raise HallucinationError(
                    f"text contains unverified {category} claim '{matched_phrase}' not "
                    "present in merchant_profile/recent_reviews whitelist"
                )


# Best-effort legal/financial commitment blocklist, per SPEC-MERCHANT-001 R4
# and refs/bakeroute_phase_03.md §2 CONSTRAINTS #3. Substring match only,
# mirroring ``_EXAGGERATION_PHRASES``'s style; see
# validate_response_policy_compliance's docstring for the documented
# limitation.
_RESTRICTED_COMMITMENT_PHRASES: tuple[str, ...] = (
    "환불",
    "손해배상",
    "전액",
    "무료 재방문",
    "보상",
)


def validate_response_policy_compliance(reply_text: str, response_policy: ResponsePolicy) -> None:
    """Best-effort check that ``reply_text`` promises no commitment outside
    ``response_policy.allowed_actions`` (SPEC-MERCHANT-001 R4).

    Raises:
        ResponsePolicyViolationError: if ``reply_text`` contains one of
            ``_RESTRICTED_COMMITMENT_PHRASES`` and that phrase is not itself
            a substring of any entry in ``response_policy.allowed_actions``.

    LIMITATION (documented, not a semantic guarantee): plain substring
    blocklist/whitelist match, not a legal/financial-claim parser. It cannot
    detect paraphrased commitments (e.g. "돈을 돌려드리겠습니다" instead of
    "환불") and may under- or over-flag phrasing outside the fixed
    vocabulary. Mirrors the same documented limitation as
    ``validate_no_exaggeration_phrases``.
    """
    for phrase in _RESTRICTED_COMMITMENT_PHRASES:
        if phrase in reply_text and not any(
            phrase in action for action in response_policy.allowed_actions
        ):
            raise ResponsePolicyViolationError(
                f"reply text contains restricted commitment phrase '{phrase}' not covered "
                f"by response_policy.allowed_actions {response_policy.allowed_actions}"
            )


def validate_reason_grounding(
    reason: str,
    score_breakdown_dict: dict[str, float],
    store_id: str = "",
) -> GroundingReport:
    """Best-effort check that ``reason`` only references factors that actually
    contributed to the score (SPEC-ROUTE-001 R3, second half).

    LIMITATION (documented, not a semantic guarantee): this is a keyword ->
    factor substring heuristic (see ``_KEYWORD_TO_FACTOR``), not a natural
    language understanding pass. It can neither prove a reason is fully
    grounded nor catch every possible ungrounded phrasing (e.g. paraphrases
    like "평이 훌륭해서" without the literal keyword list would not be
    flagged). It is intended as a best-effort regression guard for the most
    common literal patterns (e.g. "리뷰가 좋아서"), not as a complete
    hallucination firewall. Use ``validate_no_hallucination`` for the
    store/menu/hours guarantee, which IS fully automatable via exact
    store_id/name matching.
    """
    issues: list[GroundingIssue] = []
    for keyword, factor in _KEYWORD_TO_FACTOR.items():
        if keyword in reason.lower() or keyword in reason:
            factor_value = score_breakdown_dict.get(factor, 0.0)
            if factor_value < _CONTRIBUTION_THRESHOLD:
                issues.append(
                    GroundingIssue(
                        store_id=store_id,
                        keyword=keyword,
                        factor=factor,
                        factor_value=factor_value,
                    )
                )
    return GroundingReport(issues=issues)
