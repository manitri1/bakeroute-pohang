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

# SPEC-WEB-002: 소상공인 승인 큐 화면 (Merchant Approval Queue UI)

> 근거 문서: `.moai/project/structure.md` §2(디렉토리 구조 제안: `apps/web`, `ApprovalQueue` 컴포넌트) §3.3, §4.2(승인 게이트 백엔드 상태 머신 강제), `.moai/project/tech.md`(Frontend 스택), `.moai/project/product.md` §4(B2B 페르소나), §6 Phase 2
> 관련 SPEC / Dependencies: **`SPEC-MERCHANT-001`**(`POST /api/merchant/generate-content`, 완료)과 **`SPEC-APPROVAL-GATE-001`**(`POST /api/merchant/content/:id/approve`, `/reject`, 완료)의 출력을 그대로 소비한다.
> **중요 인터페이스 주의점**: `SPEC-MERCHANT-001`의 `POST /api/merchant/generate-content` 응답에서 `content_id`는 JSON 바디에 포함되지 **않으며**, 응답 헤더 `X-Content-Id`로만 전달된다(`apps/api/routers/merchant.py` `generate_content` 함수, `response.headers["X-Content-Id"] = content_id` 참조). 본 SPEC의 화면은 이 헤더 값을 반드시 읽어 세션 상태에 저장해야만 이후 승인/반려 호출(`/api/merchant/content/{content_id}/approve|reject`)이 가능하다.
> 선행 관계: 본 SPEC은 `SPEC-WEB-001`이 생성한 `apps/web` 스캐폴딩(`app/layout.tsx`, `lib/providers.tsx`, `next.config.ts` rewrites, `lib/api-client.ts`)을 재사용한다. 구현 순서는 SPEC-WEB-001 → SPEC-WEB-002 순이어야 하며, 스캐폴딩을 중복 생성하지 않는다.

---

## 1. Environment (환경)

- 실행 위치: `apps/web`(SPEC-WEB-001이 생성한 기존 스캐폴딩 위에 신규 화면만 추가).
- 대상 화면: `(merchant)` 라우트 그룹, 단일 페이지(`app/(merchant)/page.tsx`).
- 소비 API: 기존 백엔드(`apps/api`) 그대로 사용. `POST /api/merchant/generate-content` → (사용자 액션) → `POST /api/merchant/content/{content_id}/approve` 또는 `/reject`.
- 로컬 개발 전용 범위: 인증/로그인 없음(단일 사용자 데모), Vercel 배포는 범위 밖, `next dev`로 로컬에서 화면을 눈으로 확인하는 것이 목표.
- 백엔드에는 승인 대기 목록을 조회하는 `GET` 리스트 엔드포인트가 존재하지 않는다(`apps/api/routers/merchant.py` 확인 결과). 따라서 본 화면은 "서버에 이미 쌓여있는 여러 건의 대기 목록을 조회"하는 것이 아니라, **이번 세션에서 사용자가 방금 생성한 콘텐츠 1건을 즉시 미리보고 승인/반려하는 단일 흐름**으로 최소 범위를 한정한다(승인된 "최소" 정의와 일치).

## 2. Assumptions (가정)

- `SPEC-MERCHANT-001`/`SPEC-APPROVAL-GATE-001` 백엔드는 이미 구현·커밋 완료 상태이며, 본 SPEC 구현 중 `apps/api` 코드 변경은 발생하지 않는다.
- 사장님 입력(`merchant_profile`, `brand_tone`, `target_languages`, `recent_reviews`, `response_policy`)은 폼을 통해 프론트엔드에서 직접 입력하며, 실제 Supabase 매장 DB 조회/로그인 연동은 범위 밖이다.
- `content_id`는 `generate-content` 응답 헤더(`X-Content-Id`)에서만 얻을 수 있으며, 클라이언트 상태(React state, 새로고침 시 소실 가능)에만 저장한다 — 영속 저장(localStorage 등)은 이번 SPEC 범위 밖.
- 승인 대기 목록의 서버 사이드 조회(`GET` 리스트 API)는 존재하지 않으므로, "여러 건 목록 조회" 기능은 본 SPEC에 포함하지 않는다.
- 로컬 개발 시 FastAPI 서버는 `http://localhost:8000`에서 실행 중이며, `SPEC-WEB-001`이 설정한 `next.config.ts` rewrites 프록시를 그대로 재사용한다(CORS 설정 불필요, 승인된 기술 결정).

