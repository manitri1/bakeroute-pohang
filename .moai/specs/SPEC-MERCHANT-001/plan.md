---
id: SPEC-MERCHANT-001
version: 0.1.0
status: draft
created: 2026-07-08
updated: 2026-07-08
author: "BakeRoute Team"
priority: high
lifecycle_level: spec-first
---

# SPEC-MERCHANT-001: 구현 계획 (plan.md)

> 시스템 프롬프트 및 I/O JSON 스키마 근거: `refs/bakeroute_phase_03.md` §2(마스터 시스템 프롬프트), §3(입출력 데이터 규격). 구현 시 프롬프트 텍스트는 해당 문서 §2를 그대로 이식하고, `apps/api/services/llm_orchestration.py`의 `LOCALIZE_SYSTEM_PROMPT_TEMPLATE`처럼 모듈 상수로 보관한다.

## 1. 기술 접근 방식

### 1.1 재사용 대상 (기존 SPEC-ROUTE-001 / SPEC-LOCALE-001 자산)

- **`LLMCallFn` DI 패턴** (`apps/api/services/llm_orchestration.py`): `call_llm_for_reasons` / `call_llm_for_localization`과 동일한 3단 구조(`render_*_system_prompt` → `call_llm_for_*` → `_default_*_llm_call`)를 그대로 확장한다. 신규 함수:
  - `render_merchant_system_prompt(merchant_profile, brand_tone, target_languages, recent_reviews, response_policy) -> str`
  - `call_llm_for_merchant_content(...) -> dict[str, Any]` (Step 1~3을 하나의 LLM 호출로 처리할지, 단계별 3회 호출로 분리할지는 §1.3에서 결정)
  - `_default_merchant_llm_call(...)` — `_default_localize_llm_call`과 동일한 얇은 OpenAI SDK 래퍼, 단 `_MERCHANT_RESPONSE_JSON_SCHEMA`를 별도로 정의해 연결한다(기존 `_default_llm_call`/`_default_localize_llm_call`을 건드리지 않음 — DDD PRESERVE 원칙).
- **`Category` enum** (`apps/api/models/store.py`): `business_type` 필드 값(`cafe`/`bakery`/`bookstore`)으로 그대로 재사용. 신규 `BusinessType` enum을 별도 정의하지 않고 `from models.store import Category as BusinessType`로 별칭 처리(의미가 갈리기 시작하면 이후 SPEC에서 분리).
- **`services/validation.py`의 검증 패턴**: `validate_no_unknown_store_mentions`와 동일한 "화이트리스트 밖 언급 탐지" 아이디어는 재사용하되, 매장 ID가 아니라 자유 어휘(원산지/수상 이력/고객 수/저자 정보 등)를 다뤄야 하므로 함수 시그니처는 새로 설계한다(§2 참조). `validate_no_exaggeration_phrases`의 substring 블록리스트 방식은 그대로 차용 가능(과장 표현 방지에 재사용, R3와 별개로 유지해도 무방).

### 1.2 신규 컴포넌트

| 파일 | 역할 |
| --- | --- |
| `apps/api/models/merchant.py` (신규) | `MerchantProfile`, `Offering`, `RecentReview`, `ResponsePolicy`, `OfferingLocalization`, `SnsDraft`, `ReviewReply`, `MerchantContentResponse` Pydantic 모델. `business_type: Category` 필드 포함. |
| `apps/api/routers/merchant.py` (신규) | `POST /api/merchant/generate-content` 엔드포인트. 요청 검증 → `services/llm_orchestration.py` 호출 → `services/validation.py` 검증 → `approval_status: pending_owner_review` 부착 후 응답. (승인 큐 DB 저장 자체는 SPEC-APPROVAL-GATE-001 책임 — 본 SPEC은 순수 생성/검증까지만.) |
| `apps/api/services/llm_orchestration.py` (확장) | 위 §1.1 신규 함수 3종 + Temperature 상수 3개 추가. |
| `apps/api/services/validation.py` (확장) | `validate_merchant_content_no_hallucination(text, merchant_profile, recent_reviews)`, `validate_response_policy_compliance(reply_text, response_policy)` 신규 함수. |

### 1.3 단계별 LLM 호출 설계 결정 (구현 시 확정 필요)

refs/bakeroute_phase_03.md는 Step 1~3을 하나의 시스템 프롬프트 안에서 순차 지시하지만, Temperature가 단계별로 다르므로(0.3 / 0.6~0.7 / 0.3~0.4) **단일 LLM 호출로는 Temperature를 분리할 수 없다**. `/moai:2-run` 단계에서 다음 중 하나를 확정한다:

