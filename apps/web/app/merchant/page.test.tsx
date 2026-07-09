import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import MerchantPage from "./page";
import type {
  MerchantContentRecord,
  MerchantContentResponse,
} from "@/lib/types";

const merchantContentResponse: MerchantContentResponse = {
  phase_3_status: "success",
  approval_status: "pending_owner_review",
  offering_localization: [
    {
      language: "ko",
      status: "success",
      items: [{ item: "소금빵", description: "겉바속촉한 소금빵입니다." }],
    },
    {
      language: "en",
      status: "success",
      items: [
        { item: "Salt Bread", description: "Crispy outside, soft inside." },
      ],
    },
  ],
  sns_drafts: [
    { type: "short_promo", language: "ko", text: "오늘의 소금빵 특가!" },
    { type: "seasonal_event", language: "ko", text: "가을 시즌 한정 소금빵" },
    {
      type: "storytelling",
      language: "ko",
      text: "우리 가게의 소금빵 이야기",
    },
  ],
  review_replies: [
    { review_ref: "review-1", reply: "소중한 후기 감사합니다!" },
  ],
};

const approvedRecord: MerchantContentRecord = {
  content_id: "content_123",
  store_id: "store-001",
  approval_status: "approved",
  offering_localization: merchantContentResponse.offering_localization,
  sns_drafts: merchantContentResponse.sns_drafts,
  review_replies: merchantContentResponse.review_replies,
  created_at: "2026-07-09T00:00:00Z",
};

const rejectedRecord: MerchantContentRecord = {
  ...approvedRecord,
  approval_status: "rejected",
};

function renderWithClient(ui: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  );
}

async function fillRequiredFields(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("매장 ID"), "store-001");
  await user.type(screen.getByLabelText("매장 이름"), "영일대 베이커리");
  await user.type(screen.getByLabelText("대표 상품명"), "소금빵");
  await user.type(screen.getByLabelText("브랜드 톤"), "따뜻하고 친근한");
}

describe("MerchantPage", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // acceptance.md Scenario 1 (R1, R2, R3)
  it("generates content, captures content_id, previews it, then approves", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(merchantContentResponse), {
          status: 200,
          headers: { "X-Content-Id": "content_123" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(approvedRecord), { status: 200 }),
      );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    expect(
      await screen.findByTestId("approval-status-badge"),
    ).toHaveTextContent("pending_owner_review");
    expect(screen.getByText("소금빵")).toBeInTheDocument();
    expect(screen.getByText("오늘의 소금빵 특가!")).toBeInTheDocument();
    expect(screen.getByText("소중한 후기 감사합니다!")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "승인" }));

    await waitFor(() => {
      expect(screen.getByTestId("approval-status-badge")).toHaveTextContent(
        "approved",
      );
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [firstUrl] = fetchMock.mock.calls[0];
    const [secondUrl] = fetchMock.mock.calls[1];
    expect(firstUrl).toBe("/api/merchant/generate-content");
    expect(secondUrl).toBe("/api/merchant/content/content_123/approve");
  });

  // acceptance.md Scenario 2 (R1, R2, R4)
  it("generates content then rejects it, disabling the approve button", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(merchantContentResponse), {
          status: 200,
          headers: { "X-Content-Id": "content_123" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(rejectedRecord), { status: 200 }),
      );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    await screen.findByTestId("approval-status-badge");
    await user.click(screen.getByRole("button", { name: "반려" }));

    await waitFor(() => {
      expect(screen.getByTestId("approval-status-badge")).toHaveTextContent(
        "rejected",
      );
    });

    expect(screen.getByRole("button", { name: "승인" })).toBeDisabled();
    const [, secondInit] = fetchMock.mock.calls[1];
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/merchant/content/content_123/reject",
    );
    expect(secondInit).toEqual(expect.objectContaining({ method: "POST" }));
  });

  // acceptance.md Scenario 3 (R1 exception handling) -- MANDATORY per
  // acceptance.md §2: "Scenario 3(헤더 누락 방어)은 필수 단위 테스트 항목으로
  // 포함되어야 한다".
  it("shows a warning and disables approve/reject when X-Content-Id header is missing", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(merchantContentResponse), { status: 200 }),
    );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "승인/반려를 진행할 수 없습니다",
    );
    expect(screen.getByRole("button", { name: "승인" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "반려" })).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  // acceptance.md Scenario 4 (R5 regression)
  it("never renders publish-complete wording while status is pending_owner_review", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(merchantContentResponse), {
        status: 200,
        headers: { "X-Content-Id": "content_123" },
      }),
    );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    await screen.findByTestId("approval-status-badge");
    expect(screen.queryByText(/게시됨/)).not.toBeInTheDocument();
    expect(screen.queryByText(/발송됨/)).not.toBeInTheDocument();
    expect(screen.queryByText(/업로드 완료/)).not.toBeInTheDocument();
  });

  it("toggles a target language checkbox off and back on before submitting", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(merchantContentResponse), {
        status: 200,
        headers: { "X-Content-Id": "content_123" },
      }),
    );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);

    const japaneseCheckbox = screen.getByRole("checkbox", {
      name: "日本語",
    });
    await user.click(japaneseCheckbox); // uncheck (remove branch)
    await user.click(japaneseCheckbox); // re-check (add branch)

    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));
    await screen.findByTestId("approval-status-badge");

    const [, firstInit] = fetchMock.mock.calls[0];
    const body = JSON.parse(firstInit?.body as string);
    expect(body.target_languages).toEqual(["ko", "en", "ja"]);
  });

  it("selects a different business_type and includes offering_features in the request", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(merchantContentResponse), {
        status: 200,
        headers: { "X-Content-Id": "content_123" },
      }),
    );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.type(
      screen.getByLabelText("상품 특징 (쉼표로 구분)"),
      "겉바속촉, 매일 아침 굽는 빵",
    );

    await user.click(screen.getByLabelText("업종"));
    await user.click(await screen.findByRole("option", { name: "카페" }));

    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));
    await screen.findByTestId("approval-status-badge");

    const [, firstInit] = fetchMock.mock.calls[0];
    const body = JSON.parse(firstInit?.body as string);
    expect(body.merchant_profile.business_type).toBe("cafe");
    expect(body.merchant_profile.offerings[0].features).toEqual([
      "겉바속촉",
      "매일 아침 굽는 빵",
    ]);
  });

  it("shows an error message when generate-content responds with a non-ok status", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("boom", { status: 500 }),
    );

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });

  it("falls back to a default error message when generate-content rejects with a non-Error value", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockRejectedValueOnce("network down");

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "요청 중 오류가 발생했습니다.",
    );
  });

  it("shows an error message when approve fails", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(merchantContentResponse), {
          status: 200,
          headers: { "X-Content-Id": "content_123" },
        }),
      )
      .mockResolvedValueOnce(new Response("conflict", { status: 409 }));

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));
    await screen.findByTestId("approval-status-badge");

    await user.click(screen.getByRole("button", { name: "승인" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("conflict");
  });

  it("shows an error message when reject fails", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(merchantContentResponse), {
          status: 200,
          headers: { "X-Content-Id": "content_123" },
        }),
      )
      .mockResolvedValueOnce(new Response("conflict", { status: 409 }));

    const user = userEvent.setup();
    renderWithClient(<MerchantPage />);
    await fillRequiredFields(user);
    await user.click(screen.getByRole("button", { name: "콘텐츠 생성" }));
    await screen.findByTestId("approval-status-badge");

    await user.click(screen.getByRole("button", { name: "반려" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("conflict");
  });
});
