"use client";

import { api, batchName, errorText, fieldName } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import Link from "next/link";
import { useEffect, useState } from "react";

interface Row {
  id: number;
  at: string;
  actor: string;
  action: string;
  batch_id: string | null;
  before: unknown;
  after: unknown;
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
  "submission.attempt": "Sent to customs",
  "submission.no_answer": "No clear answer from customs",
  "submission.received": "Received by customs",
  "submission.accepted": "Accepted by customs",
  "submission.rejected": "Rejected by customs",
  "submission.uncertain": "Result not known",
  "submission.failed": "Submission failed",
  "submission.retried": "Submission started again",
  "sign_in.failed": "Wrong password",
  "sign_in.locked": "Account locked after wrong passwords",
  "user.created": "User created",
};

function Content({ data }: { data: unknown }) {
  if (data === null) return <span className="text-slate-500">Nothing</span>;
  if (typeof data !== "object") return <>{String(data)}</>;
  return (
    <ul className="space-y-1 break-words">
      {Object.entries(data).map(([key, value]) => {
        const nested = value !== null && typeof value === "object";
        const long = nested && !(Array.isArray(value) && value.every((v) => typeof v !== "object"));
        return (
          <li key={key}>
            {long ? (
              <details>
                <summary className="cursor-pointer">{fieldName(key)}</summary>
                <pre className="whitespace-pre-wrap break-all text-xs">
                  {JSON.stringify(value, null, 2)}
                </pre>
              </details>
            ) : (
              <>
                <span className="text-slate-400">{fieldName(key)}:</span>{" "}
                {value === null ? "empty" : nested ? (value as unknown[]).join(", ") : String(value)}
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The history at `path`, newest first. */
export function HistoryTable({ path, showBatch = false }: { path: string; showBatch?: boolean }) {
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
      const found = await api<Row[]>(`${path}?limit=${PAGE}&older_than=${rows[rows.length - 1].id}`);
      setRows([...rows, ...found]);
      setMore(found.length === PAGE);
      setError("");
    } catch (reason) {
      setError(errorText(reason));
    }
  };

  return (
    <div className="space-y-3 text-sm text-slate-300">
      {error && (
        <p role="alert" className="text-red-300">
          {error}
        </p>
      )}
      {!rows && !error && <p className="text-slate-400">Loading</p>}
      {rows?.length === 0 && <p className="text-slate-400">Nothing has happened yet.</p>}
      {rows && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left align-top">
            <thead className="text-slate-400">
              <tr>
                {["When", "Who", "What", ...(showBatch ? ["Batch"] : []), "Before", "After"].map((name) => (
                  <th key={name} scope="col" className="py-2 pr-4 font-medium">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-white/10 align-top">
                  <td className="whitespace-nowrap py-2 pr-4">{formatDate(row.at)}</td>
                  <td className="py-2 pr-4">{row.actor}</td>
                  <td className="py-2 pr-4">{ACTIONS[row.action] ?? row.action}</td>
                  {showBatch && (
                    <td className="py-2 pr-4">
                      {row.batch_id && (
                        <Link
                          href={`/batches/${row.batch_id}`}
                          className="text-cyan-400 underline underline-offset-2"
                        >
                          {batchName(row.batch_id)}
                        </Link>
                      )}
                    </td>
                  )}
                  <td className="py-2 pr-4">
                    <Content data={row.before} />
                  </td>
                  <td className="py-2">
                    <Content data={row.after} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {more && (
        <button
          type="button"
          onClick={older}
          className="rounded-lg border border-white/20 px-3 py-1.5 text-slate-200 hover:bg-white/10"
        >
          Show older
        </button>
      )}
    </div>
  );
}
