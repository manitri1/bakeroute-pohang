"use client";

import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { ApprovalQueue } from "@/components/ApprovalQueue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  approveContent,
  generateMerchantContent,
  rejectContent,
} from "@/lib/api-client";
import type {
  ApprovalStatus,
  Category,
  MerchantContentRequest,
  MerchantContentResponse,
  TargetLanguage,
} from "@/lib/types";

const BUSINESS_TYPE_OPTIONS: Array<{ value: Category; label: string }> = [
  { value: "bakery", label: "베이커리" },
  { value: "cafe", label: "카페" },
  { value: "bookstore", label: "서점" },
];

const LANGUAGE_OPTIONS: Array<{ value: TargetLanguage; label: string }> = [
  { value: "ko", label: "한국어" },
  { value: "en", label: "English" },
  { value: "ja", label: "日本語" },
];

interface MerchantFormState {
  store_id: string;
  name: string;
  business_type: Category;
  offering_item: string;
  offering_features: string;
  brand_tone: string;
  target_languages: TargetLanguage[];
}

const INITIAL_FORM: MerchantFormState = {
  store_id: "",
  name: "",
  business_type: BUSINESS_TYPE_OPTIONS[0].value,
  offering_item: "",
  offering_features: "",
  brand_tone: "",
  target_languages: ["ko", "en", "ja"],
};

/**
 * Merchant approval-queue screen (SPEC-WEB-002): a content-generation form
 * followed by an ApprovalQueue preview with approve/reject controls.
 *
 * This is a single-session, single-record flow (spec.md 1): the backend has
 * no GET list endpoint for pending approvals, so there is no persisted
 * multi-record queue to browse. content_id/approval_status live only in
 * this component state and are lost on refresh (documented scope
 * limitation, plan.md 3).
 *
 * SPEC:WEB-002-R1 -- submits POST /api/merchant/generate-content and stores
 * the X-Content-Id response header value as content_id state. When the
 * header is missing, content_id stays null; ApprovalQueue reads that
 * and disables approve/reject while showing a warning.
 */
