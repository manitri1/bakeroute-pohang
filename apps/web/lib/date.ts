/**
 * Small date-diff helpers, kept separate from components so they are
 * independently unit-testable (see lib/date.test.ts).
 */

/**
 * Returns the number of whole days elapsed between `isoDate` (an ISO
 * "YYYY-MM-DD" date string) and now.
 *
 * @SPEC:WEB-004 (Section B) -- used by RouteCard to render "N일 전 업데이트"
 * next to the owner-verified trust badge, computed client-side from the
 * `last_verified_at` field the API returns (no invented recency wording).
 */
export function daysSince(isoDate: string): number {
  return Math.floor((Date.now() - new Date(isoDate).getTime()) / 86_400_000);
}
