# BakeRoute Pohang — Architecture & Structure (structure.md)

> 근거 문서: `refs/BakeRoute Agent Orchestration overview.md`, `refs/bakeroute_phase_01~03.md`, `refs/BakeRoute master-blueprint.md`
> 작성일: 2026-07-08 · 언어: 한국어(ko)

---

## 1. 전체 아키텍처 개요

**패턴: 모듈형 모놀리스 (Modular Monolith)**

여행객용 동선 API와 소상공인용 AX API를 하나의 FastAPI 앱 내 별도 라우터 모듈로 분리하고, 데이터베이스는 Supabase(PostgreSQL + PostGIS) 단일 인스턴스를 공유한다. 초기 단계(Phase 0~2)에서는 마이크로서비스로 분리할 만큼 트래픽/조직 규모가 크지 않으므로, 배포·운영 복잡도를 낮추면서도 도메인 경계는 코드 레벨(라우터/서비스 레이어)에서 명확히 유지하는 모듈형 모놀리스를 채택한다.

```
[Next.js Frontend (Vercel)]
        │  REST (JSON)
        ▼
[FastAPI Backend (Railway)]
  ├── routers/routes/      ─── 여행객 동선 API (Phase 1)
  ├── routers/localize/    ─── 다국어 카피 API (Phase 1)
  ├── routers/merchant/    ─── 소상공인 AX API (Phase 2)
  └── services/            ─── 스코어링, LLM 오케스트레이션, 승인 게이트
        │
        ▼
[Supabase: PostgreSQL + PostGIS]  ←→  [OpenAI API]
        │
        ▼
[Redis + Celery/Dramatiq]  (콘텐츠 생성 비동기 작업, Phase 2 이후)
```

선택 이유 및 제약:
- 팀 규모: 1인/소규모(Personal 모드) — 서비스 분리·운영 오버헤드를 감당할 인력 부재
- 데이터 일관성: 동선 추천(여행객)과 매장 콘텐츠(소상공인)가 동일한 `store`/`corridor` 테이블을 참조하므로, 단일 DB 인스턴스 공유가 정합성 유지에 유리
- 향후 확장: API-first 설계로 라우터 모듈 단위 분리가 용이해, 트래픽 증가 시 서비스별 독립 배포로 전환 가능 (Phase 3~4 스트레치)

## 2. 디렉토리 구조 (제안)

```
bakeroute-pohang/
├── apps/
│   ├── web/                        # Next.js(React) + TypeScript 프론트엔드
│   │   ├── app/
│   │   │   ├── (traveler)/         # 여행객용 라우트: 동선 탐색, 지도, 언어탭
│   │   │   └── (merchant)/         # 소상공인 대시보드: 승인 큐, 콘텐츠 생성 폼
│   │   ├── components/
│   │   │   ├── RouteCard.tsx
│   │   │   ├── LanguageTabs.tsx
│   │   │   └── ApprovalQueue.tsx
│   │   └── lib/                    # React Query 훅, API 클라이언트
│   └── api/                        # FastAPI(Python) 백엔드
│       ├── routers/
│       │   ├── routes.py           # /api/routes/recommend (Phase 1 - phase_01 에이전트)
│       │   ├── localize.py         # /api/routes/localize (Phase 1 - phase_02 에이전트)
│       │   └── merchant.py         # /api/merchant/generate-content, /approve (Phase 2 - phase_03 에이전트)
│       ├── services/
│       │   ├── scoring.py          # 결정론적 5요소 가중합 스코어링 (LLM 미사용)
│       │   ├── llm_orchestration.py# OpenAI API 호출, 시스템 프롬프트 조립
│       │   └── approval_gate.py    # approval_status 상태 머신 가드
│       ├── models/                 # Pydantic 스키마 (store, corridor, route, merchant_content)
│       └── workers/                # Celery/Dramatiq 태스크 (Phase 2 이후)
├── supabase/
│   └── migrations/                 # PostGIS 확장, corridor_id 스키마 마이그레이션
└── .github/workflows/              # CI/CD (GitHub Actions)
```

## 3. 핵심 에이전트 모듈 3종 — 책임 및 데이터 흐름

전체 파이프라인은 "관광 스팟 선택 → 동선 추천 → 다국어 카피 → (소상공인 측) 콘텐츠 생성·승인"의 단일 소스 오브 트루스를 유지한다. 각 모듈은 이전 단계 산출물을 컨텍스트로 상속받는다.

