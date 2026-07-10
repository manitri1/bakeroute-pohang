"use client";

import "leaflet/dist/leaflet.css";

import L from "leaflet";
import markerIcon2x from "leaflet/dist/images/marker-icon-2x.png";
import markerIcon from "leaflet/dist/images/marker-icon.png";
import markerShadow from "leaflet/dist/images/marker-shadow.png";
import { useEffect } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";

// Known Leaflet + bundler issue: Leaflet's default marker icon URLs are
// computed relative to leaflet.css at runtime, which breaks once a bundler
// (webpack/Turbopack) rewrites asset paths. The documented fix is to delete
// the broken URL getter and re-point the default icon at the bundler-resolved
// asset URLs. This module is only ever evaluated on the client (see the
// `next/dynamic({ ssr: false })` boundary in app/traveler/page.tsx), so
// touching `L.Icon.Default.prototype` here is safe.
// Turbopack/webpack disagree on the shape of a `node_modules`-sourced PNG
// import: Next.js's own TypeScript types (next/image-types/global) declare
// it as `StaticImageData` (`{ src, width, height }`), but Turbopack's dev
// server was observed returning a plain URL string for assets imported
// from inside node_modules (unlike app-local imports, which do get wrapped
// in the StaticImageData object). Resolving defensively handles both.
function resolveIconUrl(mod: string | { src: string }): string {
  return typeof mod === "string" ? mod : mod.src;
}

delete (L.Icon.Default.prototype as { _getIconUrl?: unknown })._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: resolveIconUrl(markerIcon2x),
  iconUrl: resolveIconUrl(markerIcon),
  shadowUrl: resolveIconUrl(markerShadow),
});

export interface RouteMapStop {
  storeId: string;
  lat: number;
  lon: number;
  label: string;
}

export interface RouteMapProps {
  origin: { lat: number; lon: number; label: string };
  stops: RouteMapStop[];
}

/** Small numbered pin matching RouteCard's 1-based sequence numbers. */
function numberedDivIcon(sequenceNumber: number): L.DivIcon {
  return L.divIcon({
    className: "route-map-stop-icon",
    html: `<div style="display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:9999px;background:#2563eb;color:#fff;font-size:12px;font-weight:600;border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,0.4);">${sequenceNumber}</div>`,
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
}

/**
 * Fits the map viewport to all provided points. A fixed zoom/center cannot
 * reliably show corridors that span several kilometers between the origin
 * and the recommended stops, so bounds are recomputed on mount and whenever
 * the point set changes.
 */
function FitBounds({ points }: { points: Array<[number, number]> }) {
  const map = useMap();

  useEffect(() => {
    if (points.length === 0) return;
    const bounds = L.latLngBounds(points);
    map.fitBounds(bounds, { padding: [32, 32] });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, JSON.stringify(points)]);

  return null;
}

/**
 * Provider-agnostic route map (Leaflet/OpenStreetMap today; swapping to a
 * different map provider later should only require changes in this file).
 * Renders the origin plus each recommended stop, connected by a polyline
 * in ranking order, with the viewport fit to show every point.
 *
 * Must be rendered exclusively via `next/dynamic` with `ssr: false` -- Leaflet
 * touches `window`/`document` at import time and cannot be evaluated on the
 * server.
 */
export function RouteMap({ origin, stops }: RouteMapProps) {
  const points: Array<[number, number]> = [
    [origin.lat, origin.lon],
    ...stops.map((stop): [number, number] => [stop.lat, stop.lon]),
  ];

  return (
    <div className="h-80 w-full overflow-hidden rounded-md border">
      <MapContainer
        center={[origin.lat, origin.lon]}
        zoom={14}
        scrollWheelZoom={false}
        className="h-full w-full"
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <Marker position={[origin.lat, origin.lon]} icon={numberedDivIcon(1)}>
          <Popup>{origin.label}</Popup>
        </Marker>
        {stops.map((stop, index) => (
          <Marker
            key={stop.storeId}
            position={[stop.lat, stop.lon]}
            icon={numberedDivIcon(index + 2)}
          >
            <Tooltip>
              {index + 2}. {stop.label}
            </Tooltip>
            <Popup>
              {index + 2}. {stop.label}
            </Popup>
          </Marker>
        ))}
        <Polyline positions={points} />
        <FitBounds points={points} />
      </MapContainer>
    </div>
  );
}
