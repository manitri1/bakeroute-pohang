"""Multilingual route copy request/response models (SPEC-LOCALE-001).

``route_json`` is deliberately typed as ``models.route.RouteDetail`` (not a
new duplicate model) because SPEC-LOCALE-001 R1 inherits SPEC-ROUTE-001's
``RouteRecommendationResponse.route`` output shape verbatim as its input
(see spec.md "Related SPECs / Dependencies" and
tests/contract/test_route_schema_contract.py, which already pins this
equivalence field-for-field).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from models.route import RouteDetail

DEFAULT_BRAND_TONE = "warm & inviting"


class TargetLanguage(StrEnum):
    """The three languages supported by the localization pipeline (structure.md §3.2)."""

    KO = "ko"
    EN = "en"
    JA = "ja"


class LocalizeRequest(BaseModel):
    """Client-facing request body for ``POST /api/routes/localize``.

    ``route_json`` is the Phase 1 (SPEC-ROUTE-001) output, inherited as-is
    (R1). ``target_languages`` defaults to all three supported languages so a
    single request can trigger the ``asyncio.gather`` parallel pipeline
    (R1, R4); callers may still narrow it to a single language.
    """

    route_json: RouteDetail
    target_languages: list[TargetLanguage] = Field(
        default_factory=lambda: [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA]
    )
    brand_tone: str = DEFAULT_BRAND_TONE


class PhaseTwoStatus(StrEnum):
    """Per-language status of a single localized route copy result."""

    SUCCESS = "success"
    ERROR = "error"


class LocalizedRouteCopy(BaseModel):
    """A single language's localized route copy (refs/bakeroute_phase_02.md §3 Output Data).

    ``status`` allows ``localize_all_languages`` (TAG-004) to report partial
    success/failure per language without failing the whole request (plan.md
    §2.2 "부분 성공(partial success) 처리"). On error, ``summary``/
    ``sns_caption``/``theme_tags`` are left empty and the failure reason is
    not exposed to the client via this model (kept in server-side logs only).
    """

    language: TargetLanguage
    summary: str = ""
    theme_tags: list[str] = Field(default_factory=list)
    sns_caption: str = ""
    status: PhaseTwoStatus = PhaseTwoStatus.SUCCESS


class LocalizeResponse(BaseModel):
    """Final response returned by ``POST /api/routes/localize``.

    ``phase_2_status`` reflects overall pipeline health: ``success`` only
    when every requested language succeeded; ``error`` if one or more
    languages failed. Per-language partial success/failure is always visible
    via ``results[].status`` regardless of the overall value (see plan.md
    §2.2 partial success handling).
    """

    phase_2_status: PhaseTwoStatus
    results: list[LocalizedRouteCopy]