### 3.1 동선 추천 에이전트 (Phase 1 / `bakeroute_phase_01.md`)

- **엔드포인트**: `POST /api/routes/recommend`
- **책임**: 관광 스팟 좌표 기준 근접 매장 필터링(PostGIS 반경 검색) → 5요소(근접성/체류시간/카테고리다양성/이동부담/리뷰품질) 결정론적 가중합 스코어링(코드, LLM 비위임) → 상위 N개 매장에 대해 실제 기여 요소만 선택한 자연어 추천 사유 생성(LLM, Temperature 0.2~0.3) → 정합성 검증(DB 미존재 매장 언급 여부, 영업시간 유효성, `corridor_id` 일관성)
- **입력**: `tourist_spot`, `corridor_id`, `time_of_day`, `theme_preference`, `ranked_candidate_stores`(score_breakdown 포함 JSON 배열)
- **출력**: `phase_1_status`, `corridor_id`, `route.recommended_stops[]`(store_id, eta_walk_min, reason, theme_match), `route.route_summary`
- **하드 제약**: candidate_stores 배열 밖 매장/메뉴/영업시간 언급 금지, score_breakdown에 실제 기여하지 않은 요소를 이유로 언급 금지, closed=true 매장 결과 제외 재검증

### 3.2 다국어 동선 카피 에이전트 (Phase 1 / `bakeroute_phase_02.md`)

- **엔드포인트**: `POST /api/routes/localize`
- **책임**: Phase 1 출력(route JSON) 수신 → 테마 태그 정규화 → ko/en/ja 각 언어별 자연스러운 1문단 요약 생성(병렬 처리: `asyncio.gather`) → 15자 내외(영어 8단어 내외) SNS 캡션 파생
- **입력**: `route_json`(Phase 1 출력 그대로), `target_language`(ko/en/ja), `brand_tone`(기본값 warm & inviting)
- **출력**: `phase_2_status`, `language`, `localized_route.summary`, `localized_route.theme_tags`, `localized_route.sns_caption`
- **하드 제약**: route_json에 없는 매장명·거리·이동시간·영업시간 신규 생성 금지, 과장 광고 표현 금지, 언어별 어투 관례 준수(한국어 존댓말/영어 친근한 2인칭/일본어 정중체)
- **모델 파라미터**: Temperature 0.5~0.6 (카피 창작 목적, Phase 1보다 높음)
- **캐싱**: 동일 `corridor_id` + 매장 조합 카피는 Postgres 캐시 테이블 또는 Redis에 저장해 재생성 최소화

### 3.3 소상공인 AX 에이전트 (Phase 2 / `bakeroute_phase_03.md`)

대상 업종은 `business_type`(cafe/bakery/bookstore) 3종이며, "상품(offering)"은 업종에 따라 메뉴(카페·베이커리) 또는 큐레이션 도서 목록(독립서점)을 의미한다.

- **엔드포인트**: `POST /api/merchant/generate-content`, `POST /api/merchant/content/:id/approve`
- **책임**: 매장 사장님 입력(business_type, 상품/원재료 또는 도서 소개, 최근 리뷰) 정합성 확인 → 다국어 상품 설명 생성(카페·베이커리는 재료·맛 특징, 독립서점은 줄거리 요약·추천 이유 중심) → SNS 게시글 초안 3종(짧은 홍보형/시즌 이벤트형/스토리텔링형) 생성 → 리뷰 응대 문안(긍정/부정) 생성 → **모든 산출물 `approval_status: pending_owner_review`로 등록**
- **입력**: `merchant_profile`(store_id, name, business_type, offerings), `brand_tone`, `target_languages`, `recent_reviews`(rating, text, sentiment), `response_policy`(allowed_actions)
- **출력**: `phase_3_status`, `approval_status`, `offering_localization`, `sns_drafts[]`, `review_replies[]`
- **하드 제약**: merchant_profile/recent_reviews에 없는 사실(원산지, 수상 이력, 고객 수, 저자·출판 정보 등) 임의 생성 금지, 법적/금전적 약속은 response_policy 범위 초과 금지, 산출물은 게시·발송 완료로 표기 금지
- **모델 파라미터**: 상품 설명 번역(Step 1) Temperature 0.3, SNS 초안(Step 2) Temperature 0.6~0.7, 리뷰 응대(Step 3) Temperature 0.3~0.4

