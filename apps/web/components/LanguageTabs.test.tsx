import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { LanguageTabs } from "./LanguageTabs";
import type { LocalizedRouteCopy } from "@/lib/types";

const results: LocalizedRouteCopy[] = [
  {
    language: "ko",
    summary: "스페이스워크에서 시작하는 도보 동선입니다.",
    theme_tags: ["오션뷰"],
    sns_caption: "포항 바다 뷰 맛집 투어 #포항",
    status: "success",
  },
  {
    language: "en",
    summary: "A walking route starting from Spacewalk.",
    theme_tags: ["ocean view"],
    sns_caption: "Pohang ocean view cafe tour #Pohang",
    status: "success",
  },
  {
    language: "ja",
    summary: "スペースウォークから始まる徒歩ルートです。",
    theme_tags: ["オーシャンビュー"],
    sns_caption: "浦項オーシャンビューカフェツアー #浦項",
    status: "success",
  },
];

describe("LanguageTabs", () => {
  // @SPEC:WEB-001-R3
  it("shows ko/en/ja tabs and switches summary/sns_caption on tab click", async () => {
    const user = userEvent.setup();
    render(<LanguageTabs results={results} />);

    // Default tab (first language, ko) content is visible.
    expect(
      screen.getByText("스페이스워크에서 시작하는 도보 동선입니다."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("포항 바다 뷰 맛집 투어 #포항"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "English" }));

    expect(
      screen.getByText("A walking route starting from Spacewalk."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Pohang ocean view cafe tour #Pohang"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "日本語" }));

    expect(
      screen.getByText("スペースウォークから始まる徒歩ルートです。"),
    ).toBeInTheDocument();
  });

  // @SPEC:WEB-001-R4 regression
  it("does not render information absent from the localize response", () => {
    render(<LanguageTabs results={results} />);

    expect(screen.queryByText(/영업시간/)).not.toBeInTheDocument();
    expect(screen.queryByText(/메뉴/)).not.toBeInTheDocument();
  });

  it("renders nothing when results are empty", () => {
    const { container } = render(<LanguageTabs results={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
