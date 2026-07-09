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
};

describe("RouteCard", () => {
  // @SPEC:WEB-001-R1
  it("renders store_id, name, eta_walk_min, reason, and theme_match", () => {
    render(<RouteCard stop={stop} />);

    expect(screen.getByText("영일대 베이커리")).toBeInTheDocument();
    expect(screen.getByText(/store-001/)).toBeInTheDocument();
    expect(screen.getByText(/7분/)).toBeInTheDocument();
    expect(
      screen.getByText(
        "스페이스워크에서 가까운 도보 동선상의 인기 베이커리입니다.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("오션뷰")).toBeInTheDocument();
    expect(screen.getByText("포토스팟")).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R4 regression: no fields beyond the API response are shown.
  it("does not render information absent from the API response", () => {
    render(<RouteCard stop={stop} />);

    expect(screen.queryByText(/영업시간/)).not.toBeInTheDocument();
    expect(screen.queryByText(/메뉴/)).not.toBeInTheDocument();
  });

  it("renders without a theme_match list when empty", () => {
    render(<RouteCard stop={{ ...stop, theme_match: [] }} />);

    expect(screen.queryByLabelText("theme-match")).not.toBeInTheDocument();
  });
});
