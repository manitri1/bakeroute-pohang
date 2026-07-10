"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { badgeVariants } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { listCorridorStores } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import type { Corridor } from "@/lib/types";

/**
 * Corridor store browse-and-select widget (SPEC-WEB-004, Section B).
 *
 * Collapsed by default -- the query is only enabled once the user expands
 * the panel (`enabled: expanded`). This is deliberate: the existing
 * `traveler/page.test.tsx` suite never touches this toggle, so the
 * pre-existing recommend -> localize fetch call count (2) stays unchanged
 * for all of those tests.
 */
export function StoreSelector({
  corridorId,
  spotLat,
  spotLon,
  selectedIds,
  onToggle,
}: {
  corridorId: Corridor;
  spotLat: number;
  spotLon: number;
  selectedIds: string[];
  onToggle: (storeId: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);

  const { data, isPending, isError } = useQuery({
    queryKey: ["corridor-stores", corridorId, spotLat, spotLon],
    queryFn: () =>
      listCorridorStores({
        corridor_id: corridorId,
        spot_lat: spotLat,
        spot_lon: spotLon,
      }),
    enabled: expanded,
  });

  return (
    <div className="flex flex-col gap-2">
      <Button
        type="button"
        variant="outline"
        aria-expanded={expanded}
        onClick={() => setExpanded((v) => !v)}
      >
        관심 상가 선택 (선택사항
        {selectedIds.length > 0 ? `, ${selectedIds.length}개 선택됨` : ""})
      </Button>
      {expanded && (
        <div className="flex flex-col gap-2 animate-in fade-in duration-200">
          {isPending && <Skeleton className="h-16 w-full" />}
          {isError && (
            <p role="alert" className="text-sm text-destructive">
              매장 목록을 불러오지 못했습니다.
            </p>
          )}
          {data && (
            <ul className="flex flex-wrap gap-2" aria-label="corridor-store-list">
              {data.stores.map((store) => {
                const selected = selectedIds.includes(store.store_id);
                return (
                  <li key={store.store_id}>
                    <button
                      type="button"
                      aria-pressed={selected}
                      onClick={() => onToggle(store.store_id)}
                      className={cn(
                        badgeVariants({ variant: selected ? "default" : "outline" }),
                        "cursor-pointer transition-transform hover:scale-[1.02] active:scale-[0.98]",
                      )}
                    >
                      {store.name}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
