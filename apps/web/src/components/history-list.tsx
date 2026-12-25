"use client";

import { ErrorMessage } from "@/components/message";
import {
  DOC_TYPES,
  FIELD_STATUS,
  STATUSES,
  api,
  batchName,
  errorText,
  fieldName,
  formatDate,
} from "@/lib/api";
import Link from "next/link";
import { useEffect, useState } from "react";

type Data = Record<string, unknown>;

interface Row {
  id: number;
  at: string;
  actor: string;
  action: string;
  batch_id: string | null;
  before: Data | null;
  after: Data | null;
}

const PAGE = 100;

const ACTIONS: Record<string, string> = {
  "batch.created": "Documents uploaded",
  "extraction.finished": "Documents read",
  "extraction.failed": "Documents could not be read",
  "field.edited": "Field changed",
  "field.confirmed": "Field confirmed",
  "review.approved": "Approved",
  "review.cancelled": "Approval cancelled",
  "submission.attempt": "Sent to the simulator",
  "submission.no_answer": "No clear answer from the simulator",
  "submission.received": "Received by the simulator",
  "submission.accepted": "Accepted by the simulator",
  "submission.rejected": "Rejected by the simulator",
  "submission.uncertain": "Result not known",
  "submission.failed": "Submission failed",
  "submission.retried": "Submission started again",
  "sign_in.failed": "Wrong password",
  "sign_in.locked": "Account locked after wrong passwords",
  "user.created": "User added",
};

const WORDS: Record<string, string> = { ...DOC_TYPES, ...FIELD_STATUS, ...STATUSES };

function words(key: string, value: unknown): string {
  if (value === null || value === "") return "empty";
  if (Array.isArray(value)) return value.join(", ");
  const text = String(value);
  if (key === "key") return fieldName(text);
  return key === "status" || key === "doc_type" ? (WORDS[text] ?? text) : text;
}

/** What changed, with the old value struck out; what stayed the same is shown once. */
function Changes({ before, after }: { before: Data | null; after: Data | null }) {
  const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])];
  return (
    <dl className="grid gap-x-4 text-sm sm:grid-cols-[11rem_minmax(0,1fr)]">
      {keys.map((key) => {
        const [old, now] = [before?.[key], after?.[key]];
        const same = JSON.stringify(old) === JSON.stringify(now);
        if (now === null && old === undefined) return null; // nothing was there, and nothing is
        const nested = [old, now].flat().some((one) => one !== null && typeof one === "object");
        return (
          <div key={key} className="contents">
            <dt className="text-ink-soft">{key === "key" ? "Field" : fieldName(key)}</dt>
            <dd className="mb-1 min-w-0 break-words sm:mb-0">
              {nested ? (
                <details>
                  <summary className="cursor-pointer text-stamp underline underline-offset-2">
                    Show
                  </summary>
                  <pre className="whitespace-pre-wrap break-all font-sans text-xs">
                    {JSON.stringify(
                      same || old === undefined ? now : { before: old, after: now },
                      null,
                      2,
                    )}
                  </pre>
                </details>
              ) : (
                <>
                  {old !== undefined && !same && (
                    <>
                      <span className="sr-only">before: </span>
                      <del className="text-ink-soft">{words(key, old)}</del>{" "}
                    </>
                  )}
                  {now !== undefined && (
                    <>
                      {old !== undefined && !same && <span className="sr-only">after: </span>}
                      {words(key, now)}
                    </>
                  )}
                </>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

/** The history at `path`, newest first. */
export function HistoryList({ path, showBatch = false }: { path: string; showBatch?: boolean }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let left = false;
    api<Row[]>(`${path}?limit=${PAGE}`)
      .then((found) => {
        if (left) return;
        setRows(found);
        setMore(found.length === PAGE);
      })
      .catch((reason) => !left && setError(errorText(reason)));
    return () => {
      left = true;
    };
  }, [path]);

  const older = async () => {
    if (!rows) return;
    try {
      const found = await api<Row[]>(
        `${path}?limit=${PAGE}&older_than=${rows[rows.length - 1].id}`,
      );
      setRows([...rows, ...found]);
      setMore(found.length === PAGE);
      setError("");
    } catch (reason) {
      setError(errorText(reason));
    }
  };

  return (
    <div className="space-y-3">
      <ErrorMessage>{error}</ErrorMessage>
      {!rows && !error && <p>Loading</p>}
      {rows?.length === 0 && <p>Nothing has happened yet.</p>}
      {rows && rows.length > 0 && (
        <ol className="sheet divide-y divide-line">
          {rows.map((row) => (
            <li
              key={row.id}
              className="grid gap-x-6 gap-y-1 px-4 py-3 md:grid-cols-[14rem_minmax(0,1fr)]"
            >
              <div className="min-w-0">
                <p className="font-semibold">{ACTIONS[row.action] ?? row.action}</p>
                <p className="break-words text-sm text-ink-soft">
                  {row.actor === "worker" ? "TradeFlow" : row.actor}
                </p>
                <p className="text-sm text-ink-soft">
                  <time dateTime={row.at}>{formatDate(row.at)}</time>
                </p>
                {showBatch && row.batch_id && (
                  <p className="text-sm">
                    <Link href={`/batches/${row.batch_id}`}>
                      Declaration {batchName(row.batch_id)}
                    </Link>
                  </p>
                )}
              </div>
              <Changes before={row.before} after={row.after} />
            </li>
          ))}
        </ol>
      )}
      {more && (
        <button type="button" onClick={older} className="btn">
          Show older
        </button>
      )}
    </div>
  );
}
