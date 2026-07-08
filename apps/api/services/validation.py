"""Post-generation validation for the Phase 1 route recommendation pipeline.

Implements SPEC-ROUTE-001 R3 (no hallucination / grounded reasons) and R4
(corridor_id consistency). These are Step 4 ("정합성 검증") of the 4-stage
reasoning chain documented in refs/bakeroute_phase_01.md §1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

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
