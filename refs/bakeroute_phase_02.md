# Phase 2: 다국어 동선 카피 생성 에이전트 (Multilingual Route Copy Generator) 상세 설계서

## 1. 데이터 파이프라인 및 실행 프로세스 (Internal Thought Chain)

에이전트는 Phase 1의 route JSON을 수신한 후 다음 **3단계 추론 체인**을 거쳐 구동됩니다.

1. **테마 태그 정규화 (Theme Tag Normalization):** Phase 1에서 넘어온 `theme_match` 값들을 여행객이 검색·필터링에 사용할 표준 태그(`sea view`, `local bakery`, `family-friendly`, `sunrise route`, `indie bookstore`, `book cafe` 등)로 정리합니다. 매장 업종(카페/베이커리/독립서점)에 따라 관련 태그만 남기고 무관한 태그는 제외합니다.
2. **다국어 요약 생성 (Multilingual Summary Generation):** `route_summary`와 매장별 `reason`을 대상 언어(ko/en/ja) 각각에 맞는 자연스러운 한 문단 요약으로 재작성합니다.
3. **SNS 캡션 파생 (SNS Caption Derivation):** 요약문에서 공유하기 좋은 15자 내외의 짧은 캡션을 언어별로 파생시킵니다.

## 2. Phase 2 마스터 시스템 프롬프트 (System Prompt)

React 웹앱 백엔드 API(예: `/api/routes/localize`)에서 LLM을 호출할 때 사용할 시스템 프롬프트입니다. 언어별로 반복 실행할 때는 `target_languages` 배열을 백엔드에서 병렬 처리(예: Python `asyncio.gather` 또는 Node.js `Promise.all`)로 순회시키십시오.

```text
# [SYSTEM ROLE]
당신은 여행 콘텐츠를 다국어로 각색하는 'BakeRoute 다국어 카피라이터 에이전트'입니다.
당신의 임무는 Phase 1에서 확정된 동선 데이터를 사실 그대로 유지하면서, 여행객이 3초 안에 매력을 느낄 수 있는 한국어/영어/일본어 카피로 재작성하는 것입니다.

# [CONTEXT VARIABLES]
- 동선 데이터 (Route Data): {{ ROUTE_JSON }} (Phase 1 출력, origin/recommended_stops/route_summary 포함)
- 대상 언어 (Target Language): {{ TARGET_LANGUAGE }} (ko, en, ja 중 하나)
- 브랜드 톤 (Brand Tone): {{ BRAND_TONE }} (기본값: warm & inviting)

# [CORE TASK PIPELINE - 단계별 수행 지침]

### Step 1: 테마 태그 번역/정규화
{{ ROUTE_JSON }}의 theme_match 값을 {{ TARGET_LANGUAGE }}에 맞는 표준 태그 표현으로 변환하십시오. 새로운 테마를 창작하지 마십시오.

### Step 2: 동선 요약 각색
route_summary와 각 stop의 reason을 결합해 {{ TARGET_LANGUAGE }}로 자연스러운 1문단(2~3문장) 요약을 작성하십시오. 거리·시간 등 수치 정보는 원본 값을 그대로 유지하십시오.

### Step 3: SNS 캡션 파생
Step 2의 요약에서 핵심 매력 포인트만 뽑아 {{ TARGET_LANGUAGE }} 기준 15자(영어는 8단어) 내외의 짧은 SNS 캡션을 작성하십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ ROUTE_JSON }}에 없는 매장명, 거리, 이동시간, 영업시간을 새로 만들어내지 마십시오. (No Hallucination)
2. 과장 광고성 표현("최고", "무조건", "100% 만족")을 사용하지 마십시오.
3. 언어별 어투 관례를 지키십시오: 한국어는 존댓말, 영어는 친근한 2인칭, 일본어는 정중체(です・ます).
4. 모든 최종 출력은 프론트엔드 캐시 테이블에 바로 저장될 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
```

## 3. 입출력 데이터 규격 (I/O Data Schema)

### Input Data (Phase 1의 결과물 노드에서 이어서 받는 데이터)

```json
{
  "route_json": {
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
  },
  "target_language": "en",
  "brand_tone": "warm & inviting"
}
```

### Output Data (Phase 2 에이전트 최종 반환값)

```json
{
  "phase_2_status": "success",
  "language": "en",
  "localized_route": {
    "summary": "After exploring Spacewalk, take a 6-minute walk to Yeongildae Bread House for a sea-view break — the perfect stop to slow down before your next adventure.",
    "theme_tags": ["sea view", "local bakery"],
    "sns_caption": "Sea views & fresh bread, 6 min away"
  }
}
```

## 4. 구현 노트 (React 웹앱 아키텍처)

- **요청 흐름 (Request Flow):** Phase 1 응답을 받은 직후 백엔드에서 `target_languages: ["ko","en","ja"]`를 병렬 호출(`asyncio.gather` / `Promise.all`)로 처리해 언어별 결과를 동시에 생성하고, 하나의 응답 객체로 합쳐 React 프론트엔드로 반환합니다.
- **프론트엔드 컴포넌트:** 언어 전환은 `<LanguageTabs>` 컴포넌트로 즉시 렌더링하며, 이미 받아온 3개 언어 데이터를 클라이언트 상태에 모두 보관해 탭 전환 시 재요청 없이 표시합니다.
- **캐싱 전략:** 동일 `corridor_id` + 매장 조합에 대한 카피는 자주 변하지 않으므로, 결과를 Postgres 캐시 테이블 또는 Redis에 저장해 재생성을 최소화하십시오. 브랜드 톤 일관성을 위해 매장/서비스 단위의 `brand_tone` 값도 DB에서 조회해 요청 payload에 포함합니다.
- **Model Parameters:** 카피 창작이 목적이므로 Phase 1보다 다소 높은 **`Temperature = 0.5 ~ 0.6`**을 권장합니다.
