"use client";

import { ArrowLeft, Share2 } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";

/**
 * Traveler-page-scoped top bar (title + back + share). Deliberately not part
 * of app/layout.tsx: the merchant page has different actions and there is no
 * shared-shell need established yet (SPEC-WEB-004 Section B decision).
 */
export function TravelerTopBar({ onShare }: { onShare: () => void }) {
  const router = useRouter();

  return (
    <div className="flex items-center justify-between gap-3">
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label="뒤로 가기"
        onClick={() => router.back()}
      >
        <ArrowLeft className="size-5" />
      </Button>
      <h1 className="text-base font-semibold tracking-tight">
        BakeRoute Pohang
      </h1>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label="공유하기"
        onClick={onShare}
      >
        <Share2 className="size-5" />
      </Button>
    </div>
  );
}