## 4. 데이터 스키마 원칙

### 4.1 `corridor_id`를 최상위 키로 고정 [HARD 아키텍처 제약]

Phase 0에서 정의한 3개 관광 회랑을 데이터 스키마의 `corridor_id`로 못박아, 이후 모든 추천/카피/승인 로직이 이 축을 기준으로 묶이도록 한다.

- `CORRIDOR_01_SPACEWALK_YEONGILDAE` — 스페이스워크 → 영일대
- `CORRIDOR_02_HOMIGOT_GURYONGPO` — 호미곶 → 구룡포
- `CORRIDOR_03_JUKDO_CLUSTER` — 죽도시장 → 인근 클러스터

**WHY**: 회랑 정보 없이 매장 단위로만 추천하면 "동선"이라는 핵심 가치 제안이 흐려진다.
**IMPACT**: `store` 테이블은 반드시 하나 이상의 `corridor_id`에 소속되어야 하며, 추천/카피/소상공인 콘텐츠 모든 API 응답에 `corridor_id`가 일관되게 포함되어야 한다.

### 4.2 `approval_status` 승인 게이트를 백엔드 상태 머신으로 강제 [HARD 아키텍처 제약]

소상공인 대상 생성물(다국어 메뉴, SNS 초안, 리뷰 응대)은 반드시 `pending_owner_review` 상태로 생성되며, 사장님 승인 API(`/api/merchant/content/:id/approve`) 호출 전에는 외부 노출(SNS 게시, 고객 응대 발송)을 트리거하는 로직 자체가 차단되어야 한다.

**WHY**: 프롬프트에 "검토 후 사용하세요"라고만 적어두는 것은 실무에서 지켜지지 않는다. 프론트엔드 UI 숨김만으로는 게이트를 대체할 수 없다(직접 API 호출로 우회 가능).
**IMPACT**: 외부 발행(SNS 게시 API, 알림톡/이메일 발송 API 등) 호출부는 반드시 미들웨어/가드에서 `approval_status == approved` 여부를 확인해야 하며, 이 검증은 `services/approval_gate.py`와 같은 별도 서비스 레이어에 위치해 프론트엔드와 무관하게 항상 실행되어야 한다.

상태 전이: `pending_owner_review` → (사장님 승인) → `approved` → (외부 발행 트리거 허용) / `pending_owner_review` → (반려) → `rejected`

### 4.3 할루시네이션 방지 구조 [HARD 아키텍처 제약]

큐레이션 DB(초기 30~50개 매장)에 없는 매장·메뉴·영업시간을 모델이 지어내지 않도록, 추천·카피·소상공인 콘텐츠 생성 3개 모듈 모두 다음을 준수한다.

- 반드시 DB 조회 결과(`candidate_stores`, `merchant_profile`, `recent_reviews` 등)를 컨텍스트로 주입
- "제공된 데이터 외 매장/사실 언급 금지"를 시스템 프롬프트 제약으로 하드코딩 (3개 모듈 시스템 프롬프트 전체에 공통 적용됨 — `bakeroute_phase_01~03.md` CONSTRAINTS 섹션 참조)
- Phase 1의 랭킹 계산 자체는 결정론적 코드로 수행하고 LLM에는 사유 생성만 위임하여 재현성과 응답 속도 확보

### 4.4 설명 가능성(Explainability) 필수화

동선 추천 결과에는 근접성·예상 체류시간·카테고리 다양성·이동 부담·리뷰 품질 5개 요소 중 실제로 순위에 기여한 요소만 선택해 자연어로 노출한다. 이는 Phase 1 에이전트의 `score_breakdown` 필드와 직결되며, 프론트엔드 `<RouteCard>`의 "추천 이유" 배지로 시각화된다.

## 5. 외부 시스템 연동

