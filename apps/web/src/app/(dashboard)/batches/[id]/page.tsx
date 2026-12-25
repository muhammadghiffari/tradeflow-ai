"use client";

import { ApprovalNote } from "@/components/approval-note";
import { HistoryTable } from "@/components/history-table";
import {
  type Batch,
  CAN_EDIT,
  DOC_TYPES,
  type Review,
  STATUSES,
  type Submission,
  api,
  batchName,
  errorText,
} from "@/lib/api";
import { formatDate } from "@/lib/utils";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

export default function BatchPage() {
  const { id } = useParams<{ id: string }>();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [error, setError] = useState("");
  const [round, setRound] = useState(0); // a new number loads again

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
        if (["extracting", "approved", "submitting"].includes(found.status)) {
          timer = setTimeout(load, 2000);
        }
      } catch (reason) {
        if (!left) setError(errorText(reason));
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

  return (
    <div className="p-8 space-y-6 max-w-5xl mx-auto">
      <h1 className="text-2xl font-bold text-slate-100">Batch {batchName(id)}</h1>
      {error && (
        <p role="alert" className="text-sm text-red-300">
          {error}
        </p>
      )}
      {!batch && !error && <p className="text-sm text-slate-400">Loading</p>}
      {batch && (
        <>
          <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-sm text-slate-300">
            <dt className="text-slate-400">Status</dt>
            <dd aria-live="polite">{STATUSES[batch.status]}</dd>
            <dt className="text-slate-400">Version</dt>
            <dd>{batch.version}</dd>
            <dt className="text-slate-400">Uploaded</dt>
            <dd>{formatDate(batch.created_at)}</dd>
          </dl>
          <ApprovalNote review={review} />
          {submission && (
            <section className="space-y-2 text-sm text-slate-300">
              <h2 className="font-semibold text-slate-200">Submission of version {submission.version}</h2>
              <p>
                Application number (AJU): <span className="font-mono">{submission.aju}</span>
              </p>
              {submission.reference && <p>Customs reference: {submission.reference}</p>}
              {submission.reason && <p aria-live="polite">{submission.reason}</p>}
              {(batch.status === "uncertain" || batch.status === "failed") && (
                <button
                  type="button"
                  onClick={tryAgain}
                  className="rounded-lg border border-white/20 px-3 py-1.5 text-slate-200 hover:bg-white/10"
                >
                  Try again
                </button>
              )}
            </section>
          )}
          <section className="space-y-2">
            <h2 className="font-semibold text-slate-200">Documents</h2>
            <ul className="space-y-1 text-sm text-slate-300">
              {batch.documents.map((document) => (
                <li key={document.id}>
                  {DOC_TYPES[document.doc_type]}:{" "}
                  <a
                    href={`/api/batches/${batch.id}/documents/${document.id}/file`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-cyan-400 underline underline-offset-2"
                  >
                    {document.filename}
                  </a>
                </li>
              ))}
            </ul>
          </section>
          {batch.status !== "extracting" && (
            <Link
              href={`/review/${batch.id}`}
              className="inline-block rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950"
            >
              {CAN_EDIT.includes(batch.status) ? "Check and approve" : "See the data"}
            </Link>
          )}
          <section className="space-y-2">
            <h2 className="font-semibold text-slate-200">History</h2>
            {/* the key loads it again after every change */}
            <HistoryTable
              key={`${batch.status} ${batch.version} ${submission?.updated_at}`}
              path={`/batches/${id}/history`}
            />
          </section>
        </>
      )}
    </div>
  );
}