- **옵션 A (권장)**: Step 1(상품 설명)·Step 2(SNS)·Step 3(리뷰 응대)를 3회의 개별 LLM 호출로 분리하고, 각각 다른 Temperature를 적용. `SPEC-LOCALE-001`의 `asyncio.gather` 병렬 패턴을 참고해 Step 1(언어별)과 Step 2/Step 3(서로 독립)을 병렬화할 수 있음.
- **옵션 B**: 단일 호출 + 절충 Temperature(예: 0.5 고정) — Temperature 단계별 분리라는 tech.md §8 하드 제약과 충돌하므로 비권장.

본 plan.md는 옵션 A를 기본 설계 방향으로 채택한다.

### 1.4 Milestone (우선순위 기준, 시간 예측 없음)

- **주요 목표(Primary Goal)**: R1(상품 설명 생성) + R5(approval_status 필드 포함) 구현 및 cafe/bakery/bookstore 3종 분기 동작 검증.
- **차순위 목표(Secondary Goal)**: R2(SNS 3종 + 리뷰 응대) 구현.
- **최종 목표(Final Goal)**: R3(할루시네이션 방지 화이트리스트 검증) + R4(response_policy 범위 검증) 구현 및 pytest 커버리지 80%+ 달성.
- **선택 목표(Optional Goal)**: 관리형 번역 API를 보조 호출한 품질 검증(refs/bakeroute_phase_03.md §4 "Tools 활용" 참고, 최종 톤은 반드시 브랜드 톤 규칙 우선).

## 2. 아키텍처 설계 방향

- 모듈형 모놀리스 구조(`structure.md` §1) 유지: `routers/merchant.py`는 기존 `routers/routes.py`/`routers/localize.py`와 동일한 계층에 위치.
- `services/llm_orchestration.py`에 함수를 추가하는 방식(신규 파일 분리 대신)을 채택해, 기존 두 SPEC과 동일하게 LLM 오케스트레이션 로직을 한 파일에서 관리하는 기존 관례를 따른다(파일이 커지면 후속 리팩토링 SPEC에서 분리 검토).
- 신규 화이트리스트 검증 함수는 `services/validation.py`에 추가(SPEC-ROUTE-001/LOCALE-001의 기존 관례와 동일하게 "PRESERVE: 기존 함수 시그니처 불변, 신규 함수만 하단에 추가").

## 3. 리스크 및 대응

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| 할루시네이션 | LLM이 `merchant_profile`/`recent_reviews`에 없는 원산지·수상 이력·고객 수·저자 정보를 임의 생성 | 화이트리스트 기반 검증 함수(§1.2) + 시스템 프롬프트 CONSTRAINTS 하드코딩(refs/bakeroute_phase_03.md §2 그대로 이식) + 실패 시 재시도 또는 해당 필드 제거 |
| response_policy 범위 초과 | 리뷰 응대 문안에서 사장님이 승인하지 않은 환불/보상 약속 언급 | `validate_response_policy_compliance` — `response_policy.allowed_actions`에 없는 보상/약속 키워드(환불, 배상, 무료 제공 등) 탐지 시 응답 거부 또는 해당 문장 제거 후 재생성 |
| business_type 오분류 | `cafe`/`bakery`를 메뉴 기준으로, `bookstore`를 도서 기준으로 분기해야 하는데 잘못된 템플릿 적용 | `business_type`을 시스템 프롬프트 CONTEXT VARIABLES에 명시적으로 주입하고, 단위 테스트에서 3개 business_type 각각에 대해 올바른 필드(재료·맛 vs 줄거리·추천이유)가 생성되는지 검증 |
| Temperature 혼선 | Step별 다른 Temperature를 단일 호출로 처리하려다 tech.md §8 제약 위반 | §1.3 옵션 A(3회 분리 호출) 채택, 코드 리뷰 시 Temperature 상수 3개가 실제로 각 호출에 전달되는지 확인 |

## 4. 품질 게이트

- pytest 커버리지 80%+ (tech.md §4 Backend 목표), 신규 검증 함수(할루시네이션/response_policy)는 90%+ 권장.
- ruff 0건 (현재 베이스라인 유지, `lsp-baseline.json` 참조).
- mypy/타입체크: 신규 Pydantic 모델 전체 타입 어노테이션 필수.

---

## HISTORY

- 2026-07-08: 최초 작성
