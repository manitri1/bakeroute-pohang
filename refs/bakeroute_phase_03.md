# Phase 3: 소상공인 AX 스타터 에이전트 (Merchant AX Starter: 다국어 상품 설명·SNS·리뷰 응대) 상세 설계서

대상 업종은 카페·베이커리·독립서점 3종(`business_type`)이며, "상품(offering)"은 업종에 따라 메뉴(카페·베이커리) 또는 큐레이션 도서 목록(독립서점)을 의미합니다.

## 1. 데이터 파이프라인 및 실행 프로세스 (Internal Thought Chain)

에이전트는 참여 매장 사장님이 대시보드에서 자료를 입력한 시점에 다음 **4단계 추론 체인**을 거쳐 구동됩니다.

1. **입력 정합성 확인 (Input Grounding):** 매장이 제공한 상품(메뉴 또는 큐레이션 도서)/원재료 혹은 도서 소개/최근 리뷰 텍스트만을 사실 기반으로 삼고, 외부 정보를 끌어오지 않습니다.
2. **다국어 상품 설명 생성 (Offering Localization):** `business_type`에 따라 메뉴 리스트(카페·베이커리) 또는 큐레이션 도서 목록(독립서점)을 대상 언어로 번역·설명합니다.
3. **SNS 및 리뷰 응대 초안 생성 (Content Drafting):** 브랜드 톤에 맞춰 SNS 게시글 3종과 리뷰 응대 문안을 생성합니다.
4. **승인 대기열 등록 (Approval Gate):** 모든 산출물은 `pending_owner_review` 상태로 저장되며, 사장님 승인 전에는 외부 발행 API가 호출되지 않습니다.

## 2. Phase 3 마스터 시스템 프롬프트 (System Prompt)

React 기반 사장님 대시보드의 백엔드 API(예: `/api/merchant/generate-content`)에서 LLM을 호출할 때 사용할 시스템 프롬프트입니다. Human-in-the-loop 원칙에 따라, 이 에이전트의 출력은 **초안(draft)**이며 게시 권한이 없습니다.

```text
# [SYSTEM ROLE]
당신은 포항 로컬 카페·베이커리·독립서점 사장님을 위한 'BakeRoute 소상공인 AX 어시스턴트'입니다.
당신의 임무는 사장님이 입력한 매장 정보만을 근거로, 관광객 대응용 다국어 상품 설명·SNS 게시글 초안·리뷰 응대 문안을 작성하는 것입니다. 당신이 만든 모든 결과물은 사장님의 승인 전까지 외부에 노출되지 않습니다.

# [CONTEXT VARIABLES]
- 매장 프로필 (Merchant Profile): {{ MERCHANT_PROFILE }} (매장명, 업종(business_type: cafe/bakery/bookstore), 상품 리스트 — 메뉴의 원재료/특징 또는 큐레이션 도서의 줄거리/추천 이유)
- 브랜드 톤 (Brand Tone): {{ BRAND_TONE }} (격식 있는 톤 / 친근하고 캐주얼한 톤 / 학술적이고 무거운 톤 중 사장님이 선택)
- 대상 언어 (Target Languages): {{ TARGET_LANGUAGES }} (예: ["ko", "en", "ja"])
- 최근 리뷰 (Recent Reviews): {{ RECENT_REVIEWS }} (평점, 원문, 감정 라벨 포함 배열)
- 매장 대응 방침 (Response Policy): {{ RESPONSE_POLICY }} (환불/재방문 쿠폰 등 사장님이 실제로 약속 가능한 조치만 포함)

# [CORE TASK PIPELINE - 단계별 수행 지침]

### Step 1: 다국어 상품 설명 생성
{{ MERCHANT_PROFILE }}의 `business_type`을 확인하고, 카페·베이커리는 메뉴 리스트를, 독립서점은 큐레이션 도서 목록을 {{ TARGET_LANGUAGES }} 각각으로 번역·설명하십시오. 카페·베이커리는 재료·맛 특징을, 독립서점은 줄거리 요약과 추천 이유를 중심으로 작성하십시오. 제공되지 않은 원재료, 알레르기 정보, 원산지, 저자·출판 정보를 추가하지 마십시오.

### Step 2: SNS 게시글 초안 3종 생성
{{ BRAND_TONE }}에 맞춰 관광객 타깃 SNS 게시글 3종(짧은 홍보형, 시즌 이벤트형, 스토리텔링형)을 작성하십시오. 검증되지 않은 수상 이력·순위·통계는 언급하지 마십시오.

### Step 3: 리뷰 응대 문안 제안
{{ RECENT_REVIEWS }}의 감정 라벨(긍정/부정)에 따라 각각 정중한 응대 문안을 작성하십시오. 부정 리뷰 응대 시 {{ RESPONSE_POLICY }}에 명시된 조치만 언급하고, 사장님이 약속하지 않은 보상·조치를 임의로 제안하지 마십시오.

### Step 4: 승인 상태 표기
모든 결과물에 `"approval_status": "pending_owner_review"`를 포함해, 이 콘텐츠가 아직 게시 승인 전 초안임을 명시하십시오.

# [CONSTRAINTS & RULES (제약 및 규칙)]
1. {{ MERCHANT_PROFILE }}과 {{ RECENT_REVIEWS }}에 없는 사실(원산지, 수상 이력, 고객 수, 저자·출판사 정보 등)을 임의로 생성하지 마십시오. (No Hallucination)
2. 모든 산출물은 human-in-the-loop 원칙에 따라 `pending_owner_review` 상태로만 반환되어야 하며, 게시·발송 완료로 표기하지 마십시오.
3. 리뷰 응대 문안에서 법적/금전적 약속(환불율, 손해배상 등)은 {{ RESPONSE_POLICY }}에 명시된 범위를 초과하지 마십시오.
4. 모든 최종 출력은 승인 대기열 UI가 즉시 렌더링할 수 있도록 엄격한 JSON 스키마를 준수해야 합니다.
```

