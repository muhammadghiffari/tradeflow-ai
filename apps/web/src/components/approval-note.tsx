import { type Review, formatDate } from "@/lib/api";

export function ApprovalNote({ review }: { review: Review | null }) {
  if (!review) return <p className="text-sm text-ink-soft">Not approved yet.</p>;
  return (
    <div className="space-y-1 text-sm">
      <p>
        Version {review.version} was approved by {review.approved_by} on{" "}
        {formatDate(review.approved_at)}.
      </p>
      {review.cancelled_at && (
        <p>
          That approval was cancelled by a later change on {formatDate(review.cancelled_at)}. The
          new version needs its own approval.
        </p>
      )}
      <p className="break-all text-xs text-ink-soft">
        SHA-256 of the approved data: {review.data_sha256}
      </p>
    </div>
  );
}