| 연동 대상 | 용도 | 프로토콜/방식 | 실패 시 대응 |
| --- | --- | --- | --- |
| OpenAI API | 추천 사유 생성, 다국어 카피, 소상공인 콘텐츠 생성 (3개 에이전트 공통) | REST (Chat Completions/Responses API) | 재시도 + 캐시된 이전 결과 폴백 |
| Kakao Map API / Mapbox Directions API | 도보/차량 이동시간(`eta_walk_min`) 계산 — 반드시 서버사이드 호출(API 키 노출 방지) | REST | 이동시간 캐시 값 사용, UI에 "예상치" 표기 |
| Supabase (PostgreSQL + PostGIS) | 매장/위치 매칭, 반경 검색, 경로 생성 | PostgreSQL 프로토콜 / Supabase Client | 커넥션 풀링, 재연결 |
| Redis + Celery/Dramatiq | 콘텐츠 생성 비동기 작업, 수요 예측 배치 (Phase 2 이후) | 메시지 큐 | 작업 재큐잉, dead-letter queue |
| Sentry | 에러 추적 | SDK | - |
| 카카오 알림톡 API / 이메일 | 소상공인 승인 요청 알림 발송 | REST | 재발송 큐 |

## 6. 데이터 흐름 (End-to-End)

```
1. 여행객이 관광 스팟 선택
   → PostGIS 반경 검색(candidate_stores) → 결정론적 스코어링(score_breakdown)
   → [동선 추천 에이전트] 추천 사유 생성 → route JSON (corridor_id 포함)

2. route JSON을 즉시 상속
   → [다국어 카피 에이전트] ko/en/ja 병렬 생성 → localized_route (언어별 summary/tags/caption)
   → React Query 캐싱 → <RouteCard> + <LanguageTabs> 렌더링

3. (별도 흐름) 소상공인(카페·베이커리·독립서점) 사장님이 대시보드에서 매장 정보 입력
   → [소상공인 AX 에이전트] 상품 설명(메뉴 또는 큐레이션 도서)/SNS/리뷰응대 초안 생성
   → approval_status = pending_owner_review로 DB 저장
   → 카카오 알림톡/이메일로 승인 요청 발송
   → 사장님이 <ApprovalQueue>에서 승인 → approval_status = approved
   → (승인 후에만) 외부 발행 로직 실행 가능
```

## 7. 비기능 요구사항 (NFR)

| 항목 | 목표 | 비고 |
| --- | --- | --- |
| 정확성(Geospatial accuracy) | 위치 정보 정확성 최우선 | PostGIS 검증 로직 |
| 설명 가능성 | 모든 추천에 근거 문장 포함 | 4.4 참조 |
| 응답 속도 | 동선 추천 API 응답 3초 이내 (스코어링은 코드, LLM은 사유 생성만) | 랭킹 로직 LLM 미위임 |
| 가용성 | 초기 관리형 서비스(Vercel/Railway/Supabase) 중심 lean 운영 | Phase 0~2 |
| 보안 | approval_status 게이트 우회 불가 (백엔드 강제) | 4.2 참조 |

## 8. 아키텍처 결정 배경 및 제약

- **왜 마이크로서비스가 아닌 모듈형 모놀리스인가**: Personal 모드(1인/소규모 팀), MVP 검증 단계에서는 배포·운영 오버헤드를 최소화하는 것이 우선. API-first 설계(라우터 모듈 분리)로 향후 서비스 분리 여지는 남겨둠.
- **왜 랭킹을 LLM에 위임하지 않는가**: 재현성(동일 입력 → 동일 순위)과 응답 속도, 비용 예측 가능성 확보. LLM은 "이미 결정된 순위에 대한 설명 생성"에만 사용.
- **왜 human-in-the-loop을 UI가 아닌 백엔드에 강제하는가**: 직접 API 호출로 프론트엔드 검증을 우회할 수 있으므로, 유일한 신뢰 가능한 방어선은 서비스 레이어의 상태 머신 가드.
- **Phase 3~4 제외 이유**: 본 문서 세트는 MVP(Phase 0~2) 상세 설계에 집중하며, 추천 자동화/개인화(Phase 3)와 도시 단위 확장(Phase 4)은 검증된 MVP 데이터가 축적된 이후 별도 SPEC으로 설계한다.

---

## HISTORY

- 2026-07-08: 최초 작성 (fresh_install, refs/ 5개 문서 기반)
- 2026-07-08: 소상공인 AX 대상 업종을 카페·베이커리에서 카페·베이커리·독립서점으로 확장. `merchant_profile.menu` → `merchant_profile.offerings` + `business_type` 필드로 스키마 일반화, `menu_localization` 출력 필드 → `offering_localization`으로 변경