export default function MerchantPage() {
  const [form, setForm] = useState<MerchantFormState>(INITIAL_FORM);
  const [content, setContent] = useState<MerchantContentResponse | null>(
    null,
  );
  const [contentId, setContentId] = useState<string | null>(null);
  const [approvalStatus, setApprovalStatus] =
    useState<ApprovalStatus>("pending_owner_review");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const generateMutation = useMutation({
    mutationFn: (req: MerchantContentRequest) => generateMerchantContent(req),
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) => approveContent(id),
  });

  const rejectMutation = useMutation({
    mutationFn: (id: string) => rejectContent(id),
  });

  const isGenerating = generateMutation.isPending;
  const isSubmittingDecision =
    approveMutation.isPending || rejectMutation.isPending;

  function toggleLanguage(language: TargetLanguage) {
    setForm((prev) => {
      const has = prev.target_languages.includes(language);
      const target_languages = has
        ? prev.target_languages.filter((lang) => lang !== language)
        : [...prev.target_languages, language];
      return { ...prev, target_languages };
    });
  }

  // ApiError extends Error, so a single instanceof Error check covers both.
  function extractErrorMessage(error: unknown, fallback: string): string {
    if (error instanceof Error) {
      return error.message;
    }
    return fallback;
  }

  // SPEC:WEB-002-R1
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setContent(null);
    setContentId(null);

    const request: MerchantContentRequest = {
      merchant_profile: {
        store_id: form.store_id,
        name: form.name,
        business_type: form.business_type,
        // offering_item is a required form field, so this always yields
        // exactly one offering.
        offerings: [
          {
            item: form.offering_item,
            features: form.offering_features
              .split(",")
              .map((feature) => feature.trim())
              .filter((feature) => feature.length > 0),
          },
        ],
      },
      brand_tone: form.brand_tone,
      target_languages: form.target_languages,
    };

    try {
      const { data, contentId: newContentId } =
        await generateMutation.mutateAsync(request);
      setContent(data);
      setContentId(newContentId);
      setApprovalStatus(data.approval_status);
    } catch (error) {
      setErrorMessage(extractErrorMessage(error, "요청 중 오류가 발생했습니다."));
    }
  }

  // SPEC:WEB-002-R3
  async function handleApprove() {
    if (contentId === null) {
      return;
    }
    try {
      const record = await approveMutation.mutateAsync(contentId);
      setApprovalStatus(record.approval_status);
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "승인 처리 중 오류가 발생했습니다."),
      );
    }
  }

  // SPEC:WEB-002-R4
  async function handleReject() {
    if (contentId === null) {
      return;
    }
    try {
      const record = await rejectMutation.mutateAsync(contentId);
      setApprovalStatus(record.approval_status);
    } catch (error) {
      setErrorMessage(
        extractErrorMessage(error, "반려 처리 중 오류가 발생했습니다."),
      );
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-8 px-6 py-12">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">
          소상공인 콘텐츠 생성 및 승인
        </h1>
        <p className="text-sm text-muted-foreground">
          매장 정보를 입력해 다국어 소개, SNS 초안, 리뷰 답글을 생성하고 검토
          후 승인/반려하세요.
        </p>
      </div>

      <form
        className="flex flex-col gap-4"
        onSubmit={handleSubmit}
        aria-label="merchant-content-form"
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="store_id">매장 ID</Label>
          <Input
            id="store_id"
            name="store_id"
            required
            value={form.store_id}
            onChange={(e) =>
              setForm((prev) => ({ ...prev, store_id: e.target.value }))
            }
            placeholder="예: store-001"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="name">매장 이름</Label>
          <Input
            id="name"
            name="name"
            required
            value={form.name}
            onChange={(e) =>
              setForm((prev) => ({ ...prev, name: e.target.value }))
            }
            placeholder="예: 영일대 베이커리"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="business_type">업종</Label>
          <Select
            value={form.business_type}
            onValueChange={(value) =>
              setForm((prev) => ({
                ...prev,
                business_type: value as Category,
              }))
            }
          >
            <SelectTrigger id="business_type" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {BUSINESS_TYPE_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="offering_item">대표 상품명</Label>
          <Input
            id="offering_item"
            name="offering_item"
            required
            value={form.offering_item}
            onChange={(e) =>
              setForm((prev) => ({ ...prev, offering_item: e.target.value }))
            }
            placeholder="예: 소금빵"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="offering_features">상품 특징 (쉼표로 구분)</Label>
          <Input
            id="offering_features"
            name="offering_features"
            value={form.offering_features}
            onChange={(e) =>
              setForm((prev) => ({
                ...prev,
                offering_features: e.target.value,
              }))
            }
            placeholder="예: 겉바속촉, 매일 아침 굽는 빵"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="brand_tone">브랜드 톤</Label>
          <Input
            id="brand_tone"
            name="brand_tone"
            required
            value={form.brand_tone}
            onChange={(e) =>
              setForm((prev) => ({ ...prev, brand_tone: e.target.value }))
            }
            placeholder="예: 따뜻하고 친근한"
          />
        </div>

        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-sm leading-none font-medium">
            생성 언어
          </legend>
          <div className="flex gap-4">
            {LANGUAGE_OPTIONS.map((option) => (
              <label
                key={option.value}
                className="flex items-center gap-1.5 text-sm"
              >
                <input
                  type="checkbox"
                  checked={form.target_languages.includes(option.value)}
                  onChange={() => toggleLanguage(option.value)}
                />
                {option.label}
              </label>
            ))}
          </div>
        </fieldset>

        <Button type="submit" disabled={isGenerating}>
          {isGenerating ? "콘텐츠를 생성하는 중..." : "콘텐츠 생성"}
        </Button>
      </form>

      {isGenerating && (
        <div role="status" aria-live="polite" className="flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">
            콘텐츠를 생성하는 중입니다...
          </p>
          <Skeleton className="h-24 w-full" />
        </div>
      )}

      {errorMessage && (
        <p role="alert" className="text-sm text-destructive">
          {errorMessage}
        </p>
      )}

      {!isGenerating && content && (
        <ApprovalQueue
          contentId={contentId}
          approvalStatus={approvalStatus}
          offeringLocalization={content.offering_localization}
          snsDrafts={content.sns_drafts}
          reviewReplies={content.review_replies}
          onApprove={handleApprove}
          onReject={handleReject}
          isSubmitting={isSubmittingDecision}
        />
      )}
    </div>
  );
}
