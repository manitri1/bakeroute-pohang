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

# SPEC-APPROVAL-GATE-001: 구현 계획 (plan.md)

> I/O 계약 근거: `refs/bakeroute_phase_03.md` §3(Output Data — `approval_status` 필드), §4(구현 노트 — 승인 게이트, 요청 흐름). 본 SPEC이 소비하는 입력은 SPEC-MERCHANT-001의 출력 스키마와 100% 동일하다(별도 변환 계층 불필요).

## 1. 기술 접근 방식

### 1.1 재사용 대상 — `route_copy_cache.py` 3단 구조를 승인 큐 저장소에 이식

`apps/api/services/route_copy_cache.py`는 다음 3단 구조를 이미 확립하고 있으며, 본 SPEC은 이를 그대로 참조 패턴(reference pattern)으로 채택한다:

| 기존 (`route_copy_cache.py`) | 신규 (`merchant_content_store.py`, 가칭) |
| --- | --- |
| `RouteCopyCache(ABC)` — `get(cache_key)` / `set(cache_key, copy, *, corridor_id="")` | `MerchantContentStore(ABC)` — `get(content_id)` / `save(content) -> content_id` / `update_status(content_id, new_status)` |
| `InMemoryRouteCopyCache` | `InMemoryMerchantContentStore` — 기본 pytest 스위트용, 실제 DB 연결 불필요 |
| `SupabaseRouteCopyCache` (SQLAlchemy, named bind parameter, `SUPABASE_DB_URL` lazy engine) | `SupabaseMerchantContentStore` — 동일한 SQLAlchemy 패턴, `@pytest.mark.supabase`로 마킹해 CI 기본 실행에서는 스킵(기존 `PostGISStoreRepository`/`SupabaseRouteCopyCache` 테스트 관례와 동일) |

차이점: `route_copy_cache`는 캐시(재생성 최소화, TTL 개념 없음/덮어쓰기)이지만, 본 SPEC의 저장소는 **상태를 가진 레코드**(승인/반려 전이 필요)이므로 `update_status` 메서드가 추가로 필요하다. `get`/`save`는 캐시의 `get`/`set`과 유사하되, `save`는 최초 등록 시 `content_id`를 발급/반환해야 한다(캐시는 키를 호출자가 미리 만들어 전달하는 반면, 승인 큐는 신규 레코드마다 고유 ID 필요 — UUID 또는 DB auto-increment).

### 1.2 신규 컴포넌트

| 파일 | 역할 |
| --- | --- |
| `apps/api/models/merchant.py` (SPEC-MERCHANT-001과 공유, 확장) | `MerchantContentRecord`(content_id, store_id, approval_status, offering_localization, sns_drafts, review_replies, created_at) 추가 |
| `apps/api/services/merchant_content_store.py` (신규) | `MerchantContentStore(ABC)` + `InMemoryMerchantContentStore` + `SupabaseMerchantContentStore` (§1.1 참조) |
| `apps/api/services/approval_gate.py` (신규, structure.md에 이미 명시된 파일명) | `ensure_approved(content: MerchantContentRecord) -> None` 가드 함수. `approval_status != approved`이면 `ApprovalRequiredError` 예외 발생. SNS 게시/알림 발송 함수 진입부에서 반드시 호출. |
| `apps/api/routers/merchant.py` (SPEC-MERCHANT-001과 공유, 확장) | `POST /api/merchant/content/:id/approve` 엔드포인트 추가 |
| `apps/api/services/notification.py` (신규, 스텁) | 카카오 알림톡/이메일 발송 — §3 참조, 실제 외부 연동 대신 인터페이스 + 로깅 스텁으로 이연 |

### 1.3 카카오 알림톡/이메일 발송 — 스텁 처리 결정

**결정: 스텁(인터페이스만 구현)으로 이연한다.** 이유:
- 카카오 알림톡 API/이메일 발송 서비스(SendGrid 등)는 실제 계정·API 키·템플릿 사전 승인이 필요하며, 이는 `/moai:2-run` 구현 세션에서 확보 불가능한 외부 자원이다.
- `structure.md` §5는 "실패 시 대응: 재발송 큐"까지 요구하므로, 실제 프로덕션 연동은 별도 SPEC(예: `SPEC-NOTIFY-001`) 또는 인프라 설정 작업으로 분리하는 것이 적절하다.
- 스텁 설계: `NotificationSender(ABC)` 인터페이스 + `LoggingNotificationSender`(실발송 대신 로그만 기록, 기본 구현) + `KakaoAlimtalkSender`/`EmailSender`(실제 연동은 TODO 주석과 함께 `NotImplementedError` 또는 향후 구현 자리로 남김). G4 요구사항의 pytest 검증은 `LoggingNotificationSender`가 호출되었는지(mock 검증)로 충족한다.

