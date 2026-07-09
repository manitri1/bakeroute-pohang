---
id: SPEC-WEB-002
version: 0.1.0
status: draft
created: 2026-07-09
updated: 2026-07-09
author: "BakeRoute Team"
priority: high
lifecycle_level: spec-first
---

# SPEC-WEB-002: 수용 기준 (acceptance.md)

## 1. 테스트 시나리오 (Given-When-Then)

### Scenario 1 — 생성 → 승인 흐름 (R1, R2, R3)

```
Given 사장님이 (merchant) 화면에서 business_type="bakery", offerings=[{item:"소금빵", features:[...]}], brand_tone, target_languages를 입력했고
      백엔드 POST /api/merchant/generate-content가 offering_localization/sns_drafts/review_replies를 포함한 응답과
      응답 헤더 X-Content-Id="content_123"을 정상 반환한다
When  사장님이 생성 폼을 제출하면
Then  화면 상태에 content_id="content_123"이 저장되고
      ApprovalQueue에 offering_localization(언어별)/sns_drafts(3종)/review_replies가 미리보기로 표시되며
      approval_status 배지가 "pending_owner_review"로 표시된다
When  이어서 사장님이 승인 버튼을 클릭하고 POST /api/merchant/content/content_123/approve가 approval_status="approved"를 응답하면
Then  화면의 approval_status 배지가 "approved"로 갱신된다
```

### Scenario 2 — 생성 → 반려 흐름 (R1, R2, R4)

```
Given Scenario 1과 동일한 조건으로 콘텐츠가 생성되어 content_id가 저장되어 있다
When  사장님이 반려 버튼을 클릭하고 POST /api/merchant/content/{content_id}/reject가 approval_status="rejected"를 응답하면
Then  화면의 approval_status 배지가 "rejected"로 갱신되고
      승인 버튼은 더 이상 활성 상태로 노출되지 않는다(반려 후 재승인 흐름은 본 SPEC 범위 밖)
```

### Scenario 3 — X-Content-Id 헤더 누락 방어 (R1 예외 처리)

```
Given generate-content 응답에 X-Content-Id 헤더가 존재하지 않는 예외 상황(mock)이 발생했다
When  사장님이 생성 폼을 제출하면
Then  화면은 "승인/반려를 진행할 수 없습니다" 등의 경고를 표시하고
      승인/반려 버튼을 비활성화 상태로 유지한다
```

### Scenario 4 — 미승인 상태의 게시 완료 표시 금지 (R5, 회귀 방지)

```
Given content의 approval_status가 "pending_owner_review"이다
When  ApprovalQueue가 렌더링되면
Then  화면 어디에도 "게시됨"/"발송됨"/"SNS 업로드 완료" 등 게시 완료를 암시하는 문구가 표시되지 않으며
      오직 approval_status 원문 값만 배지로 노출된다
```

## 2. 품질 게이트

- Vitest + React Testing Library 커버리지: 신규 컴포넌트 80%+ (`tech.md` §4).
- ESLint 0건, `tsc --noEmit` 0 에러(`lsp-baseline.json` 기준 회귀 없음).
- Scenario 3(헤더 누락 방어)은 필수 단위 테스트 항목으로 포함되어야 한다(승인 게이트 원칙과 직결되는 방어 로직이므로).

## 3. Definition of Done

- [ ] R1~R5 EARS 요구사항 모두 구현 및 테스트 통과
- [ ] `apps/web/app/(merchant)/page.tsx`, `apps/web/components/ApprovalQueue.tsx` 신규 생성
- [ ] `apps/web/lib/api-client.ts`에 `generateMerchantContent`/`approveContent`/`rejectContent` 추가(기존 recommend/localize 관련 함수 시그니처 불변 확인 — DDD PRESERVE)
- [ ] `apps/api`(백엔드) 코드는 변경되지 않았음을 확인
- [ ] `SPEC-WEB-001`이 만든 스캐폴딩(`layout.tsx`, `next.config.ts`, `lib/providers.tsx`)을 중복 생성하지 않고 그대로 재사용했음을 확인
- [ ] 로컬에서 `apps/api`를 `uvicorn main:app --reload`로, `apps/web`을 `next dev`로 각각 실행한 후, 브라우저(`http://localhost:3000`)에서 콘텐츠 생성 → 미리보기 → 승인/반려까지 수동으로 확인 가능
- [ ] Vitest/ESLint/타입체크 품질 게이트 통과

---

## HISTORY

- 2026-07-09: 최초 작성
