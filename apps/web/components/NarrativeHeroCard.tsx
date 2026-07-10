import { Sparkles } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";

/**
 * Lavender/violet "journey summary" hero card, additive to (not a
 * replacement for) the existing LanguageTabs narrative block.
 *
 * The `summary` text is free-form LLM output (see
 * @SPEC:WEB-001-R3/LocalizedRouteCopy.summary); the destination name inside
 * it is intentionally left unhighlighted -- there is no structured field to
 * isolate it safely, and substring-matching against store names risks
 * visual corruption on edge cases.
 */
export function NarrativeHeroCard({ summary }: { summary: string }) {
  return (
    <Card className="animate-in fade-in duration-500 border-violet-200 bg-violet-50 dark:border-violet-900 dark:bg-violet-950/40">
      <CardContent className="flex flex-row items-start gap-3">
        <Sparkles className="mt-0.5 size-5 shrink-0 text-violet-500" />
        <p className="text-sm leading-relaxed text-violet-950 dark:text-violet-100">
          {summary}
        </p>
      </CardContent>
    </Card>
  );
}
