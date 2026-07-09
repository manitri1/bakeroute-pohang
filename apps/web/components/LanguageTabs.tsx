import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs";
import type { LocalizedRouteCopy, TargetLanguage } from "@/lib/types";

const LANGUAGE_LABEL: Record<TargetLanguage, string> = {
  ko: "한국어",
  en: "English",
  ja: "日本語",
};

/**
 * Tab-switchable display of each language's summary and sns_caption.
 *
 * @SPEC:WEB-001-R3 — renders only `summary`/`sns_caption` fields from the
 * localize API response per language (ko/en/ja). No other content is
 * invented (R4).
 */
export function LanguageTabs({ results }: { results: LocalizedRouteCopy[] }) {
  if (results.length === 0) {
    return null;
  }

  return (
    <Tabs defaultValue={results[0].language} data-testid="language-tabs">
      <TabsList>
        {results.map((copy) => (
          <TabsTrigger key={copy.language} value={copy.language}>
            {LANGUAGE_LABEL[copy.language]}
          </TabsTrigger>
        ))}
      </TabsList>
      {results.map((copy) => (
        <TabsContent
          key={copy.language}
          value={copy.language}
          className="flex flex-col gap-2 pt-3"
        >
          <p className="text-sm text-foreground">{copy.summary}</p>
          <p className="text-sm text-muted-foreground italic">
            {copy.sns_caption}
          </p>
        </TabsContent>
      ))}
    </Tabs>
  );
}
