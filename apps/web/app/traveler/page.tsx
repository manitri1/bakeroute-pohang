"use client";

import { useMutation } from "@tanstack/react-query";
import { Link2 } from "lucide-react";
import dynamic from "next/dynamic";
import { type FormEvent, useRef, useState } from "react";

import { LanguageTabs } from "@/components/LanguageTabs";
import { NarrativeHeroCard } from "@/components/NarrativeHeroCard";
import { OriginCard } from "@/components/OriginCard";
import { RouteCard } from "@/components/RouteCard";
import { StoreSelector } from "@/components/StoreSelector";
import { TravelerTopBar } from "@/components/TravelerTopBar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, localizeRoute, recommendRoute } from "@/lib/api-client";
import type {
  Corridor,
  LocalizedRouteCopy,
  RecommendedStop,
  RouteDetail,
  RouteRecommendationRequest,
} from "@/lib/types";

const RouteMap = dynamic(
  () => import("@/components/RouteMap").then((m) => m.RouteMap),
  { ssr: false },
);

const CORRIDOR_OPTIONS: Array<{ value: Corridor; label: string }> = [
  {
    value: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    label: "코리더 1: 스페이스워크 · 영일대",
  },
  {
    value: "CORRIDOR_02_HOMIGOT_GURYONGPO",
    label: "코리더 2: 호미곶 · 구룡포",
  },
  { value: "CORRIDOR_03_JUKDO_CLUSTER", label: "코리더 3: 죽도시장 일원" },
];

interface TouristSpotOption {
  id: string;
  label: string;
  corridor: Corridor;
  lat: number;
  lon: number;
  /**
   * Frontend-only editorial copy (not API data) describing what the spot is
   * near, shown on OriginCard's proximity badge.
   */
  nearbyLabel: string;
}

// NOTE: coordinates are approximate/best-effort public landmark locations,
// not surveyed data.
const SPOT_OPTIONS: TouristSpotOption[] = [
  {
    id: "yeongildae-beach",
    label: "영일대해수욕장",
    corridor: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    lat: 36.0508,
    lon: 129.3877,
    nearbyLabel: "영일대 해수욕장 인근",
  },
  {
    id: "hwanho-park-spacewalk",
    label: "환호공원 스페이스워크",
    corridor: "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    lat: 36.0445,
    lon: 129.3778,
    nearbyLabel: "환호공원 인근",
  },
  {
    id: "homigot-sunrise-square",
    label: "호미곶 해맞이광장",
    corridor: "CORRIDOR_02_HOMIGOT_GURYONGPO",
    lat: 36.0765,
    lon: 129.5679,
    nearbyLabel: "호미곶 해맞이광장 인근",
  },
  {
    id: "guryongpo-modern-history-street",
    label: "구룡포 근대문화역사거리",
    corridor: "CORRIDOR_02_HOMIGOT_GURYONGPO",
    lat: 35.9886,
    lon: 129.5583,
    nearbyLabel: "구룡포 근대문화역사거리 인근",
  },
  {
    id: "jukdo-market",
    label: "죽도시장",
    corridor: "CORRIDOR_03_JUKDO_CLUSTER",
    lat: 36.0389,
    lon: 129.3653,
    nearbyLabel: "죽도시장 인근",
  },
];

interface TravelerFormState {
  spot_id: string;
  tourist_spot: string;
  corridor_id: Corridor;
  time_of_day: string;
  spot_lat: string;
  spot_lon: string;
  preferred_store_ids: string[];
}

const INITIAL_FORM: TravelerFormState = {
  spot_id: SPOT_OPTIONS[0].id,
  tourist_spot: SPOT_OPTIONS[0].label,
  corridor_id: SPOT_OPTIONS[0].corridor,
  time_of_day: "14:00",
  spot_lat: String(SPOT_OPTIONS[0].lat),
  spot_lon: String(SPOT_OPTIONS[0].lon),
  preferred_store_ids: [],
};

