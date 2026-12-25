"use client";

import { ApprovalNote } from "@/components/approval-note";
import { HistoryList } from "@/components/history-list";
import { ErrorMessage } from "@/components/message";
import { StatusText } from "@/components/status";
import {
  ApiError,
  type Batch,
  CAN_EDIT,
  DOC_TYPES,
  MOVING,
  type Review,
  type Status,
  type Submission,
  api,
  batchName,
  errorText,
  formatDate,
  papersOf,
} from "@/lib/api";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

const NEXT: Record<Exclude<Status, "uncertain">, string> = {
  extracting: "The three documents are being read. This page changes by itself when that is done.",
  needs_review:
    "Compare the marked values with the documents, then approve. Nothing is sent before that.",
  approved: "The approved data is about to be sent to the simulator.",
  submitting: "The simulator is checking the declaration. This page changes by itself.",
  accepted: "The simulator accepted the declaration. The data cannot be changed any more.",
  rejected:
    "Correct the data and approve it again. The corrected version is sent as a new declaration.",
  failed:
    "The simulator does not have this declaration. Try again to send the same data, or correct it first.",
};

export default function BatchPage() {
  const { id } = useParams<{ id: string }>();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [error, setError] = useState("");
  const [round, setRound] = useState(0); // a new number loads again

  // biome-ignore lint/correctness/useExhaustiveDependencies: `round` starts it again
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let left = false;
    const load = async () => {
      try {
        const found = await api<Batch>(`/batches/${id}`);
        const [approval, sent] = await Promise.all([
          api<Review | null>(`/batches/${id}/review`),
          api<Submission | null>(`/batches/${id}/submission`),
        ]);
        if (left) return;
        setBatch(found);
        setReview(approval);
        setSubmission(sent);
        setError("");
        if (MOVING.includes(found.status)) timer = setTimeout(load, 2000);
      } catch (reason) {
        if (left) return;
        setError(errorText(reason));
        // asking again does not help when the API refused, for example an unknown declaration
        if (!(reason instanceof ApiError && reason.status < 500)) timer = setTimeout(load, 5000);
      }
    };
    load();
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [id, round]);

  const tryAgain = async () => {
    try {
      await api(`/batches/${id}/submission/retry`, "POST", { version: batch?.version });
      setRound(round + 1);
    } catch (reason) {
      setError(errorText(reason));
    }
  };

  // an older submission says nothing about a newer version
  const current = submission && submission.version === batch?.version ? submission : null;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-8 p-4 py-8">
      <title>{`Declaration ${batchName(id)} - TradeFlow`}</title>
      <h1>Declaration {batchName(id)}</h1>
      <ErrorMessage>{error}</ErrorMessage>
      {!batch && !error && <p>Loading</p>}
      {batch && (
        <>
          <section aria-label="Status" className="sheet space-y-4 p-6">
            {/* biome-ignore lint/a11y/useSemanticElements: <output> may not hold paragraphs */}
            <div role="status" className="space-y-2">
              <p className="text-2xl [font-stretch:85%]">
                <StatusText status={batch.status} />
              </p>
              {batch.status === "uncertain" ? (
                <p className="max-w-[70ch]">
                  {current?.status === "received"
                    ? "The simulator, which stands in for customs, has this declaration but gave no result. “Try again” only asks for the result; nothing is sent a second time."
                    : "The simulator, which stands in for customs, may already have this declaration. “Try again” sends the same data with the same application number, so it cannot count twice."}{" "}
                  Until the result is known, the data cannot be changed.
                </p>
              ) : (
                <p className="max-w-[70ch]">{NEXT[batch.status]}</p>
              )}
              {current?.reason && (
                <div
                  className={`border-l-4 pl-3 ${batch.status === "rejected" ? "border-bad" : "border-edge"}`}
                >
                  <p className="text-sm text-ink-soft">
                    {batch.status === "rejected"
                      ? "Reason given by the simulator"
                      : "What happened"}
                  </p>
                  <p className="font-semibold">{current.reason}</p>
                </div>
              )}
            </div>
            <div className="flex flex-wrap gap-3 empty:hidden">
              {["uncertain", "failed"].includes(batch.status) && (
                <button type="button" onClick={tryAgain} className="btn btn-primary">
                  Try again
                </button>
              )}
              {batch.status !== "extracting" && (
                <Link
                  href={`/batches/${batch.id}/review`}
                  className={`btn ${["needs_review", "rejected"].includes(batch.status) ? "btn-primary" : ""}`}
                >
                  {batch.status === "needs_review"
                    ? "Check and approve"
                    : CAN_EDIT.includes(batch.status)
                      ? "Correct the data"
                      : "See the data"}
                </Link>
              )}
            </div>
          </section>

          <div className="grid gap-8 md:grid-cols-2">
            <section className="space-y-3">
              <h2>Documents</h2>
              <ul className="space-y-2">
                {papersOf(batch).map((document) => (
                  <li key={document.id} className={`paper-${document.doc_type} px-3 py-2`}>
                    <p className="text-sm">{DOC_TYPES[document.doc_type]}</p>
                    <a
                      href={`/api/batches/${batch.id}/documents/${document.id}/file`}
                      target="_blank"
                      rel="noreferrer"
                      className="break-all font-semibold"
                    >
                      {document.filename}
                      <span className="sr-only"> (opens in a new tab)</span>
                    </a>
                    {document.warning && (
                      <p className="mt-1 text-sm font-medium text-bad">{document.warning}</p>
                    )}
                  </li>
                ))}
              </ul>
              <p className="text-sm text-ink-soft">
                Uploaded {formatDate(batch.created_at)}, Jakarta time
              </p>
            </section>
            <section className="space-y-3">
              <h2>Approval</h2>
              {batch.version > 0 && (
                <p className="text-sm">The data is now at version {batch.version}.</p>
              )}
              <ApprovalNote review={review} />
              {submission && (
                <dl className="space-y-1 text-sm">
                  <div>
                    <dt className="inline text-ink-soft">
                      Application number (AJU) of version {submission.version}:{" "}
                    </dt>
                    <dd className="inline font-semibold">{submission.aju}</dd>
                  </div>
                  {submission.reference && (
                    <div>
                      <dt className="inline text-ink-soft">Reference from the simulator: </dt>
                      <dd className="inline break-all font-semibold">{submission.reference}</dd>
                    </div>
                  )}
                </dl>
              )}
            </section>
          </div>

          <section className="space-y-3">
            <h2>History</h2>
            {/* the key loads it again after every change */}
            <HistoryList
              key={`${batch.status} ${batch.version} ${submission?.updated_at}`}
              path={`/batches/${id}/history`}
            />
          </section>
        </>
      )}
    </div>
  );
}
