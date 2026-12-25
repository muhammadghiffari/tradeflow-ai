"use client";

import { ErrorMessage } from "@/components/message";
import { StatusText } from "@/components/status";
import { type Batch, MOVING, api, batchName, errorText, formatDate, papersOf } from "@/lib/api";
import Link from "next/link";
import { useEffect, useState } from "react";

export default function BatchesPage() {
  const [batches, setBatches] = useState<Batch[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let left = false;
    const load = async () => {
      try {
        const found = await api<Batch[]>("/batches");
        if (left) return;
        setBatches(found);
        setError("");
        if (found.some((batch) => MOVING.includes(batch.status))) timer = setTimeout(load, 3000);
      } catch (reason) {
        if (!left) setError(errorText(reason));
      }
    };
    load();
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, []);

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 p-4 py-8">
      <title>Declarations - TradeFlow</title>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1>Declarations</h1>
        <Link href="/upload" className="btn btn-primary">
          Upload documents
        </Link>
      </div>
      <ErrorMessage>{error}</ErrorMessage>
      {!batches && !error && <p>Loading</p>}
      {batches?.length === 0 && (
        <div className="sheet space-y-2 p-6">
          <h2>No declarations yet</h2>
          <p>
            Upload a bill of lading, a packing list and an invoice of one shipment. You check what
            was read before anything is sent.
          </p>
        </div>
      )}
      {batches && batches.length > 0 && (
        <table className="sheet w-full border-collapse text-left">
          <thead className="border-b border-line text-sm">
            <tr>
              <th scope="col" className="px-4 py-2">
                Declaration
              </th>
              <th scope="col" className="px-4 py-2">
                Status
              </th>
              <th scope="col" className="hidden px-4 py-2 sm:table-cell">
                Uploaded
              </th>
              <th scope="col" className="hidden px-4 py-2 md:table-cell">
                Last change
              </th>
            </tr>
          </thead>
          <tbody>
            {batches.map((batch) => (
              <tr key={batch.id} className="border-b border-line align-top last:border-0">
                <td className="px-4 py-3">
                  <Link href={`/batches/${batch.id}`} className="font-semibold">
                    {batchName(batch.id)}
                  </Link>
                  <ul className="break-all text-sm text-ink-soft">
                    {papersOf(batch).map((document) => (
                      <li key={document.id}>{document.filename}</li>
                    ))}
                  </ul>
                </td>
                <td className="px-4 py-3 text-sm">
                  <StatusText status={batch.status} />
                </td>
                <td className="hidden px-4 py-3 text-sm sm:table-cell">
                  {formatDate(batch.created_at)}
                </td>
                <td className="hidden px-4 py-3 text-sm md:table-cell">
                  {formatDate(batch.updated_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {batches?.length === 100 && <p className="text-sm">Only the newest 100 are shown.</p>}
    </div>
  );
}
