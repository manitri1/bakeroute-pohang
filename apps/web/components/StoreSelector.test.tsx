import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StoreSelector } from "./StoreSelector";
import type { StoreListResponse } from "@/lib/types";

const storeListResponse: StoreListResponse = {
  corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
  stores: [
    {
      store_id: "store-001",
      name: "영일대 베이커리",
      category: "bakery",
      distance_m: 120,
      eta_walk_min: 2,
      tags: ["오션뷰"],
      review_score: 4.5,
      lat: 36.0518,
      lon: 129.3884,
      closed: false,
      corridor_ids: ["CORRIDOR_01_SPACEWALK_YEONGILDAE"],
      verified: true,
    },
    {
      store_id: "store-002",
      name: "환호 카페",
      category: "cafe",
      distance_m: 340,
      eta_walk_min: 5,
      tags: ["조용한"],
      review_score: 4.2,
      lat: 36.0445,
      lon: 129.3778,
      closed: false,
      corridor_ids: ["CORRIDOR_01_SPACEWALK_YEONGILDAE"],
      verified: false,
    },
  ],
};

function renderWithClient(ui: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  );
}

describe("StoreSelector", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("is collapsed by default and does not fetch until expanded", async () => {
    const fetchMock = vi.mocked(fetch);

    renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: /관심 상가 선택/ }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("expanding triggers a fetch and renders store names as toggle buttons", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(storeListResponse), { status: 200 }),
    );

    const user = userEvent.setup();
    renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /관심 상가 선택/ }));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("/api/routes/stores");

    expect(
      await screen.findByRole("button", { name: "영일대 베이커리" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "환호 카페" }),
    ).toBeInTheDocument();
  });

  it("clicking a toggle calls onToggle with the store id", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(storeListResponse), { status: 200 }),
    );
    const onToggle = vi.fn();

    const user = userEvent.setup();
    renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={[]}
        onToggle={onToggle}
      />,
    );

    await user.click(screen.getByRole("button", { name: /관심 상가 선택/ }));
    const storeButton = await screen.findByRole("button", {
      name: "영일대 베이커리",
    });
    await user.click(storeButton);

    expect(onToggle).toHaveBeenCalledWith("store-001");
  });

  it("reflects selectedIds via aria-pressed", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(storeListResponse), { status: 200 }),
    );

    const user = userEvent.setup();
    renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={["store-001"]}
        onToggle={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /관심 상가 선택/ }));

    expect(
      await screen.findByRole("button", {
        name: "영일대 베이커리",
        pressed: true,
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "환호 카페", pressed: false }),
    ).toBeInTheDocument();
  });

  it("shows a loading skeleton while the query is pending", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockImplementationOnce(
      () => new Promise<Response>(() => {}),
    );

    const user = userEvent.setup();
    const { container } = renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /관심 상가 선택/ }));

    await waitFor(() => {
      expect(container.querySelector('[data-slot="skeleton"]')).toBeInTheDocument();
    });
  });

  it("shows an error message when the fetch fails", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("Internal Server Error", { status: 500 }),
    );

    const user = userEvent.setup();
    renderWithClient(
      <StoreSelector
        corridorId="CORRIDOR_01_SPACEWALK_YEONGILDAE"
        spotLat={36.0508}
        spotLon={129.3877}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /관심 상가 선택/ }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
