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

# SPEC-WEB-002: 구현 계획 (plan.md)

## 1. 기술 접근 방식

### 1.1 재사용 대상 (SPEC-WEB-001 스캐폴딩)

본 SPEC은 새 프로젝트 스캐폴딩을 생성하지 않는다. 다음 파일을 `SPEC-WEB-001`이 만든 그대로 재사용한다(중복 생성 금지, DDD PRESERVE):

- `apps/web/app/layout.tsx` (루트 레이아웃 + `QueryClientProvider`)
- `apps/web/lib/providers.tsx`
- `apps/web/next.config.ts` (rewrites 프록시 설정 — CORS 불필요, 동일하게 재사용)
- `apps/web/app/page.tsx` (랜딩 링크에 `(merchant)` 링크가 이미 포함되어 있어야 함 — `SPEC-WEB-001` 구현 시 두 링크를 모두 넣어두었는지 확인)
- `apps/web/lib/api-client.ts` (공통 fetch 래퍼 — 본 SPEC은 이 파일에 함수를 **추가**하는 방식으로 확장하며 기존 `recommend`/`localize` 관련 함수 시그니처는 변경하지 않는다)

### 1.2 신규 컴포넌트/파일

| 파일 | 역할 |
| --- | --- |
| `apps/web/app/(merchant)/page.tsx` | 콘텐츠 생성 폼(`business_type`, `offerings`, `brand_tone`, `target_languages`, `recent_reviews`, `response_policy`) + ApprovalQueue 조립. `content_id`를 로컬 컴포넌트 상태(`useState`)로 보관. |
| `apps/web/components/ApprovalQueue.tsx` | `offering_localization`/`sns_drafts`/`review_replies` 미리보기 + 승인/반려 버튼 (R2~R5). shadcn/ui `Card`, `Tabs`, `Button`, `Badge`(approval_status 표시) 기반. |
| `apps/web/lib/api-client.ts` (확장) | `generateMerchantContent(req)` — 응답 헤더 `X-Content-Id`와 JSON 바디를 함께 반환하는 신규 함수(§1.3). `approveContent(contentId)`, `rejectContent(contentId)` 신규 함수 추가. |
| `apps/web/lib/types.ts` (확장, SPEC-WEB-001에서 생성) | `MerchantContentRequest/Response`, `MerchantContentRecord`, `ApprovalStatus` 등 `apps/api/models/merchant.py` 대응 타입 추가. |

### 1.3 X-Content-Id 헤더 추출 로직 (R1 핵심)

`generate-content` 응답은 JSON 바디와 헤더 양쪽 모두에서 정보를 읽어야 하므로, 공통 `apiClient.post<T>()`가 바디만 반환하는 형태라면 이 호출만은 별도 함수로 분리한다(SPEC-WEB-001의 `apiClient.post` 시그니처는 변경하지 않음 — DDD PRESERVE):

```ts
// apps/web/lib/api-client.ts (확장분)
export async function generateMerchantContent(
  req: MerchantContentRequest
): Promise<{ data: MerchantContentResponse; contentId: string | null }> {
  const res = await fetch("/api/merchant/generate-content", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    throw new Error(`generate-content failed: ${res.status}`);
  }
  const data: MerchantContentResponse = await res.json();
  const contentId = res.headers.get("X-Content-Id");
  return { data, contentId };
}

export async function approveContent(contentId: string): Promise<MerchantContentRecord> {
  const res = await fetch(`/api/merchant/content/${contentId}/approve`, { method: "POST" });
  if (!res.ok) throw new Error(`approve failed: ${res.status}`);
  return res.json();
}

export async function rejectContent(contentId: string): Promise<MerchantContentRecord> {
  const res = await fetch(`/api/merchant/content/${contentId}/reject`, { method: "POST" });
  if (!res.ok) throw new Error(`reject failed: ${res.status}`);
  return res.json();
}
```

- `contentId`가 `null`이면(헤더 누락 등 예외 상황) 화면에 "승인/반려를 진행할 수 없습니다" 경고를 표시하고 승인/반려 버튼을 비활성화한다(R1 후반부 요구사항).
- `app/(merchant)/page.tsx`는 `useMutation`으로 `generateMerchantContent`를 감싸고, `onSuccess`에서 `contentId`를 컴포넌트 상태로 저장한 뒤 `ApprovalQueue`에 props로 전달한다.

