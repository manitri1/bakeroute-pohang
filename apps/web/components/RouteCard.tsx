import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { RecommendedStop } from "@/lib/types";

/**
 * Renders a single recommended stop.
 *
 * @SPEC:WEB-001-R1 — displays only store_id, name, eta_walk_min, reason, and
 * theme_match as returned by the API. No other store information (opening
 * hours, menu, etc.) is invented or hardcoded here (R4).
 */
export function RouteCard({ stop }: { stop: RecommendedStop }) {
  return (
    <Card data-testid="route-card" data-store-id={stop.store_id}>
      <CardHeader>
        <CardTitle>{stop.name}</CardTitle>
        <CardDescription>
          도보 {stop.eta_walk_min}분 · ID: {stop.store_id}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <p className="text-sm text-foreground">{stop.reason}</p>
        {stop.theme_match.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="theme-match">
            {stop.theme_match.map((tag) => (
              <li
                key={tag}
                className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground"
              >
                {tag}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
