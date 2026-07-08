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

# SPEC-APPROVAL-GATE-001: 소상공인 콘텐츠 승인 게이트 (백엔드 상태 머신)

> 근거 문서: `refs/bakeroute_phase_03.md` §1 Step 4(승인 대기열 등록), §4(구현 노트 — 승인 게이트), `.moai/project/structure.md` §4.2("approval_status 승인 게이트를 백엔드 상태 머신으로 강제" — HARD 아키텍처 제약)
> 관련 SPEC / Dependencies: **`SPEC-MERCHANT-001`에 의존한다.** 본 SPEC의 입력은 SPEC-MERCHANT-001의 출력(`offering_localization`, `sns_drafts`, `review_replies` + 최상위 `approval_status: "pending_owner_review"` 필드)을 그대로 상속받는다. SPEC-MERCHANT-001 없이는 본 SPEC이 게이트를 걸 대상 콘텐츠 자체가 존재하지 않으므로, 구현 순서는 반드시 SPEC-MERCHANT-001 → SPEC-APPROVAL-GATE-001 순이어야 한다.

---

## 1. Environment (환경)

- 실행 위치: `apps/api/routers/merchant.py`(SPEC-MERCHANT-001과 동일 라우터 모듈에 승인 엔드포인트 추가) → `POST /api/merchant/content/:id/approve`.
- 서비스 레이어: `apps/api/services/approval_gate.py`(신규) — 외부 발행 트리거 앞단에서 `approval_status`를 검증하는 가드. structure.md §1 아키텍처 다이어그램에 이미 `services/approval_gate.py`로 명시되어 있음.
- 저장소: Supabase(PostgreSQL) — 승인 대기 중인 콘텐츠(`merchant_content` 테이블, 가칭)를 저장. `apps/api/services/route_copy_cache.py`의 ABC + InMemory + Supabase 3단 구조를 참조 패턴으로 채택.
- 외부 발행 연동: 카카오 알림톡 API / 이메일(승인 요청 알림 발송), SNS 게시 API(승인 후 트리거) — structure.md §5 외부 시스템 연동 표 참조.

## 2. Assumptions (가정)

- SPEC-MERCHANT-001이 생성한 콘텐츠 객체(`offering_localization`/`sns_drafts`/`review_replies` + `approval_status: pending_owner_review`)가 이미 존재하며, 본 SPEC은 이를 DB에 등록하는 시점부터 책임진다.
- 카카오 알림톡/이메일 발송 및 SNS 게시 API 자체의 실제 외부 연동(계정·API 키 발급, 실제 메시지 포맷)은 본 SPEC의 범위 밖일 수 있다 — `plan.md` §3에서 스텁/인터페이스 처리 여부를 명시한다.
- Supabase Row Level Security(RLS)로 매장 사장님이 자신의 매장 콘텐츠에만 접근 가능하도록 제한하는 것은 인프라 설정(마이그레이션) 영역이며, 본 SPEC은 애플리케이션 레벨 가드(서비스 레이어 검증)에 집중한다.

## 3. Requirements (EARS 형식 요구사항)

### G1 [Ubiquitous] — 승인 대기 상태로 항상 등록

시스템은 SPEC-MERCHANT-001이 생성한 소상공인 콘텐츠를 **항상** `approval_status = pending_owner_review` 상태로 저장소(DB)에 등록해야 한다. 등록 시점에 다른 상태(`approved`, `rejected` 등)로 저장되는 경로가 존재해서는 안 된다.

### G2 [Event-Driven] — 승인/반려 상태 전이

WHEN 사장님이 `POST /api/merchant/content/:id/approve`를 호출하면,
THEN 시스템은 해당 콘텐츠(`content_id`)의 `approval_status`를 `approved`로 전이시켜야 한다. (반려 액션이 별도 엔드포인트 또는 동일 엔드포인트의 파라미터로 제공되는 경우 `rejected`로 전이.)
- 존재하지 않는 `content_id`에 대한 승인 요청은 404를 반환해야 한다.
- 이미 `approved` 또는 `rejected` 상태인 콘텐츠에 대한 재승인 요청의 처리 방식(멱등 허용 또는 409 거부)은 `plan.md`에서 확정한다.

### G3 [Unwanted / State-Driven] — 승인 전 외부 발행 절대 차단 (최우선 하드 요구사항)

IF 콘텐츠의 `approval_status`가 `approved`가 아니면,
THEN 외부 발행을 트리거하는 모든 백엔드 로직(SNS 게시 API 호출, 카카오 알림톡/이메일을 통한 고객 응대 발송 API 호출)은 **절대 실행되지 않아야 한다**.
- 이 검증은 UI 상태와 무관하게 `services/approval_gate.py`와 같은 서비스 레이어에서 **항상** 수행되어야 하며, 프론트엔드를 우회해 직접 API를 호출하는 시나리오에서도 동일하게 차단되어야 한다(structure.md §4.2, §8).
- 이 요구사항은 본 SPEC 전체에서 가장 중요한 하드 제약이며, acceptance.md의 최우선 시나리오로 검증된다.

### G4 [Ubiquitous] — 승인 요청 알림 발송

시스템은 콘텐츠가 `pending_owner_review` 상태로 등록되면 **항상** 카카오 알림톡 또는 이메일을 통해 사장님에게 승인 요청 알림을 발송해야 한다.
- 알림 발송 자체의 실패(외부 서비스 장애 등)가 G1(대기열 등록)의 성공을 막아서는 안 된다(재발송 큐로 분리 처리, structure.md §5 "실패 시 대응" 참조).

## 4. Specifications (세부 스펙)

### 4.1 엔드포인트

- `POST /api/merchant/content/:id/approve` (승인, 필요 시 반려 파라미터 포함)

### 4.2 상태 전이 다이어그램 (structure.md §4.2)

```
pending_owner_review --(사장님 승인)--> approved --(외부 발행 트리거 허용)
pending_owner_review --(반려)--> rejected
```

### 4.3 승인 게이트 위치 (구현 계약)

`services/approval_gate.py`는 다음 형태의 가드 함수를 노출해야 한다(정확한 시그니처는 `plan.md` 참조):

```python
def ensure_approved(content: MerchantContentRecord) -> None:
    """approval_status != approved 이면 예외를 발생시켜 호출자의 외부 발행 로직 실행을 막는다."""
```

이 함수는 SNS 게시 API 호출부, 알림톡/이메일 발송 API 호출부 **양쪽 모두**의 진입점에서 호출되어야 한다.

### 4.4 Traceability (추적성 태그)

- `@SPEC:APPROVAL-GATE-001-G1` ~ `@SPEC:APPROVAL-GATE-001-G4` — `apps/api/services/approval_gate.py`, `apps/api/routers/merchant.py`, `apps/api/services/merchant_content_store.py`(신규, 가칭)에 태그 부여.

---

## HISTORY

- 2026-07-08: 최초 작성 (Phase 1B 후보 제안 승인 후 Phase 2 파일 생성, SPEC-MERCHANT-001 분리 승인안 반영)
