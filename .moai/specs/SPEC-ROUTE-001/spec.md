---
id: SPEC-ROUTE-001
version: 0.1.0
status: draft
created: 2026-07-08
updated: 2026-07-08
author: BakeRoute Team
priority: high
lifecycle_level: spec-first
---

# SPEC-ROUTE-001: 관광 동선 추천 에이전트 (Tourist Route Recommendation Agent)

> 근거 문서: `refs/bakeroute_phase_01.md`, `.moai/project/product.md` §6 Phase 1, `.moai/project/structure.md` §3.1, §4

## Related SPECs / Dependencies

- 없음 (본 SPEC은 Phase 1 파이프라인의 첫 단계이며 상위 의존성 없음)
- **하위 의존 SPEC**: `SPEC-LOCALE-001`(다국어 동선 카피 에이전트)이 본 SPEC의 `route JSON` 출력 스키마를 입력으로 상속받음. 본 SPEC의 출력 스키마 변경 시 `SPEC-LOCALE-001` 영향 검토 필수.

## Environment

- **아키텍처**: 모듈형 모놀리스(FastAPI 단일 앱), `routers/routes.py` 라우터 모듈
- **데이터베이스**: Supabase(PostgreSQL + PostGIS) — 매장/위치 반경 검색
- **LLM Provider**: OpenAI API (추천 사유 생성 전용, 랭킹 계산에는 미사용)
- **대상 업종(`business_type`/`category`)**: `cafe` | `bakery` | `bookstore` 3종
- **관광 회랑(`corridor_id`, 3개 고정값)**:
  - `CORRIDOR_01_SPACEWALK_YEONGILDAE`
  - `CORRIDOR_02_HOMIGOT_GURYONGPO`
  - `CORRIDOR_03_JUKDO_CLUSTER`
- **초기 데이터 규모**: 30~50개 큐레이션 매장 (Phase 0 산출물)

## Assumptions

- Phase 0에서 `store`, `corridor` 테이블 및 30~50개 큐레이션 매장 데이터가 이미 구축되어 있다고 가정한다.
- PostGIS 반경 검색에 필요한 매장 좌표(위경도)가 모든 큐레이션 매장에 대해 존재한다고 가정한다.
- OpenAI API 키 및 호출 가능한 네트워크 환경이 서버사이드에 구성되어 있다고 가정한다.
- Kakao Map API 또는 Mapbox Directions API 중 하나가 이동시간(`eta_walk_min`) 계산용으로 서버사이드에서 호출 가능하다고 가정한다(키 선택은 구현 단계에서 확정).

## Requirements (EARS 형식)

### R1. [Ubiquitous] 근접 매장 필터링과 영업 상태 검증
시스템은 항상 관광 스팟 좌표를 기준으로 PostGIS 반경 검색을 수행하여 `candidate_stores`를 조회하고, `closed=true`인 매장을 결과에서 완전히 제외해야 한다.

### R2. [Event-Driven] 결정론적 스코어링과 추천 사유 생성
WHEN 사용자가 `tourist_spot`, `corridor_id`, `time_of_day`, `theme_preference`를 지정하여 `POST /api/routes/recommend`를 호출하면, 시스템은 근접성/체류시간/카테고리다양성/이동부담/리뷰품질 5요소 가중합을 **결정론적 코드**(LLM 미위임)로 계산해 `score_breakdown`을 생성하고, 상위 N개 매장에 대해 LLM(Temperature 0.2~0.3)으로 1~2문장의 추천 사유(`reason`)를 생성해야 한다.

### R3. [Unwanted] 할루시네이션 및 근거 없는 사유 금지
시스템은 `ranked_candidate_stores` 배열에 없는 매장·메뉴·영업시간을 추천 결과에 포함하지 않아야 하며, `score_breakdown`상 실제로 기여하지 않은 요소를 추천 사유에서 언급하지 않아야 한다(예: 리뷰 점수가 낮은데 "리뷰가 좋아서"라고 서술 금지).

### R4. [Ubiquitous] corridor_id 일관성 보장
시스템은 항상 응답 JSON(`route`, `recommended_stops[]`)에 `corridor_id`를 포함해야 하며, 각 매장(`store`)은 최소 1개 이상의 `corridor_id`에 소속되어 있음을 검증해야 한다.

### R5. [Optional] 응답 속도 최적화
가능하면 동선 추천 API 응답을 3초 이내에 반환한다. 스코어링은 결정론적 코드로, LLM 호출은 사유 생성에만 한정하여 지연을 최소화한다.

## Specifications

### 입력 스키마 (refs/bakeroute_phase_01.md §3 Input Data 준용)

```json
{
  "tourist_spot": "string",
  "corridor_id": "CORRIDOR_01_SPACEWALK_YEONGILDAE | CORRIDOR_02_HOMIGOT_GURYONGPO | CORRIDOR_03_JUKDO_CLUSTER",
  "time_of_day": "HH:MM",
  "theme_preference": ["string"],
  "ranked_candidate_stores": [
    {
      "store_id": "string",
      "name": "string",
      "category": "cafe | bakery | bookstore",
      "distance_m": "number",
      "eta_walk_min": "number",
      "tags": ["string"],
      "review_score": "number",
      "closed": "boolean",
      "score_breakdown": {
        "proximity": "number",
        "dwell_fit": "number",
        "category_diversity": "number",
        "travel_friction": "number",
        "review_quality": "number"
      }
    }
  ]
}
```

### 출력 스키마 (refs/bakeroute_phase_01.md §3 Output Data 준용)

```json
{
  "phase_1_status": "success | error",
  "corridor_id": "string",
  "route": {
    "origin": "string",
    "recommended_stops": [
      {
        "store_id": "string",
        "name": "string",
        "eta_walk_min": "number",
        "reason": "string",
        "theme_match": ["string"]
      }
    ],
    "route_summary": "string"
  }
}
```

## HISTORY

- 2026-07-08: 최초 작성 (Phase 1 SPEC 후보안 사용자 승인 후 spec-builder 에이전트 생성, 옵션 A 분리형 채택)
