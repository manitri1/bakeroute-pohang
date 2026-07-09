import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs";
import type {
  ApprovalStatus,
  OfferingLocalization,
  ReviewReply,
  SnsDraft,
  TargetLanguage,
} from "@/lib/types";

const LANGUAGE_LABEL: Record<TargetLanguage, string> = {
  ko: "한국어",
  en: "English",
  ja: "日本語",
};

const SNS_DRAFT_LABEL: Record<SnsDraft["type"], string> = {
  short_promo: "짧은 홍보",
  seasonal_event: "시즌 이벤트",
  storytelling: "스토리텔링",
};

// @SPEC:WEB-002-R5 — only the literal backend approval_status string is ever
// rendered as the badge label; this map never introduces a "게시됨"/"발송됨"
// (publish/send-complete) synonym.
const STATUS_VARIANT: Record<
  ApprovalStatus,
  "secondary" | "success" | "destructive"
> = {
  pending_owner_review: "secondary",
  approved: "success",
  rejected: "destructive",
};

export interface ApprovalQueueProps {
  /** null when the X-Content-Id response header was missing (R1 exception). */
  contentId: string | null;
  approvalStatus: ApprovalStatus;
  offeringLocalization: OfferingLocalization[];
  snsDrafts: SnsDraft[];
  reviewReplies: ReviewReply[];
  onApprove: () => void;
  onReject: () => void;
  /** True while an approve/reject request is in flight. */
  isSubmitting?: boolean;
}

/**
 * Approval queue preview + approve/reject controls for a single generated
 * merchant-content record.
 *
 * @SPEC:WEB-002-R2 — always previews offering_localization (per language),
 * sns_drafts (3 types), and review_replies, regardless of approval_status.
 * @SPEC:WEB-002-R3 — the approve button invokes `onApprove`; the parent page
 * is responsible for calling POST /api/merchant/content/{id}/approve and
 * updating `approvalStatus` from the response.
 * @SPEC:WEB-002-R4 — mirrors R3 for the reject button / POST .../reject.
 * @SPEC:WEB-002-R5 — the badge renders `approvalStatus` verbatim; no
 * "게시됨"/"발송됨"/publish-complete wording is ever hardcoded anywhere in
 * this component.
 */
export function ApprovalQueue({
  contentId,
  approvalStatus,
  offeringLocalization,
  snsDrafts,
  reviewReplies,
  onApprove,
  onReject,
  isSubmitting = false,
}: ApprovalQueueProps) {
  // @SPEC:WEB-002-R1 — a missing content_id (header extraction failure)
  // disables approve/reject entirely, regardless of approval_status.
  // Once a decision has been made (approvalStatus !== pending), both actions
  // are disabled too (Scenario 2: "승인 버튼은 더 이상 활성 상태로 노출되지 않는다").
  const actionsDisabled =
    contentId === null ||
    approvalStatus !== "pending_owner_review" ||
    isSubmitting;

  return (
    <Card data-testid="approval-queue">
      <CardHeader className="flex flex-row items-center justify-between gap-4">
        <div>
          <CardTitle>승인 대기 콘텐츠</CardTitle>
          <CardDescription>
            생성된 콘텐츠를 검토한 뒤 승인 또는 반려하세요.
          </CardDescription>
        </div>
        <Badge
          data-testid="approval-status-badge"
          variant={STATUS_VARIANT[approvalStatus]}
        >
          {approvalStatus}
        </Badge>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        {contentId === null && (
          <p role="alert" className="text-sm text-destructive">
            content_id를 확인할 수 없어 승인/반려를 진행할 수 없습니다.
          </p>
        )}

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">상품 소개 (언어별)</h3>
          {offeringLocalization.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              생성된 상품 소개가 없습니다.
            </p>
          ) : (
            <Tabs
              defaultValue={offeringLocalization[0].language}
              data-testid="offering-localization-tabs"
            >
              <TabsList>
                {offeringLocalization.map((entry) => (
                  <TabsTrigger key={entry.language} value={entry.language}>
                    {LANGUAGE_LABEL[entry.language]}
                  </TabsTrigger>
                ))}
              </TabsList>
              {offeringLocalization.map((entry) => (
                <TabsContent
                  key={entry.language}
                  value={entry.language}
                  className="flex flex-col gap-2 pt-3"
                >
                  {entry.items.map((item) => (
                    <div key={item.item} className="flex flex-col gap-0.5">
                      <p className="text-sm font-medium">{item.item}</p>
                      <p className="text-sm text-muted-foreground">
                        {item.description}
                      </p>
                    </div>
                  ))}
                </TabsContent>
              ))}
            </Tabs>
          )}
        </section>

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">SNS 초안 (3종)</h3>
          <ul className="flex flex-col gap-2" aria-label="sns-drafts">
            {snsDrafts.map((draft, index) => (
              <li
                key={`${draft.type}-${index}`}
                className="rounded-lg border border-border p-3"
              >
                <p className="text-xs font-medium text-muted-foreground">
                  {SNS_DRAFT_LABEL[draft.type]}
                </p>
                <p className="text-sm">{draft.text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">리뷰 답글</h3>
          <ul className="flex flex-col gap-2" aria-label="review-replies">
            {reviewReplies.map((reply) => (
              <li
                key={reply.review_ref}
                className="rounded-lg border border-border p-3"
              >
                <p className="text-xs font-medium text-muted-foreground">
                  {reply.review_ref}
                </p>
                <p className="text-sm">{reply.reply}</p>
              </li>
            ))}
          </ul>
        </section>

        <div className="flex gap-3">
          <Button type="button" onClick={onApprove} disabled={actionsDisabled}>
            승인
          </Button>
          <Button
            type="button"
            variant="destructive"
            onClick={onReject}
            disabled={actionsDisabled}
          >
            반려
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
