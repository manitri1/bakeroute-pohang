import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OriginCard } from "./OriginCard";

describe("OriginCard", () => {
  // @SPEC:WEB-004 (Section B) -- origin is always numbered slot 1.
  it("renders the fixed 1. prefix with the origin label", () => {
    render(<OriginCard label="영일대해수욕장" proximityLabel="영일대 해수욕장 인근" />);

    expect(screen.getByText("1. 영일대해수욕장")).toBeInTheDocument();
  });

  it("renders the origin and proximity badges", () => {
    render(<OriginCard label="영일대해수욕장" proximityLabel="영일대 해수욕장 인근" />);

    expect(screen.getByText("출발지")).toBeInTheDocument();
    expect(screen.getByText("영일대 해수욕장 인근")).toBeInTheDocument();
  });

  it("renders a Landmark subtitle and static description", () => {
    render(<OriginCard label="영일대해수욕장" proximityLabel="영일대 해수욕장 인근" />);

    expect(screen.getByText("Landmark")).toBeInTheDocument();
    expect(screen.getByText("동선의 출발 지점입니다.")).toBeInTheDocument();
  });
});
