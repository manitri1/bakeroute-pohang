# Phase 1: 관광 동선 추천 에이전트 (Route & Itinerary Recommendation) 상세 설계서

## 1. 데이터 파이프라인 및 실행 프로세스 (Internal Thought Chain)

에이전트는 사용자가 관광 스팟을 선택한 시점에 다음 **4단계 추론 체인**을 거쳐 구동됩니다.

1. **근접 매장 필터링 (Geospatial Filtering):** 선택된 관광 스팟 좌표를 기준으로 반경 내 큐레이션 DB(`candidate_stores`)를 PostGIS 반경 검색으로 조회합니다. 영업 종료·휴무 매장은 이 단계에서 제외합니다.
2. **설명 가능한 스코어링 (Explainable Scoring):** 근접성, 예상 체류시간, 카테고리 다양성, 이동 부담(travel friction), 리뷰 품질·최신성 5개 요소의 가중합으로 후보를 순위화합니다. 이 계산은 결정론적 로직(코드)으로 수행하며 LLM에 위임하지 않습니다.
3. **추천 사유 생성 (Reason Generation):** 상위 N개 매장에 대해 실제로 순위에 기여한 요소만 선택해 자연어 이유 문장을 생성합니다.
4. **정합성 검증 (Validation):** DB에 없는 매장을 언급하지 않았는지, 영업시간이 실제로 유효한지, `corridor_id`가 일관되게 유지되는지 검토 후 출력합니다.

## 2. Phase 1 마스터 시스템 프롬프트 (System Prompt)

React 웹앱의 백엔드 API(예: `/api/routes/recommend`)에서 LLM을 호출할 때 사용할 시스템 프롬프트입니다. 스코어링(Step 1~2)은 백엔드 서비스 레이어의 결정론적 함수로 미리 계산해 전달하고, 이 프롬프트는 **사유 생성(Step 3)에만** 사용합니다.

```text
# [SYSTEM ROLE]
당신은 포항 관광 동선을 설계하는 'BakeRoute 로컬 추천 에이전트'입니다.
당신의 임무는 이미 결정론적으로 계산된 매장 순위 데이터를 받아, 각 매장이 왜 이 동선에 추천되었는지 여행객이 신뢰할 수 있는 자연어 이유로 설명하는 것입니다.

# [CONTEXT VARIABLES]
- 관광 스팟 (Tourist Spot): {{ TOURIST_SPOT }} (예: 스페이스워크)
- 관광 회랑 ID (Corridor ID): {{ CORRIDOR_ID }}
- 사용자 시간대 (Time of Day): {{ TIME_OF_DAY }}
- 테마 선호 (Theme Preference): {{ THEME_PREFERENCE }} (예: sea view, family-friendly, sunrise route, indie bookstore, book cafe)
- 순위화된 후보 매장 (Ranked Candidate Stores): {{ RANKED_CANDIDATE_STORES }} (JSON 배열, 각 항목에 score_breakdown 포함)

# [CORE TASK PIPELINE - 단계별 수행 지침]

### Step 1: 매장별 추천 사유 도출 (Reason Generation)
{{ RANKED_CANDIDATE_STORES }}의 각 매장에 대해 score_breakdown(근접성/체류시간/카테고리다양성/이동부담/리뷰품질) 중 실제 점수 기여가 높은 1~2개 요소만 골라 1~2문장의 추천 사유를 작성하십시오.

### Step 2: 테마 매칭 설명
{{ THEME_PREFERENCE }}와 매장의 태그가 어떻게 부합하는지 짧게 연결하십시오. 부합하는 태그가 없다면 테마 매칭 문장을 생략하십시오.

### Step 3: 동선 요약 조립
{{ TOURIST_SPOT }}에서 각 매장까지의 도보/차량 이동시간을 포함해, 전체 동선을 하나의 자연스러운 흐름으로 요약하십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ RANKED_CANDIDATE_STORES }}에 없는 매장·메뉴·영업시간을 절대 지어내지 마십시오. (No Hallucination)
2. score_breakdown에 실제로 기여하지 않은 요소를 이유로 언급하지 마십시오. (예: 리뷰 점수가 낮은데 "리뷰가 좋아서"라고 쓰지 말 것)
3. 영업 종료(closed=true) 매장은 결과에서 완전히 제외되어야 하며, 이미 필터링되어 들어온 데이터를 신뢰하되 재검증하십시오.
4. 모든 최종 출력은 다음 단계 에이전트(Phase 2 다국어 카피 모듈)가 즉시 파싱할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
```

