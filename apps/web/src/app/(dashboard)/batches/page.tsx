"use client";

import { type Batch, STATUSES, api, batchName, errorText } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import Link from "next/link";
import { useEffect, useState } from "react";

export default function BatchesPage() {
  const [batches, setBatches] = useState<Batch[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Batch[]>("/batches").then(setBatches, (reason) => setError(errorText(reason)));
  }, []);

  return (
    <div className="p-8 space-y-6 max-w-5xl mx-auto">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-bold text-slate-100">Declarations</h1>
        <Link
          href="/upload"
          className="rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950"
        >
          Upload documents
        </Link>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-300">
          {error}
        </p>
      )}
      {!batches && !error && <p className="text-sm text-slate-400">Loading</p>}
      {batches?.length === 0 && (
        <p className="text-sm text-slate-400">Nothing here yet. Upload three documents to start.</p>
      )}
      {batches && batches.length > 0 && (
        <table className="w-full text-left text-sm text-slate-300">
          <thead className="border-b border-white/10 text-slate-400">
            <tr>
              <th className="py-2 pr-4 font-medium">Batch</th>
              <th className="py-2 pr-4 font-medium">Status</th>
              <th className="py-2 pr-4 font-medium">Version</th>
              <th className="py-2 pr-4 font-medium">Uploaded</th>
              <th className="py-2 font-medium">Last change</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {batches.map((batch) => (
              <tr key={batch.id}>
                <td className="py-3 pr-4">
                  <Link
                    href={`/batches/${batch.id}`}
                    className="font-mono text-cyan-400 underline underline-offset-2"
                  >
                    {batchName(batch.id)}
                  </Link>
                </td>
                <td className="py-3 pr-4">{STATUSES[batch.status]}</td>
                <td className="py-3 pr-4">{batch.version}</td>
                <td className="py-3 pr-4">{formatDate(batch.created_at)}</td>
                <td className="py-3">{formatDate(batch.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
