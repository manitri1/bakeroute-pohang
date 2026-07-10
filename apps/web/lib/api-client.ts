/**
 * Thin, relative-path fetch wrapper for the BakeRoute Pohang API.
 *
 * All requests use relative paths (e.g. "/api/routes/recommend") so that
 * Next.js `rewrites()` (see next.config.ts) proxies them to the FastAPI
 * backend (http://localhost:8000) server-to-server, avoiding the need for
 * CORSMiddleware on apps/api (backend stays unmodified, DDD PRESERVE).
 *
 * @SPEC:WEB-001-R2
 */

import type {
  Corridor,
  LocalizeRequest,
  LocalizeResponse,
  MerchantContentRecord,
  MerchantContentRequest,
  MerchantContentResponse,
  RouteRecommendationRequest,
  RouteRecommendationResponse,
  StoreListResponse,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function postJson<TResponse, TRequest>(
  path: string,
  body: TRequest,
): Promise<TResponse> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => response.statusText);
    throw new ApiError(response.status, detail || response.statusText);
  }

  return (await response.json()) as TResponse;
}

/** POST /api/routes/recommend */
export function recommendRoute(
  req: RouteRecommendationRequest,
): Promise<RouteRecommendationResponse> {
  return postJson<RouteRecommendationResponse, RouteRecommendationRequest>(
    "/api/routes/recommend",
    req,
  );
}

/** POST /api/routes/localize */
export function localizeRoute(
  req: LocalizeRequest,
): Promise<LocalizeResponse> {
  return postJson<LocalizeResponse, LocalizeRequest>("/api/routes/localize", req);
}

/**
 * GET /api/routes/stores
 *
 * Unlike `recommendRoute`/`localizeRoute` above, this is a plain GET query
 * (corridor store browse list), so it is kept separate from `postJson`
 * (which always sends a JSON POST body) rather than overloading that
 * helper's signature. Error handling mirrors `postJson`'s convention
 * exactly (status check -> best-effort text detail -> ApiError).
 *
 * @SPEC:WEB-004 (Section B)
 */
export function listCorridorStores(params: {
  corridor_id: Corridor;
  spot_lat: number;
  spot_lon: number;
  radius_m?: number;
}): Promise<StoreListResponse> {
  const qs = new URLSearchParams({
    corridor_id: params.corridor_id,
    spot_lat: String(params.spot_lat),
    spot_lon: String(params.spot_lon),
    ...(params.radius_m ? { radius_m: String(params.radius_m) } : {}),
  });
  return fetch(`/api/routes/stores?${qs}`).then(async (response) => {
    if (!response.ok) {
      const detail = await response.text().catch(() => response.statusText);
      throw new ApiError(response.status, detail || response.statusText);
    }
    return (await response.json()) as StoreListResponse;
  });
}

/**
 * POST /api/merchant/generate-content
 *
 * Unlike `postJson<T>()` above (which returns only the parsed JSON body),
 * this endpoint's `content_id` is delivered exclusively via the
 * `X-Content-Id` response header (never the JSON body) — see
 * apps/api/routers/merchant.py `generate_content()`. This function is kept
 * separate from `postJson` (rather than extending its signature) so that
 * `postJson`'s existing callers (`recommendRoute`/`localizeRoute`) are left
 * untouched (DDD PRESERVE).
 *
 * If the header is missing (defensive case), `contentId` is `null` and the
 * caller is responsible for disabling approve/reject actions (R1).
 *
 * @SPEC:WEB-002-R1
 */
export async function generateMerchantContent(
  req: MerchantContentRequest,
): Promise<{ data: MerchantContentResponse; contentId: string | null }> {
  const response = await fetch("/api/merchant/generate-content", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => response.statusText);
    throw new ApiError(response.status, detail || response.statusText);
  }

  const data = (await response.json()) as MerchantContentResponse;
  const contentId = response.headers.get("X-Content-Id");
  return { data, contentId };
}

/**
 * POST /api/merchant/content/{content_id}/approve
 *
 * @SPEC:WEB-002-R3
 */
export async function approveContent(
  contentId: string,
): Promise<MerchantContentRecord> {
  const response = await fetch(`/api/merchant/content/${contentId}/approve`, {
    method: "POST",
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => response.statusText);
    throw new ApiError(response.status, detail || response.statusText);
  }

  return (await response.json()) as MerchantContentRecord;
}

/**
 * POST /api/merchant/content/{content_id}/reject
 *
 * @SPEC:WEB-002-R4
 */
export async function rejectContent(
  contentId: string,
): Promise<MerchantContentRecord> {
  const response = await fetch(`/api/merchant/content/${contentId}/reject`, {
    method: "POST",
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => response.statusText);
    throw new ApiError(response.status, detail || response.statusText);
  }

  return (await response.json()) as MerchantContentRecord;
}
