import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  approveContent,
  generateMerchantContent,
  rejectContent,
} from "./api-client";
import type {
  MerchantContentRecord,
  MerchantContentRequest,
  MerchantContentResponse,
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
