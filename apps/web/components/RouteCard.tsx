import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { RecommendedStop } from "@/lib/types";

/**
 * Renders a single recommended stop.
 *
 * @SPEC:WEB-001-R1 — displays only store_id, name, eta_walk_min, reason,
 * theme_match, review_score, and a sequence indicator as returned by the
 * API/derived from list order. No other store information (opening hours,
 * menu, review recency, etc.) is invented or hardcoded here (R4).
 */
export function RouteCard({
  stop,
  sequenceNumber,
}: {
  stop: RecommendedStop;
  sequenceNumber: number;
}) {
  return (
    <Card data-testid="route-card" data-store-id={stop.store_id}>
      <CardHeader>
        <CardTitle>
          {sequenceNumber}. {stop.name}
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Badge variant="secondary">
            출발지에서 도보 {stop.eta_walk_min}분
          </Badge>
          <Badge variant="secondary">
            별점 {stop.review_score.toFixed(1)}
          </Badge>
          {stop.theme_match[0] && (
            <Badge variant="secondary">{stop.theme_match[0]}</Badge>
          )}
        </div>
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
