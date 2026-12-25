import type { Review } from "@/lib/api";
import { formatDate } from "@/lib/utils";

export function ApprovalNote({ review }: { review: Review | null }) {
  if (!review) return <p className="text-sm text-slate-400">Not approved yet.</p>;
  return (
    <div className="space-y-1 text-sm text-slate-300">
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
      <p className="break-all font-mono text-xs text-slate-400">
        SHA-256 of the approved data: {review.data_sha256}
      </p>
    </div>
  );
}