### 1.4 approval_gate.py 설계 세부

```python
class ApprovalRequiredError(RuntimeError):
    """approval_status가 approved가 아닌 콘텐츠에 대해 외부 발행을 시도했을 때 발생."""

def ensure_approved(content: MerchantContentRecord) -> None:
    if content.approval_status != ApprovalStatus.APPROVED:
        raise ApprovalRequiredError(
            f"content {content.content_id} is not approved (status={content.approval_status})"
        )
```

- 이 함수는 **SNS 게시 호출부**와 **알림/응대 발송 호출부** 양쪽에서 첫 줄에 호출되어야 하며, 단위 테스트는 이 두 호출부 각각에 대해 "미승인 상태에서 호출 시 예외 발생" 케이스를 반드시 포함한다(acceptance.md 최우선 시나리오).
- 재승인/중복 승인 요청 처리: 멱등 허용(이미 `approved`인 콘텐츠에 재승인 요청이 오면 200 OK로 무시) — 반려 후 재승인 요청은 명시적으로 재생성(SPEC-MERCHANT-001 재호출) 후에만 가능하도록 제한(반려 상태에서 바로 승인 전이는 허용하지 않음).

### 1.5 Milestone (우선순위 기준, 시간 예측 없음)

- **주요 목표(Primary Goal)**: G1(대기 상태 등록) + G3(승인 전 외부 발행 차단 가드) — 이것이 가장 중요한 하드 요구사항이므로 최우선 구현.
- **차순위 목표(Secondary Goal)**: G2(승인/반려 상태 전이 엔드포인트).
- **최종 목표(Final Goal)**: G4(알림 발송, 스텁 기반) + `MerchantContentStore` Supabase 구현.
- **선택 목표(Optional Goal)**: 재발송 큐(dead-letter queue) 설계, Redis/Celery 연동(structure.md는 "Phase 2 이후"로 명시 — 본 SPEC에서는 스텁까지만).

## 2. 아키텍처 설계 방향

- `services/approval_gate.py`는 순수 로직(DB/네트워크 의존 없음)으로 유지해 100% 분기 커버리지 목표(tech.md §4)를 현실적으로 달성 가능하게 한다.
- `MerchantContentStore`는 `route_copy_cache.py`와 동일하게 ABC 기반 DI로 설계해, 승인 게이트 로직 자체의 단위 테스트가 실제 Supabase 연결 없이 `InMemoryMerchantContentStore`만으로 완결되도록 한다.
- 라우터 계층(`routers/merchant.py`)은 SPEC-MERCHANT-001과 파일을 공유하되, 함수/엔드포인트는 명확히 분리(생성 엔드포인트 vs 승인 엔드포인트)해 두 SPEC의 책임 경계가 코드 레벨에서도 드러나도록 한다.

## 3. 리스크 및 대응

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| 게이트 우회 | 프론트엔드 UI 숨김만으로는 직접 API 호출을 막을 수 없음 | `ensure_approved`를 서비스 레이어 진입점(SNS 게시/알림 발송 함수 첫 줄)에 강제하고, 라우터에서 직접 외부 API를 호출하는 코드 경로를 만들지 않도록 코드 리뷰 체크리스트에 추가 |
| 외부 연동 미비 | 카카오 알림톡/이메일 실제 연동 부재로 G4가 "형식적으로만" 통과 | §1.3 결정에 따라 스텁임을 명시적으로 SPEC/plan.md/코드 주석에 남기고, 후속 SPEC 필요성을 HISTORY에 기록 |
| 상태 전이 경합 | 동시에 두 번 승인 요청이 오는 경우(concurrent approve) | DB 레벨 조건부 업데이트(`WHERE approval_status = 'pending_owner_review'`)로 원자성 확보, 애플리케이션 레벨 락은 사용하지 않음(Supabase Postgres 트랜잭션에 위임) |
| 재승인/반려 후 재요청 혼선 | 반려된 콘텐츠에 승인 요청이 오는 경우 상태 정의 모호 | §1.4에서 반려 상태는 승인으로 직접 전이 불가로 명시, 400/409 응답 |

## 4. 품질 게이트

- `services/approval_gate.py`: pytest 통합 테스트 100% 분기 커버(tech.md §4 "human-in-the-loop 강제 로직이므로").
- ruff 0건 (lsp-baseline.json 기준).
- `MerchantContentStore` 구현체 2종(InMemory/Supabase) 모두 동일한 ABC 계약 테스트를 공유(파라미터화 테스트 권장, `route_copy_cache.py` 기존 테스트 스위트 구조 참고).

---

## HISTORY

- 2026-07-08: 최초 작성
