import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApprovalQueue } from "./ApprovalQueue";
import type {
  OfferingLocalization,
  ReviewReply,
  SnsDraft,
} from "@/lib/types";

const offeringLocalization: OfferingLocalization[] = [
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
];

const snsDrafts: SnsDraft[] = [
  { type: "short_promo", language: "ko", text: "오늘의 소금빵 특가!" },
  { type: "seasonal_event", language: "ko", text: "가을 시즌 한정 소금빵" },
  { type: "storytelling", language: "ko", text: "우리 가게의 소금빵 이야기" },
];

const reviewReplies: ReviewReply[] = [
  { review_ref: "review-1", reply: "소중한 후기 감사합니다!" },
];

describe("ApprovalQueue", () => {
  // @SPEC:WEB-002-R2
  it("previews offering_localization, all 3 sns_drafts, and review_replies", async () => {
    const user = userEvent.setup();
    render(
      <ApprovalQueue
        contentId="content_123"
        approvalStatus="pending_owner_review"
        offeringLocalization={offeringLocalization}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(screen.getByText("소금빵")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "English" }));
    expect(screen.getByText("Salt Bread")).toBeInTheDocument();

    expect(screen.getByText("오늘의 소금빵 특가!")).toBeInTheDocument();
    expect(screen.getByText("가을 시즌 한정 소금빵")).toBeInTheDocument();
    expect(
      screen.getByText("우리 가게의 소금빵 이야기"),
    ).toBeInTheDocument();

    expect(screen.getByText("소중한 후기 감사합니다!")).toBeInTheDocument();
  });

  // @SPEC:WEB-002-R3 @SPEC:WEB-002-R4
  it("calls onApprove/onReject when buttons are clicked while pending", async () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    const user = userEvent.setup();
    render(
      <ApprovalQueue
        contentId="content_123"
        approvalStatus="pending_owner_review"
        offeringLocalization={offeringLocalization}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={onApprove}
        onReject={onReject}
      />,
    );

    await user.click(screen.getByRole("button", { name: "승인" }));
    expect(onApprove).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "반려" }));
    expect(onReject).toHaveBeenCalledTimes(1);
  });

  // @SPEC:WEB-002-R5 regression
  it("renders only the literal approval_status value, never publish-complete wording", () => {
    render(
      <ApprovalQueue
        contentId="content_123"
        approvalStatus="pending_owner_review"
        offeringLocalization={offeringLocalization}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(screen.getByTestId("approval-status-badge")).toHaveTextContent(
      "pending_owner_review",
    );
    expect(screen.queryByText(/게시됨/)).not.toBeInTheDocument();
    expect(screen.queryByText(/발송됨/)).not.toBeInTheDocument();
    expect(screen.queryByText(/업로드 완료/)).not.toBeInTheDocument();
  });

  // @SPEC:WEB-002-R1
  it("disables approve/reject and warns when contentId is null", () => {
    render(
      <ApprovalQueue
        contentId={null}
        approvalStatus="pending_owner_review"
        offeringLocalization={offeringLocalization}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "승인/반려를 진행할 수 없습니다",
    );
    expect(screen.getByRole("button", { name: "승인" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "반려" })).toBeDisabled();
  });

  it("disables approve once status is already rejected", () => {
    render(
      <ApprovalQueue
        contentId="content_123"
        approvalStatus="rejected"
        offeringLocalization={offeringLocalization}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(screen.getByTestId("approval-status-badge")).toHaveTextContent(
      "rejected",
    );
    expect(screen.getByRole("button", { name: "승인" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "반려" })).toBeDisabled();
  });

  it("renders a placeholder when offering_localization is empty", () => {
    render(
      <ApprovalQueue
        contentId="content_123"
        approvalStatus="pending_owner_review"
        offeringLocalization={[]}
        snsDrafts={snsDrafts}
        reviewReplies={reviewReplies}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    );

    expect(
      screen.getByText("생성된 상품 소개가 없습니다."),
    ).toBeInTheDocument();
  });
});
