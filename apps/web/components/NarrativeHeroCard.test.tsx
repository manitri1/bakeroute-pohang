import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NarrativeHeroCard } from "./NarrativeHeroCard";

describe("NarrativeHeroCard", () => {
  it("renders the summary text as-is", () => {
    render(<NarrativeHeroCard summary="스페이스워크에서 시작하는 도보 동선입니다." />);

    expect(
      screen.getByText("스페이스워크에서 시작하는 도보 동선입니다."),
    ).toBeInTheDocument();
  });
});
