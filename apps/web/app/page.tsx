import Link from "next/link";

/**
 * Minimal landing page: two links to the traveler screen (SPEC-WEB-001) and
 * the merchant screen (SPEC-WEB-002).
 */
export default function Home() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-8 bg-zinc-50 px-6 py-24 dark:bg-black">
      <div className="flex flex-col items-center gap-2 text-center">
        <h1 className="text-3xl font-semibold tracking-tight text-black dark:text-zinc-50">
          BakeRoute Pohang
        </h1>
        <p className="max-w-md text-zinc-600 dark:text-zinc-400">
          포항 여행자를 위한 동선 추천과 다국어 소개 서비스
        </p>
      </div>
      <div className="flex flex-col gap-4 sm:flex-row">
        <Link
          href="/traveler"
          className="flex h-12 items-center justify-center rounded-full bg-foreground px-8 text-background transition-colors hover:bg-[#383838] dark:hover:bg-[#ccc]"
        >
          여행객 화면
        </Link>
        <Link
          href="/merchant"
          className="flex h-12 items-center justify-center rounded-full border border-solid border-black/[.08] px-8 transition-colors hover:border-transparent hover:bg-black/[.04] dark:border-white/[.145] dark:hover:bg-[#1a1a1a]"
        >
          소상공인 화면
        </Link>
      </div>
    </div>
  );
}
