import { describe, expect, it, vi } from "vitest";

import { daysSince } from "./date";

describe("daysSince", () => {
  it("returns 0 for the current date", () => {
    const now = new Date("2026-07-09T12:00:00.000Z");
    vi.setSystemTime(now);

    expect(daysSince("2026-07-09")).toBe(0);

    vi.useRealTimers();
  });

  it("returns 1 for a date exactly one day earlier", () => {
    const now = new Date("2026-07-09T00:00:00.000Z");
    vi.setSystemTime(now);

    expect(daysSince("2026-07-08")).toBe(1);

    vi.useRealTimers();
  });

  it("returns a larger count for dates further in the past", () => {
    const now = new Date("2026-07-09T00:00:00.000Z");
    vi.setSystemTime(now);

    expect(daysSince("2026-06-15")).toBe(24);

    vi.useRealTimers();
  });
});
