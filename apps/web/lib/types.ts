/**
 * TypeScript types mirroring apps/api Pydantic models 1:1.
 *
 * Source of truth (DO NOT diverge without updating both sides):
 * - apps/api/models/store.py    -> Corridor, Category
 * - apps/api/models/route.py    -> RouteRecommendationRequest/Response, RouteDetail, RecommendedStop
 * - apps/api/models/localize.py -> LocalizeRequest/Response, LocalizedRouteCopy, TargetLanguage
 * - apps/api/models/merchant.py -> MerchantContentRequest/Response, MerchantContentRecord, ApprovalStatus
 *
 * @SPEC:WEB-001-R1 @SPEC:WEB-001-R2 @SPEC:WEB-001-R3 @SPEC:WEB-001-R4
 * @SPEC:WEB-002-R1 @SPEC:WEB-002-R2 @SPEC:WEB-002-R3 @SPEC:WEB-002-R4 @SPEC:WEB-002-R5
 */

// --- models/store.py ---------------------------------------------------

/** The three fixed tourist corridors defined for Pohang. */
export type Corridor =
  | "CORRIDOR_01_SPACEWALK_YEONGILDAE"
  | "CORRIDOR_02_HOMIGOT_GURYONGPO"
  | "CORRIDOR_03_JUKDO_CLUSTER";

/** Supported business categories for Phase 1 curated stores. */
export type Category = "cafe" | "bakery" | "bookstore";

// --- models/route.py -----------------------------------------------------

/** A curated store as returned by the PostGIS radius search (candidate_stores). */
export interface Store {
  store_id: string;
  name: string;
  category: Category;
  distance_m: number;
  eta_walk_min: number;
  tags: string[];
  review_score: number;
  lat: number;
  lon: number;
  closed: boolean;
  corridor_ids: Corridor[];
  review_count?: number;
  hours?: string;
  parking_available?: boolean;
  verified: boolean;
  last_verified_at?: string;
  image_url?: string;
}

/** Client-facing request body for POST /api/routes/recommend. */
export interface RouteRecommendationRequest {
  tourist_spot: string;
  corridor_id: Corridor;
  /** HH:MM, 24h format. */
  time_of_day: string;
  theme_preference?: string[];
  spot_lat: number;
  spot_lon: number;
  radius_m?: number;
  preferred_store_ids?: string[];
}

/** Response for GET /api/routes/stores -- corridor store browse list. */
export interface StoreListResponse {
  corridor_id: string;
  stores: Store[];
}

/** Top-level status of the Phase 1 route recommendation response. */
export type PhaseOneStatus = "success" | "error";

/** A single recommended stop within the assembled route. */
export interface RecommendedStop {
  store_id: string;
  name: string;
  eta_walk_min: number;
  reason: string;
  theme_match: string[];
  category: Category;
  review_score: number;
  lat: number;
  lon: number;
  review_count?: number;
  hours?: string;
  parking_available?: boolean;
  verified: boolean;
  last_verified_at?: string;
  image_url?: string;
}

/** The assembled route: origin, ordered stops, and a natural-language summary. */
export interface RouteDetail {
  origin: string;
  recommended_stops: RecommendedStop[];
  route_summary: string;
}

/** Final response returned by POST /api/routes/recommend. */
export interface RouteRecommendationResponse {
  phase_1_status: PhaseOneStatus;
  corridor_id: string;
  route: RouteDetail;
}

// --- models/localize.py ---------------------------------------------------

/** The three languages supported by the localization pipeline. */
export type TargetLanguage = "ko" | "en" | "ja";

/** Client-facing request body for POST /api/routes/localize. */
export interface LocalizeRequest {
  route_json: RouteDetail;
  target_languages?: TargetLanguage[];
  brand_tone?: string;
}

/** Per-language status of a single localized route copy result. */
export type PhaseTwoStatus = "success" | "error";

/** A single language's localized route copy. */
export interface LocalizedRouteCopy {
  language: TargetLanguage;
  summary: string;
  theme_tags: string[];
  sns_caption: string;
  status: PhaseTwoStatus;
}

/** Final response returned by POST /api/routes/localize. */
export interface LocalizeResponse {
  phase_2_status: PhaseTwoStatus;
  results: LocalizedRouteCopy[];
}

// --- models/merchant.py ---------------------------------------------------

/**
 * A single menu item (cafe/bakery) or curated book (bookstore).
 *
 * @SPEC:WEB-002-R1
 */
export interface Offering {
  item: string;
  features: string[];
}

/** Store-submitted profile driving merchant content generation. */
export interface MerchantProfile {
  store_id: string;
  name: string;
  business_type: Category;
  offerings: Offering[];
}

/** Sentiment label attached to a single recent review. */
export type ReviewSentiment = "positive" | "negative";

/** A single recent customer review submitted by the store owner. */
export interface RecentReview {
  rating: number;
  text: string;
  sentiment: ReviewSentiment;
}

/** Actions the store owner has pre-approved for review replies. */
export interface ResponsePolicy {
  allowed_actions: string[];
}

/**
 * Client-facing request body for POST /api/merchant/generate-content.
 *
 * @SPEC:WEB-002-R1
 */
export interface MerchantContentRequest {
  merchant_profile: MerchantProfile;
  brand_tone: string;
  target_languages?: TargetLanguage[];
  recent_reviews?: RecentReview[];
  response_policy?: ResponsePolicy;
}

/** Top-level status of the Phase 3 merchant content response. */
export type Phase3Status = "success" | "error";

/** A single offering's translated/localized description in one language. */
export interface LocalizedOfferingItem {
  item: string;
  description: string;
}

/** One language's full set of localized offering descriptions. */
export interface OfferingLocalization {
  language: TargetLanguage;
  items: LocalizedOfferingItem[];
  status: Phase3Status;
}

/** The three SNS draft types generated in Step 2. */
export type SnsDraftType = "short_promo" | "seasonal_event" | "storytelling";

/** A single SNS post draft (one of the 3 types). */
export interface SnsDraft {
  type: SnsDraftType;
  language: TargetLanguage;
  text: string;
}

/** A single review-reply draft, keyed to its source review via review_ref. */
export interface ReviewReply {
  review_ref: string;
  reply: string;
}

/**
 * Approval-gate state machine states (SPEC-APPROVAL-GATE-001 G1/G2).
 *
 * @SPEC:WEB-002-R5 — the screen only ever renders one of these three literal
 * values. No "published"/"posted"/"sent" string is ever invented here.
 */
export type ApprovalStatus = "pending_owner_review" | "approved" | "rejected";

/**
 * Final response returned by POST /api/merchant/generate-content.
 *
 * @SPEC:WEB-002-R2
 */
export interface MerchantContentResponse {
  phase_3_status: Phase3Status;
  approval_status: "pending_owner_review";
  offering_localization: OfferingLocalization[];
  sns_drafts: SnsDraft[];
  review_replies: ReviewReply[];
}

/**
 * A stored, stateful merchant-content record (SPEC-APPROVAL-GATE-001 G1/G2).
 * Returned by POST /api/merchant/content/{content_id}/approve|reject.
 *
 * @SPEC:WEB-002-R3 @SPEC:WEB-002-R4
 */
export interface MerchantContentRecord {
  content_id: string;
  store_id: string;
  approval_status: ApprovalStatus;
  offering_localization: OfferingLocalization[];
  sns_drafts: SnsDraft[];
  review_replies: ReviewReply[];
  /** ISO 8601 timestamp string (serialized from Python datetime). */
  created_at: string;
}
