import { render, screen } from "@testing-library/react";
import L from "leaflet";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { RouteMap } from "./RouteMap";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: ReactNode }) => (
    <div data-testid="map-container">{children}</div>
  ),
  TileLayer: () => null,
  Marker: ({ children }: { children?: ReactNode }) => (
    <div data-testid="map-marker">{children}</div>
  ),
  Popup: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  Tooltip: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  Polyline: () => <div data-testid="map-polyline" />,
  useMap: () => ({ fitBounds: vi.fn() }),
}));

vi.mock("leaflet", () => ({
  default: {
    Icon: { Default: { mergeOptions: vi.fn(), prototype: {} } },
    divIcon: vi.fn(() => ({})),
    latLngBounds: vi.fn(() => ({})),
  },
}));

describe("RouteMap", () => {
  // @SPEC:WEB-004 (Section C) -- map mounts with one marker per origin+stop
  // and a connecting polyline, without touching real Leaflet/DOM APIs.
  it("mounts without throwing and renders origin + stop markers with a connecting polyline", () => {
    render(
      <RouteMap
        origin={{ lat: 36.0508, lon: 129.3877, label: "영일대해수욕장" }}
        stops={[
          {
            storeId: "store-001",
            lat: 36.0518,
            lon: 129.3884,
            label: "영일대 베이커리",
          },
          {
            storeId: "store-002",
            lat: 36.0525,
            lon: 129.389,
            label: "죽도 카페",
          },
        ]}
      />,
    );

    expect(screen.getByTestId("map-container")).toBeInTheDocument();
    expect(screen.getAllByTestId("map-marker")).toHaveLength(3);
    expect(screen.getByTestId("map-polyline")).toBeInTheDocument();
  });

  it("renders exactly one marker when there are no stops", () => {
    render(
      <RouteMap
        origin={{ lat: 36.0508, lon: 129.3877, label: "영일대해수욕장" }}
        stops={[]}
      />,
    );

    expect(screen.getAllByTestId("map-marker")).toHaveLength(1);
  });

  // @SPEC:WEB-004 (Section B) -- origin now occupies numbered slot 1, and
  // stop markers shift from index+1 to index+2 to make room for it.
  it("assigns numbered icons 1, 2, 3... to origin then stops in order", () => {
    const divIconMock = vi.mocked(L.divIcon);
    divIconMock.mockClear();

    render(
      <RouteMap
        origin={{ lat: 36.0508, lon: 129.3877, label: "영일대해수욕장" }}
        stops={[
          {
            storeId: "store-001",
            lat: 36.0518,
            lon: 129.3884,
            label: "영일대 베이커리",
          },
          {
            storeId: "store-002",
            lat: 36.0525,
            lon: 129.389,
            label: "죽도 카페",
          },
        ]}
      />,
    );

    expect(divIconMock).toHaveBeenCalledTimes(3);
    const htmlArgs = divIconMock.mock.calls.map(
      ([options]) => (options as { html: string }).html,
    );
    expect(htmlArgs[0]).toContain(">1<");
    expect(htmlArgs[1]).toContain(">2<");
    expect(htmlArgs[2]).toContain(">3<");
  });
});