## 3. Requirements (EARS 형식 요구사항)

### R1 [Event-Driven] — 콘텐츠 생성 요청 및 content_id 획득

WHEN 사장님이 콘텐츠 생성 폼(`business_type`, `offerings`, `brand_tone`, `target_languages`)을 제출하면,
THEN 시스템은 `POST /api/merchant/generate-content`를 호출하고, 응답 헤더 `X-Content-Id`의 값을 화면 상태(`content_id`)로 저장해야 한다. 이 값을 저장하지 못하면 이후 승인/반려 호출이 불가능함을 사용자에게 알려야 한다.

### R2 [Ubiquitous] — ApprovalQueue 미리보기 표시

시스템은 **항상** 생성된 `offering_localization`(언어별 상품 설명), `sns_drafts`(3종), `review_replies`를 `ApprovalQueue` 컴포넌트에서 언어별/유형별로 구분해 미리보기로 표시해야 한다.

### R3 [Event-Driven] — 승인 처리

WHEN 사장님이 승인 버튼을 클릭하면,
THEN 시스템은 `POST /api/merchant/content/{content_id}/approve`를 호출하고, 성공 응답(`MerchantContentRecord`)의 `approval_status`(`approved`)로 화면 상태를 갱신해 표시해야 한다.

### R4 [Event-Driven] — 반려 처리

WHEN 사장님이 반려 버튼을 클릭하면,
THEN 시스템은 `POST /api/merchant/content/{content_id}/reject`를 호출하고, 성공 응답의 `approval_status`(`rejected`)로 화면 상태를 갱신해 표시해야 한다.

### R5 [Unwanted] — 미승인 상태의 게시/발송 완료 표시 금지

시스템은 `approval_status`가 `approved`로 확정되기 전에는 콘텐츠를 "게시됨" 또는 "발송됨"으로 표시**하지 않아야 한다**. 화면은 오직 백엔드가 반환한 `approval_status` 값(`pending_owner_review`/`approved`/`rejected`)만을 그대로 노출한다(structure.md §4.2 승인 게이트 원칙을 프론트엔드 표시 계층에서도 준수).

## 4. Specifications (세부 스펙)

### 4.1 화면/라우트

- `app/(merchant)/page.tsx` — 콘텐츠 생성 폼 + ApprovalQueue 미리보기 + 승인/반려 버튼을 단일 페이지에서 구성.
- `app/page.tsx`, `app/layout.tsx` — `SPEC-WEB-001`이 생성한 것을 그대로 재사용(중복 생성 없음).

### 4.2 컴포넌트

- `components/ApprovalQueue.tsx` — R2, R3, R4, R5 담당.

### 4.3 API 흐름 (요약, 상세는 plan.md §1.3)

```
사장님 생성 폼 제출
  → POST /api/merchant/generate-content
  → 응답 헤더 X-Content-Id → content_id 상태 저장 (R1)
  → 응답 바디(MerchantContentResponse) → ApprovalQueue 미리보기 (R2)
  → [승인 버튼] → POST /api/merchant/content/{content_id}/approve → 상태 갱신 (R3)
  → [반려 버튼] → POST /api/merchant/content/{content_id}/reject → 상태 갱신 (R4)
```

### 4.4 Traceability (추적성 태그)

- `@SPEC:WEB-002-R1` ~ `@SPEC:WEB-002-R5` — 구현 시 `apps/web/components/ApprovalQueue.tsx`, `apps/web/app/(merchant)/page.tsx`, `apps/web/lib/api-client.ts`(확장)에 태그 부여.

---

## HISTORY

- 2026-07-09: 최초 작성 (Phase 1B 후보 제안 승인 후 Phase 2 파일 생성, X-Content-Id 헤더 전달 방식 및 SPEC-WEB-001 스캐폴딩 재사용 명시)
