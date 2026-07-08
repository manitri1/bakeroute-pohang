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

# SPEC-MERCHANT-001: 소상공인 다국어 콘텐츠 생성 에이전트

> 근거 문서: `refs/bakeroute_phase_03.md`(소상공인 AX 스타터 에이전트 상세 설계), `.moai/project/product.md` §6 Phase 2, `.moai/project/structure.md` §3.3
> 관련 SPEC: `SPEC-APPROVAL-GATE-001`(본 SPEC의 출력 `approval_status` 필드를 입력 계약으로 상속 — 승인 게이트는 별도 SPEC)
> 선행 SPEC: `SPEC-ROUTE-001`(동선 추천, 완료), `SPEC-LOCALE-001`(다국어 동선 카피, 완료) — 본 SPEC은 이 두 SPEC의 LLM 오케스트레이션 DI 패턴을 재사용한다.

---

## 1. Environment (환경)

- 대상 업종(`business_type`): `cafe`, `bakery`, `bookstore` 3종. "상품(offering)"은 업종에 따라 메뉴(카페·베이커리) 또는 큐레이션 도서 목록(독립서점)을 의미한다.
- 파일럿 대상: 영일대, 칠포, 구룡포, 죽도시장 인근 참여 매장.
- 실행 위치: `apps/api/routers/merchant.py`(신규) → `POST /api/merchant/generate-content` 엔드포인트. 모듈형 모놀리스 구조(`structure.md` §1) 내 신규 라우터 모듈.
- LLM Provider: OpenAI API (기존 `services/llm_orchestration.py`와 동일한 `AsyncOpenAI` 클라이언트, `LLMCallFn` DI 패턴 재사용).
- 데이터 소스: 사장님이 대시보드 입력 폼에서 제출하는 `merchant_profile`, `recent_reviews`, `response_policy`(모두 외부 큐레이션 DB가 아닌 사장님 자체 입력 — Phase 1의 `candidate_stores`와는 신뢰 소스가 다름에 유의).

## 2. Assumptions (가정)

- 사장님 대시보드(Next.js `(merchant)` 라우트 그룹)에서 입력 폼을 통해 `merchant_profile`/`brand_tone`/`target_languages`/`recent_reviews`/`response_policy`가 이미 유효성 검증된 형태로 백엔드에 전달된다고 가정한다(프론트엔드 폼 검증은 본 SPEC 범위 밖).
- `business_type`은 매장 등록 시점에 이미 고정되어 있으며, 본 SPEC 실행 중 변경되지 않는다.
- 승인 게이트(승인 상태 전이, 외부 발행 차단)는 `SPEC-APPROVAL-GATE-001`에서 별도로 구현되며, 본 SPEC은 오직 `approval_status: "pending_owner_review"` 필드를 산출물에 포함하는 것까지만 책임진다(상태 전이 로직 자체는 본 SPEC의 책임이 아님).
- OpenAI API 키 등 환경 변수(`OPENAI_API_KEY`)는 이미 설정되어 있다고 가정한다(`tech.md` §3).

## 3. Requirements (EARS 형식 요구사항)

### R1 [Event-Driven] — 다국어 상품 설명 생성

WHEN 사장님이 `merchant_profile`(`store_id`, `name`, `business_type`, `offerings`), `brand_tone`, `target_languages`를 포함해 `POST /api/merchant/generate-content`를 호출하면,
THEN 시스템은 `merchant_profile.business_type`(`cafe`/`bakery`/`bookstore`)에 따라 분기하여, `offerings`를 `target_languages`에 명시된 각 언어로 번역·설명한 `offering_localization`을 생성해야 한다.
- `cafe`/`bakery`: 재료·맛 특징(`offerings[].features`) 중심 설명.
- `bookstore`: 줄거리 요약·추천 이유(`offerings[].features`) 중심 설명.

### R2 [Event-Driven] — SNS 게시글 및 리뷰 응대 초안 생성

WHEN R1의 상품 설명 생성이 완료되면,
THEN 시스템은 이어서 (a) `brand_tone`에 맞춘 SNS 게시글 초안 3종(`short_promo`/`seasonal_event`/`storytelling`)과, (b) `recent_reviews[].sentiment`(긍정/부정)별로 정중한 리뷰 응대 문안(`review_replies`)을 생성해야 한다.

