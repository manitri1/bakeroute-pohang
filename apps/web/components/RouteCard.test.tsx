import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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
};

describe("RouteCard", () => {
  // @SPEC:WEB-001-R1
  it("renders name, reason, and theme_match", () => {
    render(<RouteCard stop={stop} sequenceNumber={1} />);

    expect(screen.getByText(/영일대 베이커리/)).toBeInTheDocument();
    expect(screen.getByText(/스페이스워크에서 가까운 도보 동선상의 인기 베이커리입니다\./)).toBeInTheDocument();
    // "오션뷰" appears both in the badge row (theme_match[0]) and the full tag list.
    expect(screen.getAllByText("오션뷰").length).toBeGreaterThan(0);
    expect(screen.getByText("포토스팟")).toBeInTheDocument();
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
});