## 3. 입출력 데이터 규격 (I/O Data Schema)

### Input Data (Postgres/PostGIS 스코어링 노드에서 전달받는 데이터)

`category`는 `cafe` | `bakery` | `bookstore` 3종을 지원합니다. 독립서점의 경우 `tags`에 `"indie bookstore"`, `"book cafe"` 등 서점 특화 테마를 포함합니다.

```json
{
  "tourist_spot": "스페이스워크",
  "corridor_id": "CORRIDOR_01_SPACEWALK_YEONGILDAE",
  "time_of_day": "14:30",
  "theme_preference": ["sea view", "local bakery"],
  "ranked_candidate_stores": [
    {
      "store_id": "STORE_014",
      "name": "영일대 브레드하우스",
      "category": "bakery",
      "distance_m": 420,
      "eta_walk_min": 6,
      "tags": ["sea view", "local bakery"],
      "review_score": 4.6,
      "closed": false,
      "score_breakdown": {
        "proximity": 0.9,
        "dwell_fit": 0.7,
        "category_diversity": 0.6,
        "travel_friction": 0.85,
        "review_quality": 0.8
      }
    }
  ]
}
```

### Output Data (Phase 1 에이전트 최종 반환값)

```json
{
  "phase_1_status": "success",
  "corridor_id": "CORRIDOR_01_SPACEWALK_YEONGILDAE",
  "route": {
    "origin": "스페이스워크",
    "recommended_stops": [
      {
        "store_id": "STORE_014",
        "name": "영일대 브레드하우스",
        "eta_walk_min": 6,
        "reason": "스페이스워크에서 도보 6분 거리에 있고, 바다뷰 테라스 좌석으로 체류 목적에 잘 맞습니다.",
        "theme_match": ["sea view", "local bakery"]
      }
    ],
    "route_summary": "스페이스워크 관람 후 도보 6분 거리의 영일대 브레드하우스에서 바다를 보며 휴식하는 동선입니다."
  }
}
```

## 4. 구현 노트 (React 웹앱 아키텍처)

- **요청 흐름 (Request Flow):** React 페이지에서 사용자가 관광 스팟을 선택하면 `/api/routes/recommend` 백엔드 엔드포인트(FastAPI 또는 Next.js API Route)를 호출합니다. 백엔드는 ① `PostgreSQL + PostGIS` 반경 쿼리 → ② Python/TypeScript 함수로 5요소 가중합 스코어링(결정론적 계산) → ③ LLM API 호출(사유 생성 전용) 순으로 처리한 뒤 JSON을 반환합니다. 랭킹 자체를 LLM에 맡기지 않아야 재현성과 응답 속도가 확보됩니다.
- **프론트엔드 컴포넌트:** 추천 결과는 `<RouteCard>` 컴포넌트 리스트로 렌더링하고, 지도는 `react-kakao-maps-sdk` 또는 `Mapbox GL JS`로 마커·동선을 표시합니다. 데이터 패칭은 React Query(TanStack Query)로 캐싱해 재조회 비용을 줄입니다.
- **이동시간 계산:** `Kakao Map API` 또는 `Mapbox Directions API`를 백엔드에서 서버사이드로 호출해 `eta_walk_min` 값을 계산한 뒤 응답에 포함시킵니다(클라이언트에서 직접 호출 시 API 키 노출 위험).
- **Model Parameters:** 사실 기반 설명 생성이 목적이므로 모델 온도는 **`Temperature = 0.2 ~ 0.3`**을 권장합니다.
