import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import TravelerPage from "./page";
import type {
  LocalizeResponse,
  RouteRecommendationResponse,
} from "@/lib/types";

const recommendResponse: RouteRecommendationResponse = {
  phase_1_status: "success",
  corridor_id: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
  route: {
    origin: "스페이스워크",
    recommended_stops: [
      {
        store_id: "store-001",
        name: "영일대 베이커리",
        eta_walk_min: 7,
        reason: "인근에서 가장 평점이 높은 베이커리입니다.",
        theme_match: ["오션뷰"],
        category: "bakery",
      },
    ],
    route_summary: "스페이스워크에서 시작하는 도보 동선입니다.",
  },
};

const localizeResponse: LocalizeResponse = {
  phase_2_status: "success",
  results: [
    {
      language: "ko",
      summary: "스페이스워크에서 시작하는 도보 동선입니다.",
      theme_tags: ["오션뷰"],
      sns_caption: "포항 바다 뷰 투어 #포항",
      status: "success",
    },
    {
      language: "en",
      summary: "A walking route starting from Spacewalk.",
      theme_tags: ["ocean view"],
      sns_caption: "Pohang ocean view tour #Pohang",
      status: "success",
    },
    {
      language: "ja",
      summary: "スペースウォークから始まる徒歩ルートです。",
      theme_tags: ["オーシャンビュー"],
      sns_caption: "浦項オーシャンビューツアー #浦項",
      status: "success",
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

describe("TravelerPage", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // @SPEC:WEB-001-R2
  it("chains recommend -> localize, forwarding route verbatim", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(recommendResponse), { status: 200 }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(localizeResponse), { status: 200 }),
      );

    const user = userEvent.setup();
    renderWithClient(<TravelerPage />);
    await user.click(screen.getByRole("button", { name: "동선 추천 받기" }));

    expect(await screen.findByText("영일대 베이커리")).toBeInTheDocument();
    expect(
      await screen.findByText("포항 바다 뷰 투어 #포항"),
    ).toBeInTheDocument();

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [firstUrl] = fetchMock.mock.calls[0];
    const [secondUrl, secondInit] = fetchMock.mock.calls[1];
    expect(firstUrl).toBe("/api/routes/recommend");
    expect(secondUrl).toBe("/api/routes/localize");

    const localizeBody = JSON.parse(secondInit?.body as string);
    expect(localizeBody.route_json).toEqual(recommendResponse.route);
  });

  // @SPEC:WEB-001-R2 — recommend failure must short-circuit before localize.
  it("does not call localize when recommend fails", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValueOnce(
      new Response("Internal Server Error", { status: 500 }),
    );

    const user = userEvent.setup();
    renderWithClient(<TravelerPage />);
    await user.click(screen.getByRole("button", { name: "동선 추천 받기" }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  // @SPEC:WEB-001-R5
  it("disables the submit button and blocks duplicate submission while loading", async () => {
    const fetchMock = vi.mocked(fetch);
    let resolveRecommend!: (value: Response) => void;
    fetchMock.mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          resolveRecommend = resolve;
        }),
    );

    const user = userEvent.setup();
    renderWithClient(<TravelerPage />);

    const submitButton = screen.getByRole("button", {
      name: "동선 추천 받기",
    });
    await user.click(submitButton);

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "동선을 계산하는 중..." }),
      ).toBeDisabled();
    });

    // Second click on the (now disabled) button must not trigger another submit.
    await user.click(
      screen.getByRole("button", { name: "동선을 계산하는 중..." }),
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);

    resolveRecommend(
      new Response(JSON.stringify(recommendResponse), { status: 200 }),
    );
  });

  // @SPEC:WEB-001 — picking a spot auto-fills corridor + lat/lon (no manual coordinate entry).
  it("selecting a tourist spot auto-fills corridor and coordinates", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify(recommendResponse), { status: 200 }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(localizeResponse), { status: 200 }),
      );

    const user = userEvent.setup();
    renderWithClient(<TravelerPage />);

    await user.click(screen.getByLabelText("관광 스팟"));
    await user.click(await screen.findByRole("option", { name: "호미곶 해맞이광장" }));

    expect(screen.getByLabelText("위도 (spot_lat)")).toHaveValue(36.0765);
    expect(screen.getByLabelText("경도 (spot_lon)")).toHaveValue(129.5679);
    expect(
      screen.getByText("코리더: 코리더 2: 호미곶 · 구룡포"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "동선 추천 받기" }));
    await screen.findByText("영일대 베이커리");

    const [, firstInit] = fetchMock.mock.calls[0];
    const body = JSON.parse(firstInit?.body as string);
    expect(body.tourist_spot).toBe("호미곶 해맞이광장");
    expect(body.corridor_id).toBe("CORRIDOR_02_HOMIGOT_GURYONGPO");
    expect(body.spot_lat).toBe(36.0765);
    expect(body.spot_lon).toBe(129.5679);
  });
});
