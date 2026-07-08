"""Contract test: LocalizeRequest.route_json is exactly RouteDetail (SPEC-LOCALE-001 R1).

manager-strategy's approved decision #1: ``models/localize.py`` must reuse
``models.route.RouteDetail`` directly as the type of
``LocalizeRequest.route_json`` rather than defining a duplicate model. This
test asserts that field-level equivalence, extending
``tests/contract/test_route_schema_contract.py``'s existing
SPEC-ROUTE-001 <-> SPEC-LOCALE-001 schema contract.
"""

from __future__ import annotations

from models.localize import (
    DEFAULT_BRAND_TONE,
    LocalizedRouteCopy,
    LocalizeRequest,
    LocalizeResponse,
    PhaseTwoStatus,
    TargetLanguage,
)
from models.route import RouteDetail

EXPECTED_ROUTE_JSON_FIELDS = {"origin", "recommended_stops", "route_summary"}


class TestLocalizeRequestRouteJsonIsRouteDetail:
    def test_route_json_field_type_is_route_detail(self):
        assert LocalizeRequest.model_fields["route_json"].annotation is RouteDetail

    def test_route_json_fields_match_spec_locale_001_input_schema(self):
        model_fields = set(RouteDetail.model_fields.keys())
        assert model_fields == EXPECTED_ROUTE_JSON_FIELDS

    def test_default_target_languages_is_all_three_supported_languages(self):
        request = LocalizeRequest(
            route_json=RouteDetail(origin="스페이스워크", recommended_stops=[], route_summary="")
        )
        assert request.target_languages == [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA]

    def test_default_brand_tone_is_warm_and_inviting(self):
        request = LocalizeRequest(
            route_json=RouteDetail(origin="스페이스워크", recommended_stops=[], route_summary="")
        )
        assert request.brand_tone == DEFAULT_BRAND_TONE == "warm & inviting"


class TestLocalizeResponseSchema:
    def test_localized_route_copy_fields_match_output_schema(self):
        expected_fields = {"language", "summary", "theme_tags", "sns_caption", "status"}
        assert set(LocalizedRouteCopy.model_fields.keys()) == expected_fields

    def test_localize_response_top_level_fields(self):
        expected_fields = {"phase_2_status", "results"}
        assert set(LocalizeResponse.model_fields.keys()) == expected_fields

    def test_target_language_enum_values(self):
        assert {lang.value for lang in TargetLanguage} == {"ko", "en", "ja"}

    def test_phase_two_status_enum_values(self):
        assert {status.value for status in PhaseTwoStatus} == {"success", "error"}
