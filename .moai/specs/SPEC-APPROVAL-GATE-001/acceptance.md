---
id: SPEC-APPROVAL-GATE-001
version: 0.1.0
status: draft
created: 2026-07-08
updated: 2026-07-08
author: "BakeRoute Team"
priority: high
lifecycle_level: spec-first
---

# SPEC-APPROVAL-GATE-001: 수용 기준 (acceptance.md)

## 1. 테스트 시나리오 (Given-When-Then)

### Scenario 1 — 승인 전 외부 발행 차단 (G3, 최우선/가장 중요한 시나리오)

```
Given SPEC-MERCHANT-001이 생성한 콘텐츠가 approval_status = "pending_owner_review" 상태로
      MerchantContentStore에 등록되어 있다
When  (a) SNS 게시 트리거 함수를 직접 호출하거나
      (b) 리뷰 응대 발송 트리거 함수를 직접 호출하면
      (프론트엔드 UI를 거치지 않고 서비스 함수를 직접 호출하는 시나리오를 재현)
Then  두 경우 모두 services.approval_gate.ensure_approved가 ApprovalRequiredError를 발생시켜
      실제 외부 API 호출(SNS 게시/알림톡 발송) 코드가 실행되지 않아야 한다
      (mock으로 실제 외부 API 클라이언트가 호출되지 않았음을 assert)
```

### Scenario 2 — 승인 후 정상 발행 허용 (G2, G3)

```
Given approval_status = "pending_owner_review" 상태의 콘텐츠가 존재하고
When  POST /api/merchant/content/:id/approve를 호출하면
Then  해당 콘텐츠의 approval_status가 "approved"로 전이되고
      이후 동일 콘텐츠에 대한 SNS 게시 트리거 함수 호출 시
      services.approval_gate.ensure_approved가 예외를 발생시키지 않아
      (mock) 외부 API 호출 코드가 정상적으로 실행된다
```

### Scenario 3 — 대기 상태 등록 보장 (G1)

```
Given SPEC-MERCHANT-001의 콘텐츠 생성 응답이 approval_status = "pending_owner_review"을 포함한다
When  이 응답이 MerchantContentStore.save()로 저장되면
Then  저장된 레코드의 approval_status는 항상 "pending_owner_review"이며
      "approved"나 "rejected"로 최초 등록되는 코드 경로가 존재하지 않는다
```

### Scenario 4 — 존재하지 않는 콘텐츠 승인 요청 (G2, 에러 케이스)

```
Given content_id "NOT_EXIST_001"이 MerchantContentStore에 존재하지 않는다
When  POST /api/merchant/content/NOT_EXIST_001/approve를 호출하면
Then  404 응답을 반환하고 approval_status 전이가 발생하지 않는다
```

### Scenario 5 — 승인 요청 알림 발송 (G4)

```
Given 콘텐츠가 pending_owner_review 상태로 신규 등록된다
When  등록이 완료되면
Then  NotificationSender(스텁: LoggingNotificationSender)의 발송 메서드가 1회 호출되며
      (mock 검증) 알림 발송 실패가 발생해도 G1의 등록 자체는 롤백되지 않는다
```

## 2. 상태 머신 분기 커버리지

- `services/approval_gate.py`의 `ensure_approved` 함수는 다음 2개 분기를 모두 커버해야 한다(100% 분기 커버리지 목표, tech.md §4):
  1. `approval_status == approved` → 정상 통과(예외 없음)
  2. `approval_status in {pending_owner_review, rejected}` → `ApprovalRequiredError` 발생
- 상태 전이 엔드포인트(`/approve`)는 다음 케이스를 모두 커버해야 한다:
  1. `pending_owner_review → approved` (정상)
  2. 이미 `approved`인 콘텐츠에 재요청 (멱등 처리 — 200 유지, 상태 불변)
  3. `rejected`인 콘텐츠에 승인 요청 (400/409 — 직접 전이 불허)
  4. 존재하지 않는 `content_id` (404)

## 3. Definition of Done

- [ ] G1~G4 EARS 요구사항 모두 구현 및 테스트 통과
- [ ] `services/approval_gate.py` 100% 분기 커버리지 달성
- [ ] `MerchantContentStore` ABC + InMemory + Supabase 3종 구현, 동일 계약 테스트 공유
- [ ] SPEC-MERCHANT-001 출력(`approval_status` 포함 JSON)을 실제 입력으로 사용하는 통합 테스트 최소 1건
- [ ] 카카오 알림톡/이메일 스텁 처리 사실이 코드 주석 및 plan.md에 명시됨
- [ ] ruff/pytest 품질 게이트 통과

---

## HISTORY

- 2026-07-08: 최초 작성