### 1.4 승인/반려 상태 갱신 (R3, R4, R5)

- 승인/반려 버튼 클릭 시 `useMutation({ mutationFn: () => approveContent(contentId) })` 또는 `rejectContent`를 호출하고, 성공 시 응답의 `approval_status`로 화면 상태(`Badge` 컴포넌트 색상 포함: `pending_owner_review`=회색, `approved`=녹색, `rejected`=빨강)를 갱신한다.
- R5 준수: 화면 어디에도 "게시됨"/"발송됨" 문구를 하드코딩하지 않는다 — 오직 `approval_status` 값 자체(`pending_owner_review`/`approved`/`rejected`)를 텍스트로 노출한다.

### 1.5 Milestone (우선순위 기준, 시간 예측 없음)

- **주요 목표(Primary Goal)**: R1(생성 + X-Content-Id 추출) + R2(ApprovalQueue 미리보기) 구현.
- **차순위 목표(Secondary Goal)**: R3(승인)·R4(반려) 버튼 및 상태 갱신 구현.
- **최종 목표(Final Goal)**: R5(미승인 게시/발송 표시 금지 검증) + Vitest+RTL 커버리지 80%+ 달성.
- **선택 목표(Optional Goal)**: `content_id`를 `sessionStorage`에 보관해 새로고침 후에도 승인/반려를 이어갈 수 있도록 하는 개선(백엔드에 리스트 조회 API가 없으므로 완전한 영속화는 불가능함을 명시).

## 2. 아키텍처 설계 방향

- `structure.md` §2 제안 디렉토리 구조를 그대로 따른다: `apps/web/app/(merchant)/`, `apps/web/components/`.
- 백엔드(`apps/api`)는 무변경(DDD PRESERVE) — 프론트엔드는 순수 소비자 역할만 수행한다.
- 서버 사이드 승인 목록 조회(`GET` 리스트) API가 없다는 제약을 그대로 인정하고, "다건 승인 큐 관리"가 아닌 "단건 생성→검토→승인/반려" 데모 흐름으로 스코프를 명확히 한정한다(spec.md §1 참조).

## 3. 리스크 및 대응

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| X-Content-Id 헤더 누락/파싱 실패 | `res.headers.get("X-Content-Id")`가 `null`을 반환하면 이후 승인/반려 자체가 불가능 | §1.3 `contentId: string \| null` 타입으로 명시하고, `null`일 때 UI 경고 + 버튼 비활성화 |
| 공통 fetch 래퍼와의 불일치 | `apiClient.post<T>()`가 바디만 반환하는 경우 헤더를 읽을 수 없음 | `generateMerchantContent`를 별도 함수로 분리(§1.3), 기존 `apiClient.post` 시그니처는 변경하지 않음 |
| 승인/반려 409 응답(동시 수정) | 백엔드가 `content {content_id} was concurrently modified` 409를 반환할 수 있음(`apps/api/routers/merchant.py`) | `useMutation`의 `onError`에서 409 상태 코드를 감지해 "다시 시도해주세요" 메시지 표시(재시도는 사용자 수동) |
| 서버에 승인 대기 목록 조회 API 부재 | 새로고침 시 이전에 생성한 콘텐츠를 다시 불러올 방법이 없음 | spec.md §1에서 범위를 "단건 세션 흐름"으로 명시적으로 한정, 추후 백엔드에 `GET` 리스트 엔드포인트가 추가되면 후속 SPEC에서 다건 큐 화면으로 확장 |

## 4. 품질 게이트

- Vitest + React Testing Library 커버리지 80%+ (`tech.md` §4 Frontend 목표).
- ESLint 0건, `tsc --noEmit` 0 에러.
- `X-Content-Id` 헤더 추출 로직(§1.3)은 mock fetch 기반 단위 테스트로 최소 1건(정상 케이스) + 1건(헤더 누락 케이스) 검증.

---

## HISTORY

- 2026-07-09: 최초 작성
