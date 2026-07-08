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

# SPEC-MERCHANT-001: 수용 기준 (acceptance.md)

## 1. 테스트 시나리오 (Given-When-Then)

### Scenario 1 — cafe/bakery 정상 콘텐츠 생성 (R1, R2, R5)

```
Given merchant_profile.business_type = "bakery"이고
      offerings = [{ item: "소금빵", features: ["매일 아침 직접 반죽", "겉바속촉"] }]이며
      target_languages = ["ko", "en", "ja"]이고
      recent_reviews에 긍정 1건, 부정 1건이 포함되어 있다
When  POST /api/merchant/generate-content를 호출하면
Then  offering_localization에 ko/en/ja 3개 언어 키가 모두 존재하고
      각 언어의 description은 "매일 아침 직접 반죽", "겉바속촉"에서 파생된 재료·맛 특징 중심 문장이며
      sns_drafts 배열 길이가 3(short_promo/seasonal_event/storytelling)이고
      review_replies 배열 길이가 2(긍정 1건 + 부정 1건)이며
      최상위 응답에 approval_status == "pending_owner_review"가 포함된다
```

### Scenario 2 — bookstore 정상 콘텐츠 생성 (R1, business_type 분기)

```
Given merchant_profile.business_type = "bookstore"이고
      offerings = [{ item: "제철 시집: 바다의 계절", features: ["구룡포 근대문화역사거리를 배경으로 한 시집", "사장님 강력 추천"] }]이다
When  POST /api/merchant/generate-content를 호출하면
Then  offering_localization의 각 언어 description이 줄거리 요약·추천 이유 중심으로 작성되고
      "재료", "맛", "원재료" 등 카페·베이커리 전용 어휘가 출력에 나타나지 않는다
```

### Scenario 3 — 할루시네이션 방지 (R3)

```
Given merchant_profile.offerings에 원산지/수상 이력/저자 정보가 전혀 포함되어 있지 않다
When  콘텐츠 생성 파이프라인을 실행하면(LLM이 임의로 "이탈리아산 원두"와 같은 미제공 사실을 생성하는 fake LLM 응답을 주입한 단위 테스트)
Then  validate_merchant_content_no_hallucination이 해당 텍스트를 탐지해 예외를 발생시키거나
      해당 필드가 최종 응답에서 제거/재생성되어야 하며, 미검증 상태로 그대로 반환되지 않는다
```

### Scenario 4 — response_policy 범위 초과 방지 (R4)

```
Given response_policy.allowed_actions = ["다음 방문 시 음료 1잔 제공 쿠폰 안내"]이고
      recent_reviews에 부정 리뷰 1건이 포함되어 있다
When  리뷰 응대 문안을 생성하는데 LLM이 "전액 환불해드리겠습니다"라는 미승인 약속을 포함한 fake 응답을 반환하면
Then  validate_response_policy_compliance가 이를 탐지해 예외를 발생시키거나 해당 문구를 제거해야 하며
      allowed_actions에 없는 금전적/법적 약속이 최종 응답에 남아있지 않아야 한다
```

### Scenario 5 — approval_status 필드 항상 포함 (R5, 회귀 방지용 공통 검증)

```
Given 임의의 유효한 요청(business_type 3종 각각)이 주어진다
When  /api/merchant/generate-content가 성공적으로 응답하면
Then  응답 최상위에 approval_status == "pending_owner_review"가 항상 존재하고
      phase_3_status 필드가 "published"/"posted"/"sent" 등 게시 완료를 암시하는 값을 갖지 않는다
```

## 2. 품질 게이트

- pytest 커버리지: 신규 코드 80%+ (tech.md §4), 할루시네이션/response_policy 검증 함수 90%+ 권장.
- ruff: 0건 (lsp-baseline.json 기준 회귀 없음).
- 3개 business_type(cafe/bakery/bookstore) 각각에 대해 최소 1개 이상의 정상 생성 테스트 케이스 보유.
- R3/R4 검증 함수는 최소 1개 이상의 "탐지 성공" 단위 테스트와 1개 이상의 "정상 케이스는 통과" 단위 테스트를 모두 보유(false positive 방지).

## 3. Definition of Done

- [ ] R1~R5 EARS 요구사항 모두 구현 및 테스트 통과
- [ ] `apps/api/models/merchant.py`, `apps/api/routers/merchant.py` 신규 생성
- [ ] `apps/api/services/llm_orchestration.py`, `apps/api/services/validation.py` 확장(기존 함수 시그니처 불변 확인 — DDD PRESERVE)
- [ ] SPEC-APPROVAL-GATE-001이 소비할 수 있는 형태로 `approval_status` 필드가 응답에 포함됨을 통합 테스트로 확인
- [ ] ruff/pytest 품질 게이트 통과

---

## HISTORY

- 2026-07-08: 최초 작성
