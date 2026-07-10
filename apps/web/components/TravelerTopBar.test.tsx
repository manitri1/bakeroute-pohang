import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

const backMock = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: backMock }),
}));

import { TravelerTopBar } from "./TravelerTopBar";

describe("TravelerTopBar", () => {
  it("renders the app title", () => {
    render(<TravelerTopBar onShare={vi.fn()} />);

    expect(screen.getByText("BakeRoute Pohang")).toBeInTheDocument();
  });

  it("calls router.back() when the back button is clicked", async () => {
    const user = userEvent.setup();
    render(<TravelerTopBar onShare={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "뒤로 가기" }));

    expect(backMock).toHaveBeenCalledTimes(1);
  });

  it("calls onShare when the share button is clicked", async () => {
    const onShare = vi.fn();
    const user = userEvent.setup();
    render(<TravelerTopBar onShare={onShare} />);

    await user.click(screen.getByRole("button", { name: "공유하기" }));

    expect(onShare).toHaveBeenCalledTimes(1);
  });
});
