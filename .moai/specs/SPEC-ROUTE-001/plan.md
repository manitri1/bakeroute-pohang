# SPEC-ROUTE-001 구현 계획 (Implementation Plan)

> 참조: `refs/bakeroute_phase_01.md`(시스템 프롬프트 원문 및 I/O JSON 스키마), `.moai/project/tech.md`(기술 스택), `.moai/project/structure.md`(아키텍처)

## 1. 기술 스택 (tech.md 기준)

| 레이어 | 기술 | 비고 |
| --- | --- | --- |
| Backend | FastAPI (Python) | `routers/routes.py` 라우터 모듈 |
| Database | Supabase (PostgreSQL + PostGIS) | 반경 검색, 매장/회랑 매칭 |
| LLM | OpenAI API | 추천 사유 생성 전용 (Temperature 0.2~0.3) |
| 스키마 검증 | Pydantic | `models/` 하위 store, corridor, ranked_candidate_store 스키마 |
| 테스트 | pytest | 스코어링 로직 90%+ 커버리지 목표 |

## 2. 모듈 구성

### 2.1 `routers/routes.py`
- `POST /api/routes/recommend` 엔드포인트 정의
- 요청 파싱(Pydantic 모델) → `services/scoring.py` 호출 → `services/llm_orchestration.py` 호출 → 응답 조립

### 2.2 `services/scoring.py` — 결정론적 5요소 가중합 스코어링
- **입력**: PostGIS 반경 검색 결과(`candidate_stores`)
- **처리**: 근접성(proximity), 체류시간 적합도(dwell_fit), 카테고리 다양성(category_diversity), 이동 부담(travel_friction), 리뷰 품질(review_quality) 5요소를 가중합하여 `score_breakdown` 산출
- **하드 제약**: LLM 미위임, 순수 함수(pure function)로 구현하여 동일 입력 → 동일 출력(재현성) 보장
- `closed=true` 매장은 스코어링 이전 단계에서 필터링

### 2.3 `services/llm_orchestration.py` — OpenAI API 호출 (사유 생성 전용)
- `refs/bakeroute_phase_01.md` §2의 마스터 시스템 프롬프트를 그대로 사용
- 컨텍스트 변수: `TOURIST_SPOT`, `CORRIDOR_ID`, `TIME_OF_DAY`, `THEME_PREFERENCE`, `RANKED_CANDIDATE_STORES`
- Temperature 0.2~0.3 고정
- 출력은 엄격한 JSON 스키마(§3 Output Data)를 준수하도록 강제 파싱/검증

### 2.4 `models/` — Pydantic 스키마
- `Store`: store_id, name, category(`cafe`/`bakery`/`bookstore`), distance_m, eta_walk_min, tags, review_score, closed
- `Corridor`: corridor_id(3개 고정값 Enum), name
- `RankedCandidateStore`: Store + score_breakdown(ScoreBreakdown)
- `ScoreBreakdown`: proximity, dwell_fit, category_diversity, travel_friction, review_quality
- `RouteRecommendationRequest` / `RouteRecommendationResponse`

## 3. 마일스톤 (우선순위 기반, 시간 예측 없음)

### 1순위 목표 (Primary Goal)
- PostGIS 반경 검색 쿼리 구현 및 `closed=true` 필터링
- `services/scoring.py` 결정론적 스코어링 함수 구현 + pytest 단위 테스트(90%+ 커버리지)

### 2순위 목표 (Secondary Goal)
- `services/llm_orchestration.py` OpenAI API 연동, 추천 사유 생성 로직 + JSON 스키마 검증
- 정합성 검증 로직(DB 미존재 매장 언급 여부, 영업시간 유효성, `corridor_id` 일관성) 구현

### 최종 목표 (Final Goal)
- `routers/routes.py` 엔드포인트 통합, End-to-End 통합 테스트
- 이동시간(`eta_walk_min`) 계산을 위한 Kakao Map API 또는 Mapbox Directions API 서버사이드 연동

### 선택 목표 (Optional Goal)
- 응답 캐싱(동일 `tourist_spot` + `corridor_id` + `theme_preference` 조합)으로 반복 요청 지연 단축

## 4. 리스크 및 대응 방안

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| 할루시네이션 | LLM이 `ranked_candidate_stores`에 없는 매장/메뉴/영업시간을 언급 | 시스템 프롬프트 하드코딩 제약 + 출력 후처리 검증(candidate_stores 배열과 대조) |
| corridor_id 누락/불일치 | 매장이 corridor에 미소속되거나 응답에 corridor_id 누락 | Pydantic 모델에서 corridor_id 필수 필드로 강제, DB 제약조건(FK/체크) 병행 |
| 랭킹 재현성 | 스코어링 로직에 비결정론적 요소(예: 난수, 외부 API 실시간 값) 혼입 | `services/scoring.py`를 순수 함수로 설계하고 pytest로 동일 입력 → 동일 출력 회귀 테스트 |
| 응답 지연 | LLM 호출 지연으로 3초 목표 미달 | 스코어링(코드)과 LLM 호출(사유 생성) 단계 분리, 필요 시 캐싱 적용 |

## 5. 참조 문서

- `refs/bakeroute_phase_01.md`: 시스템 프롬프트 원문, 4단계 추론 체인, I/O JSON 스키마, 구현 노트
- `.moai/project/structure.md` §3.1, §4.1~4.4: 하드 아키텍처 제약(corridor_id, 할루시네이션 방지, 설명 가능성)
- `.moai/project/tech.md` §2.2, §8: 백엔드 라이브러리 버전, 기술적 제약사항
