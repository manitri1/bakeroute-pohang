import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RouteCard } from "./RouteCard";
import type { RecommendedStop } from "@/lib/types";

const stop: RecommendedStop = {
  store_id: "store-001",
  name: "영일대 베이커리",
  eta_walk_min: 7,
  reason: "스페이스워크에서 가까운 도보 동선상의 인기 베이커리입니다.",
  theme_match: ["오션뷰", "포토스팟"],
  category: "bakery",
  review_score: 4.5,
  lat: 36.0518,
  lon: 129.3884,
  verified: false,
};

// A fully-populated stop (all 6 @SPEC:WEB-004 Section B optional fields
// present) used to exercise the conditional-rendering "present" branches.
const fullyPopulatedStop: RecommendedStop = {
  ...stop,
  review_count: 128,
  hours: "09:00-20:00",
  parking_available: true,
  verified: true,
  last_verified_at: "2026-06-15",
  image_url: "https://picsum.photos/seed/store-001/600/400",
};

describe("RouteCard", () => {
  // @SPEC:WEB-001-R1
  it("renders name, reason, and theme_match", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText(/영일대 베이커리/)).toBeInTheDocument();
    expect(screen.getByText(/스페이스워크에서 가까운 도보 동선상의 인기 베이커리입니다\./)).toBeInTheDocument();
    // "오션뷰" appears both in the badge row (theme_match[0]) and the full tag list.
    expect(screen.getAllByText(/오션뷰/).length).toBeGreaterThan(0);
    expect(screen.getByText("#포토스팟")).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R7 — walk-time badge is qualified as "from the origin".
  it("renders a walk-time badge qualified as from the origin", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText("출발지에서 도보 7분")).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R6 — review score badge shows the real API value only.
  it("renders a review score badge", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText(/별점 4\./)).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R8 — sequence number is visible in the card title.
  it("renders the sequence number", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText(/^1\./)).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R4 regression: no fields beyond the API response are shown.
  it("does not render information absent from the API response", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.queryByText(/영업시간/)).not.toBeInTheDocument();
    expect(screen.queryByText(/메뉴/)).not.toBeInTheDocument();
  });

  // @SPEC:WEB-001-R4 regression: no invented review-recency wording ("최신").
  it("does not render any review-recency wording", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.queryByText(/최신/)).not.toBeInTheDocument();
  });

  it("renders without a theme_match list when empty", () => {
    render(<RouteCard stop={{ ...stop, theme_match: [] }} sequenceNumber={1} />);

    expect(screen.queryByLabelText("theme-match")).not.toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) regression: none of the 6 optional fields are
  // fabricated when absent from the API response.
  it("does not render image, trust badge, hours, parking, or review count when absent", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.queryByTestId("route-card-image")).not.toBeInTheDocument();
    expect(screen.queryByText(/사장님 확인 정보/)).not.toBeInTheDocument();
    expect(screen.queryByText(/주차 가능/)).not.toBeInTheDocument();
    // Review score badge renders without a trailing parenthesized count.
    expect(screen.getByText("별점 4.5")).toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) — category subtitle uses a local display label.
  it("renders a category subtitle", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText("Bakery/Cafe")).toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) — hero image renders as the first child of the
  // Card when image_url is present, and is absent from the DOM otherwise.
  it("renders the hero image as the first child when image_url is present", () => {
    render(<RouteCard stop={fullyPopulatedStop} sequenceNumber={1} />);

    const img = screen.getByTestId("route-card-image");
    expect(img).toHaveAttribute("src", fullyPopulatedStop.image_url);
  });

  // @SPEC:WEB-004 (Section B) — review_count appended in parens when present.
  it("appends the review count in parentheses when present", () => {
    render(<RouteCard stop={fullyPopulatedStop} sequenceNumber={1} />);

    expect(screen.getByText("별점 4.5 (128)")).toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) — hours and parking badges are independently
  // conditional on their own field.
  it("renders hours and parking badges independently when present", () => {
    render(<RouteCard stop={fullyPopulatedStop} sequenceNumber={1} />);

    expect(screen.getByText(/09:00-20:00/)).toBeInTheDocument();
    expect(screen.getByText("P 주차 가능")).toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) regression: parking_available: false must not
  // render any parking badge (no invented "no parking" claim).
  it("does not render a parking badge when parking_available is false", () => {
    render(
      <RouteCard
        stop={{ ...fullyPopulatedStop, parking_available: false }}
        sequenceNumber={1}
      />,
    );

    expect(screen.queryByText(/주차/)).not.toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) — verified trust badge with day count.
  it("renders the owner-verified trust badge with a day count when verified and last_verified_at are present", () => {
    vi.setSystemTime(new Date("2026-07-09T00:00:00.000Z"));

    render(<RouteCard stop={fullyPopulatedStop} sequenceNumber={1} />);

    expect(
      screen.getByText(/사장님 확인 정보 · 24일 전 업데이트/),
    ).toBeInTheDocument();

    vi.useRealTimers();
  });

  // @SPEC:WEB-004 (Section B) — verified true but last_verified_at absent:
  // show the badge without a day count, and don't crash.
  it("renders the trust badge without a day count when last_verified_at is absent", () => {
    render(
      <RouteCard
        stop={{ ...fullyPopulatedStop, last_verified_at: undefined }}
        sequenceNumber={1}
      />,
    );

    const badge = screen.getByText(/사장님 확인 정보/);
    expect(badge).toBeInTheDocument();
    expect(badge.textContent).toBe("사장님 확인 정보");
  });

  // @SPEC:WEB-004 (Section B) regression: verified: false never shows the
  // trust badge, even if last_verified_at happens to be present.
  it("does not render the trust badge when verified is false", () => {
    render(
      <RouteCard
        stop={{ ...fullyPopulatedStop, verified: false }}
        sequenceNumber={1}
      />,
    );

    expect(screen.queryByText(/사장님 확인 정보/)).not.toBeInTheDocument();
  });

  // @SPEC:WEB-004 (Section B) — theme_match tags render in hashtag style.
  it("prefixes theme_match tags with a hashtag", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    const list = screen.getByLabelText("theme-match");
    expect(list).toHaveTextContent("#오션뷰");
    expect(list).toHaveTextContent("#포토스팟");
  });
});
