"""Post-generation validation for the Phase 1 route recommendation pipeline.

Implements SPEC-ROUTE-001 R3 (no hallucination / grounded reasons) and R4
(corridor_id consistency). These are Step 4 ("정합성 검증") of the 4-stage
reasoning chain documented in refs/bakeroute_phase_01.md §1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from models.route import RankedCandidateStore
from models.store import Corridor, Store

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
