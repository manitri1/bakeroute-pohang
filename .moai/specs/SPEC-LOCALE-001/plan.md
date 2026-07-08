# SPEC-LOCALE-001 구현 계획 (Implementation Plan)

> 참조: `refs/bakeroute_phase_02.md`(시스템 프롬프트 원문 및 I/O JSON 스키마), `.moai/project/tech.md`(기술 스택), `.moai/project/structure.md`(아키텍처), `SPEC-ROUTE-001`(입력 스키마 의존)

## 1. 기술 스택 (tech.md 기준)

| 레이어 | 기술 | 비고 |
| --- | --- | --- |
| Backend | FastAPI (Python) | `routers/localize.py` 라우터 모듈 |
| LLM | OpenAI API | 다국어 카피 생성 (Temperature 0.5~0.6) |
| 비동기 처리 | `asyncio.gather` | ko/en/ja 3개 언어 병렬 호출 |
| 캐싱 | Postgres 캐시 테이블 또는 Redis | 동일 corridor_id+매장 조합 재사용 |
| 스키마 검증 | Pydantic | route_json, localized_route 스키마 |
| 테스트 | pytest | 통합 테스트 중심(어투 검증 포함) |

## 2. 모듈 구성

### 2.1 `routers/localize.py`
- `POST /api/routes/localize` 엔드포인트 정의
- 요청 파싱(`route_json` + `target_language` + `brand_tone`) → 캐시 조회 → 캐시 미스 시 `services/llm_orchestration.py` 호출 → 캐시 저장 → 응답 반환

### 2.2 다국어 병렬 처리 로직 (`asyncio.gather` 기반)
- `target_languages: ["ko", "en", "ja"]` 배열을 병렬 호출로 순회
- 각 언어별 독립 요청이지만 동일한 `route_json` 컨텍스트 공유
- 실패한 언어는 개별 재시도, 전체 요청을 실패시키지 않는 부분 성공(partial success) 처리 고려

### 2.3 `services/llm_orchestration.py` 확장 — 다국어 카피 생성
- `refs/bakeroute_phase_02.md` §2의 마스터 시스템 프롬프트를 그대로 사용
- 컨텍스트 변수: `ROUTE_JSON`, `TARGET_LANGUAGE`, `BRAND_TONE`
- 3단계 파이프라인: 테마 태그 정규화 → 1문단(2~3문장) 요약 → SNS 캡션(15자/8단어 내외) 파생
- Temperature 0.5~0.6 고정
- `business_type`(cafe/bakery/bookstore)에 따라 관련 태그만 유지하고 무관한 태그 제외 (예: 독립서점은 "indie bookstore", "book cafe" 태그 우선)

### 2.4 캐싱 전략 (Postgres/Redis)
- 캐시 키: `corridor_id` + `store_id 조합 해시` + `target_language`
- Postgres 캐시 테이블(예: `localized_route_cache`) 또는 Redis 중 하나 선택(구현 단계에서 확정)
- 캐시 히트 시 LLM 호출 생략, TTL 또는 수동 무효화(매장 정보 갱신 시) 전략 정의 필요

### 2.5 Pydantic 스키마
- `RouteJsonInput`: origin, recommended_stops[](store_id, name, eta_walk_min, reason, theme_match), route_summary
- `LocalizeRequest`: route_json, target_language(Enum: ko/en/ja), brand_tone
- `LocalizedRoute`: summary, theme_tags, sns_caption
- `LocalizeResponse`: phase_2_status, language, localized_route

## 3. 마일스톤 (우선순위 기반, 시간 예측 없음)

### 1순위 목표 (Primary Goal)
- `routers/localize.py` 엔드포인트 및 Pydantic 스키마 정의 (SPEC-ROUTE-001 출력 스키마와의 계약 테스트 포함)
- 단일 언어(예: ko) 카피 생성 파이프라인 구현 및 어투 관례 검증

### 2순위 목표 (Secondary Goal)
- `asyncio.gather` 기반 ko/en/ja 3개 언어 병렬 처리 구현
- 할루시네이션 방지 검증(route_json 외 정보 생성 금지) 통합 테스트

### 최종 목표 (Final Goal)
- Postgres 캐시 테이블 또는 Redis 캐싱 전략 구현 및 캐시 히트/미스 테스트
- `<LanguageTabs>` 프론트엔드 연동을 고려한 응답 스키마 최종 검증

### 선택 목표 (Optional Goal)
- 브랜드 톤(`brand_tone`) 매장별 커스터마이징 DB 조회 로직

## 4. 리스크 및 대응 방안

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| 할루시네이션 | LLM이 route_json에 없는 매장명·거리·시간을 새로 생성 | 시스템 프롬프트 하드코딩 제약 + 출력 후처리 시 원본 route_json과 대조 검증 |
| 과장 광고 표현 | "최고", "무조건" 등 금지 표현 사용 | 금칙어 필터 + 시스템 프롬프트 제약 |
| 언어별 어투 오류 | 한국어 반말, 영어 격식체 등 관례 위반 | 언어별 acceptance 테스트로 어투 패턴 검증(정규식/키워드 체크) |
| 병렬 호출 실패 | 3개 언어 중 일부 호출 실패 시 전체 응답 지연/실패 | 언어별 개별 재시도, 부분 성공 응답 스키마 고려 |
| SPEC-ROUTE-001 스키마 변경 영향 | 상위 SPEC 출력 스키마 변경 시 본 SPEC 파싱 오류 | 계약 테스트(contract test)로 스키마 일치 여부 CI에서 상시 검증 |

## 5. 참조 문서

- `refs/bakeroute_phase_02.md`: 시스템 프롬프트 원문, 3단계 추론 체인, I/O JSON 스키마, 구현 노트
- `SPEC-ROUTE-001/spec.md`: 입력 스키마(route_json) 출처
- `.moai/project/structure.md` §3.2, §4.3: 하드 아키텍처 제약(할루시네이션 방지, 캐싱 전략)
- `.moai/project/tech.md` §2.2, §8: 백엔드 라이브러리 버전, Temperature 파라미터 원칙
