import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { daysSince } from "@/lib/date";
import type { Category, RecommendedStop } from "@/lib/types";

const CATEGORY_LABEL: Record<Category, string> = {
  cafe: "Cafe",
  bakery: "Bakery/Cafe",
  bookstore: "Bookstore",
};

/**
 * Renders a single recommended stop.
 *
 * @SPEC:WEB-001-R1 -- displays only store_id, name, eta_walk_min, reason,
 * theme_match, review_score, and a sequence indicator as returned by the
 * API/derived from list order. No other store information (opening hours,
 * menu, review recency, etc.) is invented or hardcoded here (R4).
 *
 * @SPEC:WEB-004 (Section B) -- additionally renders optional fields
 * (image_url, review_count, hours, parking_available, verified,
 * last_verified_at) when the API provides them; each renders independently
 * and is omitted entirely when absent, so no field is ever fabricated.
 */
export function RouteCard({
  stop,
  sequenceNumber,
}: {
  stop: RecommendedStop;
  sequenceNumber: number;
}) {
  return (
    <Card
      data-testid="route-card"
      data-store-id={stop.store_id}
      className="animate-in fade-in slide-in-from-bottom-2 duration-300"
      style={{ animationDelay: `${Math.min(sequenceNumber, 6) * 60}ms` }}
    >
      {stop.image_url && (
        // Demo-only placeholder images (picsum.photos); no next/image
        // precedent in this codebase and not worth a remotePatterns config.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={stop.image_url}
          alt=""
          data-testid="route-card-image"
          className="h-40 w-full object-cover"
        />
      )}
      <CardHeader>
        <CardTitle>
          {sequenceNumber}. {stop.name}
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          {CATEGORY_LABEL[stop.category]}
        </p>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Badge variant="secondary">
            출발지에서 도보 {stop.eta_walk_min}분
          </Badge>
          <Badge variant="secondary">
            별점 {stop.review_score.toFixed(1)}
            {stop.review_count != null ? ` (${stop.review_count})` : ""}
          </Badge>
          {stop.theme_match[0] && (
            <Badge variant="secondary">{stop.theme_match[0]}</Badge>
          )}
          {stop.verified && (
            <Badge variant="outline">
              사장님 확인 정보
              {stop.last_verified_at
                ? ` · ${daysSince(stop.last_verified_at)}일 전 업데이트`
                : ""}
            </Badge>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {stop.hours && <Badge variant="outline">🕐 {stop.hours}</Badge>}
          {stop.parking_available && (
            <Badge variant="outline">P 주차 가능</Badge>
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
                #{tag}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
