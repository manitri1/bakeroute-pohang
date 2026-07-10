import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

/**
 * Renders the trip origin as the fixed "1." card ahead of the recommended
 * stops. Kept as a separate component from RouteCard rather than an
 * `isOrigin` flag: none of RouteCard's fields (walk time, rating, theme
 * tags, photo, hours) apply to the origin itself, so branching inside
 * RouteCard would add more conditionals than it would save.
 *
 * `proximityLabel` is frontend-only static copy sourced from
 * SPOT_OPTIONS[].nearbyLabel in app/traveler/page.tsx -- not API data --
 * kept explicit here to avoid it being mistaken for backend-sourced detail.
 */
export function OriginCard({
  label,
  proximityLabel,
}: {
  label: string;
  proximityLabel: string;
}) {
  return (
    <Card
      data-testid="origin-card"
      className="animate-in fade-in slide-in-from-bottom-2 duration-300"
    >
      <CardHeader>
        <CardTitle>1. {label}</CardTitle>
        <p className="text-xs text-muted-foreground">Landmark</p>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Badge variant="outline">출발지</Badge>
          <Badge variant="secondary">{proximityLabel}</Badge>
        </div>
      </CardHeader>
      <CardContent>
        <p className="text-sm text-foreground">동선의 출발 지점입니다.</p>
      </CardContent>
    </Card>
  );
}
