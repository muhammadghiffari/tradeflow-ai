import { STATUSES, type Status } from "@/lib/api";
import { CircleCheck, CircleHelp, CircleX, LoaderCircle, PenLine } from "lucide-react";

const LOOK = {
  extracting: [LoaderCircle, ""],
  needs_review: [PenLine, "bg-marker px-1.5"],
  approved: [LoaderCircle, ""],
  submitting: [LoaderCircle, ""],
  uncertain: [CircleHelp, "bg-marker px-1.5"],
  accepted: [CircleCheck, "text-good"],
  rejected: [CircleX, "text-bad"],
  failed: [CircleX, "text-bad"],
} as const;

/** The status of a batch: a sign and words, so that colour is never the only difference. */
export function StatusText({ status }: { status: Status }) {
  const [Icon, look] = LOOK[status];
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold ${look}`}>
      <Icon aria-hidden className={`h-4 w-4 shrink-0 ${Icon === LoaderCircle ? "turning" : ""}`} />
      {STATUSES[status]}
    </span>
  );
}