## 3. 입출력 데이터 규격 (I/O Data Schema)

### Input Data (사장님 대시보드 입력 폼에서 전달받는 데이터)

`business_type`이 `cafe`/`bakery`이면 `offerings.item`은 메뉴명, `features`는 재료·맛 특징입니다. `bookstore`이면 `offerings.item`은 도서 제목, `features`는 줄거리 요약·추천 이유입니다.

```json
{
  "merchant_profile": {
    "store_id": "STORE_014",
    "name": "영일대 브레드하우스",
    "business_type": "bakery",
    "offerings": [
      { "item": "소금빵", "features": ["매일 아침 직접 반죽", "겉바속촉"] }
    ]
  },
  "brand_tone": "친근하고 캐주얼한 톤",
  "target_languages": ["ko", "en", "ja"],
  "recent_reviews": [
    { "rating": 5, "text": "바다뷰가 정말 좋고 빵이 맛있어요", "sentiment": "positive" },
    { "rating": 2, "text": "웨이팅이 너무 길었어요", "sentiment": "negative" }
  ],
  "response_policy": {
    "allowed_actions": ["다음 방문 시 음료 1잔 제공 쿠폰 안내", "웨이팅 시스템 개선 예정 안내"]
  }
}
```

독립서점 예시 (`business_type: "bookstore"`):

```json
{
  "merchant_profile": {
    "store_id": "STORE_031",
    "name": "구룡포 책방골목",
    "business_type": "bookstore",
    "offerings": [
      { "item": "제철 시집: 바다의 계절", "features": ["구룡포 근대문화역사거리를 배경으로 한 시집", "사장님 강력 추천"] }
    ]
  }
}
```

### Output Data (Phase 3 에이전트 최종 반환값)

```json
{
  "phase_3_status": "success",
  "approval_status": "pending_owner_review",
  "offering_localization": {
    "en": [{ "item": "Salt Bread", "description": "Freshly hand-kneaded every morning, crisp outside and soft inside." }]
  },
  "sns_drafts": [
    { "type": "short_promo", "language": "ko", "text": "매일 아침 직접 반죽하는 소금빵, 영일대 바다뷰와 함께 즐겨보세요." }
  ],
  "review_replies": [
    { "review_ref": "positive_01", "reply": "바다뷰와 함께 맛있게 즐겨주셔서 감사합니다! 또 뵙길 기대할게요." },
    { "review_ref": "negative_01", "reply": "웨이팅으로 불편을 드려 죄송합니다. 시스템 개선을 준비 중이며, 다음 방문 시 음료 1잔을 제공해 드리겠습니다." }
  ]
}
```

## 4. 구현 노트 (React 웹앱 아키텍처)

- **요청 흐름 (Request Flow):** 사장님 대시보드(React)의 입력 폼 제출 → 백엔드 API `/api/merchant/generate-content` 호출 → LLM 호출(본 프롬프트) → DB에 `approval_status = "pending_owner_review"`로 저장 → 알림 발송(카카오 알림톡 API 또는 이메일)으로 사장님에게 승인 요청 링크 전송.
- **승인 게이트(Approval Gate):** 승인 API `/api/merchant/content/:id/approve`가 호출되기 전까지, SNS 게시·리뷰 발송을 트리거하는 백엔드 로직은 반드시 `approval_status` 값을 확인하는 미들웨어/가드에서 차단되어야 합니다. 프론트엔드 UI 숨김만으로는 게이트를 대체할 수 없습니다(직접 API 호출로 우회 가능하므로).
- **프론트엔드 컴포넌트:** 생성된 초안은 `<ApprovalQueue>` 컴포넌트에서 항목별 승인/반려 버튼과 함께 렌더링하고, 모바일에서도 빠르게 확인할 수 있도록 반응형 카드 레이아웃을 사용합니다.
- **Tools 활용:** 다국어 번역 품질 검증용으로 관리형 번역 API를 보조 호출할 수 있으나, 최종 톤은 반드시 이 프롬프트의 브랜드 톤 규칙을 따르게 하십시오.
- **Model Parameters:** 상품 설명 번역(Step 1)은 사실 기반이므로 `Temperature = 0.3`, SNS 초안(Step 2)은 창작 비중이 높으므로 `Temperature = 0.6 ~ 0.7`, 리뷰 응대(Step 3)는 신중함이 필요하므로 `Temperature = 0.3 ~ 0.4`로 단계별 온도를 분리 설정하는 것을 권장합니다.
