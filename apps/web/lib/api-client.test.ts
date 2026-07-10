import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  approveContent,
  generateMerchantContent,
  listCorridorStores,
  rejectContent,
} from "./api-client";
import type {
  MerchantContentRecord,
  MerchantContentRequest,
  MerchantContentResponse,
  StoreListResponse,
} from "./types";

const request: MerchantContentRequest = {
  merchant_profile: {
    store_id: "store-001",
    name: "영일대 베이커리",
    business_type: "bakery",
    offerings: [{ item: "소금빵", features: ["겉바속촉"] }],
  },
  brand_tone: "따뜻하고 친근한",
  target_languages: ["ko"],
};

const response: MerchantContentResponse = {
  phase_3_status: "success",
  approval_status: "pending_owner_review",
  offering_localization: [],
  sns_drafts: [],
  review_replies: [],
};

describe("generateMerchantContent", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // @SPEC:WEB-002-R1 -- normal case: X-Content-Id header is captured.
  it("extracts content_id from the X-Content-Id response header", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(response), {
        status: 200,
        headers: { "X-Content-Id": "content_123" },
      }),
    );

    const result = await generateMerchantContent(request);

    expect(result.contentId).toBe("content_123");
    expect(result.data).toEqual(response);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/merchant/generate-content",
      expect.objectContaining({ method: "POST" }),
    );
  });

  // @SPEC:WEB-002-R1 -- exception case (acceptance.md Scenario 3): missing
  // header must not throw; contentId resolves to null so the caller can
  // disable approve/reject.
  it("resolves contentId to null when the X-Content-Id header is missing", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(response), { status: 200 }),
    );

    const result = await generateMerchantContent(request);

    expect(result.contentId).toBeNull();
    expect(result.data).toEqual(response);
  });

  it("throws ApiError when the response is not ok", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("bad request", { status: 400 }),
    );

    await expect(generateMerchantContent(request)).rejects.toThrow();
  });
});

describe("approveContent / rejectContent", () => {
  const record: MerchantContentRecord = {
    content_id: "content_123",
    store_id: "store-001",
    approval_status: "approved",
    offering_localization: [],
    sns_drafts: [],
    review_replies: [],
    created_at: "2026-07-09T00:00:00Z",
  };

  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // @SPEC:WEB-002-R3
  it("calls POST /api/merchant/content/{id}/approve and returns the record", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(record), { status: 200 }),
    );

    const result = await approveContent("content_123");

    expect(result.approval_status).toBe("approved");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/merchant/content/content_123/approve",
      expect.objectContaining({ method: "POST" }),
    );
  });

  // @SPEC:WEB-002-R4
  it("calls POST /api/merchant/content/{id}/reject and returns the record", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({ ...record, approval_status: "rejected" }),
        { status: 200 },
      ),
    );

    const result = await rejectContent("content_123");

    expect(result.approval_status).toBe("rejected");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/merchant/content/content_123/reject",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("throws ApiError when approve response is not ok", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("not found", { status: 404 }),
    );

    await expect(approveContent("unknown")).rejects.toThrow();
  });
});

describe("listCorridorStores", () => {
  const storeListResponse: StoreListResponse = {
    corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    stores: [
      {
        store_id: "store-001",
        name: "영일대 베이커리",
        category: "bakery",
        distance_m: 120,
        eta_walk_min: 2,
        tags: ["오션뷰"],
        review_score: 4.5,
        lat: 36.0518,
        lon: 129.3884,
        closed: false,
        corridor_ids: ["CORRIDOR_01_SPACEWALK_YEONGILDAE"],
        verified: true,
      },
    ],
  };

  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // @SPEC:WEB-004 (Section B)
  it("calls GET /api/routes/stores with corridor_id, spot_lat, spot_lon as query params", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(storeListResponse), { status: 200 }),
    );

    const result = await listCorridorStores({
      corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
      spot_lat: 36.0508,
      spot_lon: 129.3877,
    });

    expect(result).toEqual(storeListResponse);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url] = fetchMock.mock.calls[0];
    const requestUrl = new URL(String(url), "http://localhost");
    expect(requestUrl.pathname).toBe("/api/routes/stores");
    expect(requestUrl.searchParams.get("corridor_id")).toBe(
      "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    );
    expect(requestUrl.searchParams.get("spot_lat")).toBe("36.0508");
    expect(requestUrl.searchParams.get("spot_lon")).toBe("129.3877");
    expect(requestUrl.searchParams.get("radius_m")).toBeNull();
  });

  it("includes radius_m in the query string when provided", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(storeListResponse), { status: 200 }),
    );

    await listCorridorStores({
      corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
      spot_lat: 36.0508,
      spot_lon: 129.3877,
      radius_m: 500,
    });

    const [url] = fetchMock.mock.calls[0];
    const requestUrl = new URL(String(url), "http://localhost");
    expect(requestUrl.searchParams.get("radius_m")).toBe("500");
  });

  it("throws ApiError when the response is not ok", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("bad request", { status: 400 }),
    );

    await expect(
      listCorridorStores({
        corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
        spot_lat: 36.0508,
        spot_lon: 129.3877,
      }),
    ).rejects.toThrow();
  });
});
