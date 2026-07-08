---
id: SPEC-LOCALE-001
version: 0.1.0
status: draft
created: 2026-07-08
updated: 2026-07-08
author: BakeRoute Team
priority: high
lifecycle_level: spec-first
---

# SPEC-LOCALE-001: 다국어 동선 카피 에이전트 (Multilingual Route Copy Agent)

> 근거 문서: `refs/bakeroute_phase_02.md`, `.moai/project/product.md` §6 Phase 1, `.moai/project/structure.md` §3.2, §4

## Related SPECs / Dependencies

- **상위 의존 SPEC**: `SPEC-ROUTE-001` (관광 동선 추천 에이전트)
  - 본 SPEC의 입력(`route_json`)은 `SPEC-ROUTE-001`의 출력 스키마(`phase_1_status`, `corridor_id`, `route.origin`, `route.recommended_stops[]`, `route.route_summary`)를 그대로 상속받는다.
  - `SPEC-ROUTE-001`의 출력 스키마가 변경되면 본 SPEC의 입력 파싱 로직 및 계약 테스트를 함께 갱신해야 한다.
  - 데이터 흐름: 여행객이 관광 스팟 선택 → `SPEC-ROUTE-001` 처리 → route JSON 즉시 상속 → 본 SPEC(`SPEC-LOCALE-001`) 처리 → 언어별 로컬라이즈드 결과 반환 (product.md §6 Phase 1, structure.md §6 데이터 흐름 참조)

## Environment

- **아키텍처**: 모듈형 모놀리스(FastAPI 단일 앱), `routers/localize.py` 라우터 모듈
- **LLM Provider**: OpenAI API (다국어 카피 생성, Temperature 0.5~0.6)
- **지원 언어**: 한국어(ko), 영어(en), 일본어(ja) — 3개 언어 병렬 처리(`asyncio.gather`)
- **대상 업종(`business_type`/`category`)**: `cafe` | `bakery` | `bookstore` 3종 (테마 태그 정규화 시 업종별 관련 태그만 유지)
- **캐싱 인프라**: Postgres 캐시 테이블 또는 Redis (동일 `corridor_id` + 매장 조합 카피 재사용)

## Assumptions

- `SPEC-ROUTE-001`이 이미 구현되어 `route_json` 출력을 정상적으로 생성한다고 가정한다.
- 브랜드 톤(`brand_tone`) 기본값은 "warm & inviting"이며, 매장/서비스 단위로 DB에서 조회 가능하다고 가정한다.
- OpenAI API가 3개 언어 병렬 호출(`asyncio.gather`)을 지원할 수 있는 요청 한도(rate limit) 내에서 운영된다고 가정한다.

## Requirements (EARS 형식)

### R1. [Ubiquitous] route_json 상속 및 병렬 다국어 처리
시스템은 항상 `SPEC-ROUTE-001`의 `route_json` 출력을 입력으로 받아, `ko`/`en`/`ja` 3개 언어에 대해 `asyncio.gather` 기반 병렬 처리로 로컬라이즈드 콘텐츠를 생성해야 한다.

### R2. [Event-Driven] 3단계 카피 생성 파이프라인
WHEN `POST /api/routes/localize`가 `route_json`과 `target_language`를 수신하면, 시스템은 (1) 테마 태그 정규화 → (2) 1문단(2~3문장) 요약 생성(Temperature 0.5~0.6) → (3) 15자 내외(영어 8단어 내외) SNS 캡션 파생 순서로 처리해야 한다.

### R3. [Unwanted] 신규 사실 생성 및 과장 표현 금지
시스템은 `route_json`에 없는 매장명·거리·이동시간·영업시간을 새로 생성하지 않아야 하며, 과장 광고 표현("최고", "무조건", "100% 만족" 등)을 사용하지 않아야 한다.

### R4. [State-Driven] 언어별 어투 관례 준수
IF 대상 언어가 `ko`/`en`/`ja` 중 하나이면, 시스템은 언어별 어투 관례(한국어 존댓말, 영어 친근한 2인칭, 일본어 정중체 です・ます)를 준수하여 콘텐츠를 생성해야 한다.

### R5. [Optional] 카피 캐싱
가능하면 동일 `corridor_id` + 매장 조합의 카피는 Postgres 캐시 테이블 또는 Redis에 저장하여 재생성을 최소화한다.

## Specifications

### 입력 스키마 (refs/bakeroute_phase_02.md §3 Input Data 준용, SPEC-ROUTE-001 출력 상속)

```json
{
  "route_json": {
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
  },
  "target_language": "ko | en | ja",
  "brand_tone": "string (기본값: warm & inviting)"
}
```

### 출력 스키마 (refs/bakeroute_phase_02.md §3 Output Data 준용)

```json
{
  "phase_2_status": "success | error",
  "language": "ko | en | ja",
  "localized_route": {
    "summary": "string",
    "theme_tags": ["string"],
    "sns_caption": "string"
  }
}
```

## HISTORY

- 2026-07-08: 최초 작성 (Phase 1 SPEC 후보안 사용자 승인 후 spec-builder 에이전트 생성, 옵션 A 분리형 채택, SPEC-ROUTE-001 의존성 명시)