### R3 [Unwanted] — 할루시네이션 방지

시스템은 `merchant_profile`와 `recent_reviews`에 명시되지 않은 사실(원산지, 수상 이력, 고객 수, 저자·출판 정보 등)을 임의로 생성**하지 않아야 한다**.
- 검증 대상: `offering_localization`, `sns_drafts`, `review_replies`의 모든 텍스트 필드.
- 구현 방향: `services/validation.py`의 기존 no-hallucination 패턴(매장/거리 검증)과 달리, 본 요구사항은 "허용된 사실 속성 화이트리스트"(`offerings[].item`, `offerings[].features`, `recent_reviews[].text`에서 파생된 어휘 집합) 기반 검증이 필요하다(신규 함수, `plan.md` §2 참조).

### R4 [Unwanted] — response_policy 범위 초과 금지

시스템은 리뷰 응대 문안(`review_replies`)에서 `response_policy.allowed_actions`에 명시되지 않은 법적/금전적 약속(환불율, 손해배상, 무료 재방문 쿠폰 등)을 언급**하지 않아야 한다**.

### R5 [Ubiquitous] — 승인 게이트 계약 지점 (SPEC-APPROVAL-GATE-001과의 인터페이스)

시스템은 **항상**, 생성된 모든 산출물(`offering_localization`, `sns_drafts`, `review_replies`)에 대해 최상위 응답 필드 `"approval_status": "pending_owner_review"`를 포함하여 반환해야 한다.
- 본 필드는 `SPEC-APPROVAL-GATE-001`이 승인 대기열에 등록할 때 사용하는 계약(contract) 지점이다. 본 SPEC은 이 필드를 "생성"만 하며, 상태를 `approved`/`rejected`로 전이시키는 책임은 지지 않는다(그 책임은 SPEC-APPROVAL-GATE-001에 있음).
- 시스템은 이 산출물이 이미 게시·발송 완료된 것처럼 표기(`phase_3_status`에 "published" 등)**하지 않아야 한다**.

## 4. Specifications (세부 스펙)

### 4.1 엔드포인트

- `POST /api/merchant/generate-content`

### 4.2 입력 스키마 (요약, 상세는 `refs/bakeroute_phase_03.md` §3 참조)

```json
{
  "merchant_profile": {
    "store_id": "STORE_014",
    "name": "영일대 브레드하우스",
    "business_type": "bakery",
    "offerings": [{ "item": "소금빵", "features": ["매일 아침 직접 반죽", "겉바속촉"] }]
  },
  "brand_tone": "친근하고 캐주얼한 톤",
  "target_languages": ["ko", "en", "ja"],
  "recent_reviews": [{ "rating": 5, "text": "...", "sentiment": "positive" }],
  "response_policy": { "allowed_actions": ["다음 방문 시 음료 1잔 제공 쿠폰 안내"] }
}
```

### 4.3 출력 스키마 (요약, 상세는 `refs/bakeroute_phase_03.md` §3 참조)

```json
{
  "phase_3_status": "success",
  "approval_status": "pending_owner_review",
  "offering_localization": { "en": [{ "item": "Salt Bread", "description": "..." }] },
  "sns_drafts": [{ "type": "short_promo", "language": "ko", "text": "..." }],
  "review_replies": [{ "review_ref": "positive_01", "reply": "..." }]
}
```

### 4.4 Temperature 파라미터 (structure.md §3.3, tech.md §8)

| 단계 | Temperature |
| --- | --- |
| Step 1 상품 설명 번역 | 0.3 |
| Step 2 SNS 초안 | 0.6 ~ 0.7 |
| Step 3 리뷰 응대 | 0.3 ~ 0.4 |

### 4.5 Traceability (추적성 태그)

- `@SPEC:MERCHANT-001-R1` ~ `@SPEC:MERCHANT-001-R5` — 구현 시 `apps/api/routers/merchant.py`, `apps/api/services/llm_orchestration.py`, `apps/api/services/validation.py`, `apps/api/models/merchant.py`(신규)에 태그 부여.

---

## HISTORY

- 2026-07-08: 최초 작성 (Phase 1B 후보 제안 승인 후 Phase 2 파일 생성, refs/bakeroute_phase_03.md 기준)