/**
 * Traveler route recommendation screen (SPEC-WEB-001).
 *
 * @SPEC:WEB-001-R2 — chains POST /api/routes/recommend -> POST
 * /api/routes/localize, forwarding the recommend response's `route` field
 * verbatim as `localize`'s `route_json`. If recommend fails, localize is
 * never called.
 * @SPEC:WEB-001-R5 — a `submitting` flag (backed by a synchronous ref guard)
 * disables the submit button and blocks duplicate submissions while either
 * API call is in flight.
 */
export default function TravelerPage() {
  const [form, setForm] = useState<TravelerFormState>(INITIAL_FORM);
  const [stops, setStops] = useState<RecommendedStop[] | null>(null);
  const [localizedResults, setLocalizedResults] = useState<
    LocalizedRouteCopy[] | null
  >(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [shareFeedback, setShareFeedback] = useState<string | null>(null);
  const submittingRef = useRef(false);

  const recommendMutation = useMutation({
    mutationFn: (req: RouteRecommendationRequest) => recommendRoute(req),
  });

  const localizeMutation = useMutation({
    mutationFn: (routeJson: RouteDetail) =>
      localizeRoute({
        route_json: routeJson,
        target_languages: ["ko", "en", "ja"],
      }),
  });

  const isLoading =
    submitting || recommendMutation.isPending || localizeMutation.isPending;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    // Synchronous guard: blocks a second submission even if it fires before
    // React re-renders the disabled button (R5).
    if (submittingRef.current) {
      return;
    }
    submittingRef.current = true;
    setSubmitting(true);
    setErrorMessage(null);
    setStops(null);
    setLocalizedResults(null);

    try {
      const request: RouteRecommendationRequest = {
        tourist_spot: form.tourist_spot,
        corridor_id: form.corridor_id,
        time_of_day: form.time_of_day,
        spot_lat: Number(form.spot_lat),
        spot_lon: Number(form.spot_lon),
        preferred_store_ids: form.preferred_store_ids,
      };

      const recommendRes = await recommendMutation.mutateAsync(request);
      setStops(recommendRes.route.recommended_stops);

      // recommend succeeded -> chain into localize with the route field as-is.
      const localizeRes = await localizeMutation.mutateAsync(
        recommendRes.route,
      );
      setLocalizedResults(localizeRes.results);
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.message
          : error instanceof Error
            ? error.message
            : "요청 중 오류가 발생했습니다.";
      setErrorMessage(message);
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  async function handleShare() {
    const text = localizedResults?.[0]?.sns_caption;
    if (!text) return;
    if (navigator.share) {
      try {
        await navigator.share({ text });
      } catch {
        // user cancelled - no-op
      }
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      setShareFeedback("복사되었습니다.");
    }
  }

  return (
    <div className="traveler-theme mx-auto flex w-full max-w-2xl flex-col gap-8 px-6 py-12">
      <TravelerTopBar onShare={handleShare} />

      <div>
        <h1 className="text-2xl font-semibold tracking-tight">
          여행객 동선 추천
        </h1>
        <p className="text-sm text-muted-foreground">
          관광 스팟과 코리더를 선택하면 도보 동선과 다국어 소개를 추천해
          드립니다.
        </p>
      </div>

      <form
        className="flex flex-col gap-4"
        onSubmit={handleSubmit}
        aria-label="route-recommendation-form"
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="tourist_spot">관광 스팟</Label>
          <Select
            value={form.spot_id}
            onValueChange={(value) => {
              const spot = SPOT_OPTIONS.find((option) => option.id === value);
              if (!spot) return;
              setForm((prev) => ({
                ...prev,
                spot_id: spot.id,
                tourist_spot: spot.label,
                corridor_id: spot.corridor,
                spot_lat: String(spot.lat),
                spot_lon: String(spot.lon),
                preferred_store_ids: [],
              }));
            }}
          >
            <SelectTrigger id="tourist_spot" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {CORRIDOR_OPTIONS.map((corridor) => (
                <SelectGroup key={corridor.value}>
                  <SelectLabel>{corridor.label}</SelectLabel>
                  {SPOT_OPTIONS.filter(
                    (spot) => spot.corridor === corridor.value,
                  ).map((spot) => (
                    <SelectItem key={spot.id} value={spot.id}>
                      {spot.label}
                    </SelectItem>
                  ))}
                </SelectGroup>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">
            코리더:{" "}
            {CORRIDOR_OPTIONS.find((c) => c.value === form.corridor_id)?.label}
          </p>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="time_of_day">방문 시간</Label>
          <Input
            id="time_of_day"
            name="time_of_day"
            type="time"
            required
            value={form.time_of_day}
            onChange={(e) =>
              setForm((prev) => ({ ...prev, time_of_day: e.target.value }))
            }
          />
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="spot_lat">위도 (spot_lat)</Label>
            <Input
              id="spot_lat"
              name="spot_lat"
              type="number"
              step="any"
              value={form.spot_lat}
              disabled
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="spot_lon">경도 (spot_lon)</Label>
            <Input
              id="spot_lon"
              name="spot_lon"
              type="number"
              step="any"
              value={form.spot_lon}
              disabled
            />
          </div>
        </div>

        <StoreSelector
          corridorId={form.corridor_id}
          spotLat={Number(form.spot_lat)}
          spotLon={Number(form.spot_lon)}
          selectedIds={form.preferred_store_ids}
          onToggle={(storeId) =>
            setForm((prev) => ({
              ...prev,
              preferred_store_ids: prev.preferred_store_ids.includes(storeId)
                ? prev.preferred_store_ids.filter((id) => id !== storeId)
                : [...prev.preferred_store_ids, storeId],
            }))
          }
        />

        <Button type="submit" disabled={isLoading}>
          {isLoading ? "동선을 계산하는 중..." : "동선 추천 받기"}
        </Button>
      </form>

      {isLoading && (
        <div
          role="status"
          aria-live="polite"
          className="flex flex-col gap-3 animate-in fade-in duration-200"
        >
          <p className="text-sm text-muted-foreground">
            추천 동선과 다국어 소개를 불러오는 중입니다...
          </p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" style={{ animationDelay: "120ms" }} />
        </div>
      )}

      {errorMessage && (
        <p role="alert" className="text-sm text-destructive">
          {errorMessage}
        </p>
      )}

      {!isLoading && localizedResults && localizedResults.length > 0 && (
        <div className="flex flex-col gap-3 animate-in fade-in duration-300">
          <h2 className="text-lg font-semibold">다국어 소개</h2>
          <LanguageTabs results={localizedResults} />
        </div>
      )}

      {!isLoading && localizedResults && localizedResults[0] && (
        <NarrativeHeroCard summary={localizedResults[0].summary} />
      )}

      {!isLoading && stops && stops.length > 0 && (
        <RouteMap
          origin={{
            lat: Number(form.spot_lat),
            lon: Number(form.spot_lon),
            label: form.tourist_spot,
          }}
          stops={stops.map((s) => ({
            storeId: s.store_id,
            lat: s.lat,
            lon: s.lon,
            label: s.name,
          }))}
        />
      )}

      {!isLoading && stops && stops.length > 0 && (
        <div className="flex flex-col gap-4">
          <h2 className="text-lg font-semibold">추천 매장</h2>
          <OriginCard
            label={form.tourist_spot}
            proximityLabel={
              SPOT_OPTIONS.find((spot) => spot.id === form.spot_id)
                ?.nearbyLabel ?? SPOT_OPTIONS[0].nearbyLabel
            }
          />
          {stops.map((stop, index) => (
            <RouteCard
              key={stop.store_id}
              stop={stop}
              sequenceNumber={index + 2}
            />
          ))}
        </div>
      )}

      {!isLoading && localizedResults && localizedResults.length > 0 && (
        <div className="flex flex-col items-center gap-1">
          <Button
            type="button"
            onClick={handleShare}
            className="w-full justify-center gap-2 bg-slate-900 text-white hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900"
          >
            <Link2 className="size-4" />
            SNS 공유 링크 복사
          </Button>
          {shareFeedback && (
            <p className="text-xs text-muted-foreground">{shareFeedback}</p>
          )}
        </div>
      )}
    </div>
  );
}
