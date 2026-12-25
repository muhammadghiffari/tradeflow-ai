"use client";

import { ApprovalNote } from "@/components/approval-note";
import {
  type Batch,
  CAN_EDIT,
  DOC_TYPES,
  type DocType,
  type Field,
  type Review,
  STATUSES,
  type Validation,
  api,
  batchName,
  errorText,
  fieldName,
} from "@/lib/api";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

interface Loaded {
  batch: Batch;
  fields: Field[];
  validation: Validation;
  review: Review | null;
}

const FIELD_STATUS = {
  ok: "Read from the document",
  needs_check: "Needs a check",
  confirmed: "Confirmed by a person",
  edited: "Typed by a person",
};
const SEVERITY = { ERROR: "Must be solved", WARNING: "Warning", NOT_CHECKED: "Not checked" };
const BUTTON =
  "rounded-lg border border-white/20 px-3 py-1.5 text-sm text-slate-200 hover:bg-white/10 disabled:opacity-40";

function shown(value: Field["value"]): string {
  return Array.isArray(value) ? value.join(", ") : (value ?? "");
}

export default function ReviewPage() {
  const { batchId } = useParams<{ batchId: string }>();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const url = `/batches/${batchId}`;
    // The version comes first. If somebody changes the batch while the rest loads, our version is too old and the
    // server refuses it, so nobody can approve data that is not on the screen.
    const batch = await api<Batch>(url);
    const [fields, validation, review] = await Promise.all([
      api<Field[]>(`${url}/fields`),
      api<Validation>(`${url}/validation`),
      api<Review | null>(`${url}/review`),
    ]);
    setLoaded({ batch, fields, validation, review });
  }, [batchId]);

  useEffect(() => {
    load().catch((reason) => setError(errorText(reason)));
  }, [load]);

  const act = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await action();
      await load();
    } catch (reason) {
      setError(errorText(reason));
    }
    setBusy(false);
  };

  const setDraft = (field: Field, text: string | null) => {
    setError("");
    setDrafts(({ [field.id]: _, ...others }) =>
      text === null || text === shown(field.value) ? others : { ...others, [field.id]: text },
    );
  };

  if (!loaded) {
    return (
      <p role={error ? "alert" : undefined} className="p-8 text-sm text-slate-300">
        {error || "Loading"}
      </p>
    );
  }

  const { batch, fields, validation, review } = loaded;
  const url = `/batches/${batch.id}`;
  const canEdit = CAN_EDIT.includes(batch.status);
  const unsaved = Object.keys(drafts).length;

  const save = (field: Field) =>
    act(async () => {
      await api(`${url}/fields/${field.id}`, "PATCH", {
        version: batch.version,
        value: drafts[field.id],
      });
      setDraft(field, null);
    });

  return (
    <div className="p-8 space-y-8 max-w-4xl mx-auto">
      <header className="space-y-2">
        <Link href={`/batches/${batch.id}`} className="text-sm text-cyan-400 underline">
          Back to the batch
        </Link>
        <h1 className="text-2xl font-bold text-slate-100">Review of batch {batchName(batch.id)}</h1>
        <p className="text-sm text-slate-300">
          {STATUSES[batch.status]}, version {batch.version}
        </p>
        <ApprovalNote review={review} />
        {batch.status === "approved" && (
          <p className="text-sm text-yellow-300">Saving a change now cancels the approval.</p>
        )}
      </header>

      {validation.findings.length > 0 && (
        <section className="space-y-2">
          <h2 className="font-semibold text-slate-200">What the rules found</h2>
          <ul className="space-y-2 text-sm text-slate-300">
            {validation.findings.map((finding) => (
              <li key={`${finding.rule_id} ${finding.message}`}>
                <strong className={finding.severity === "ERROR" ? "text-red-300" : ""}>
                  {SEVERITY[finding.severity]} ({finding.rule_id}):
                </strong>{" "}
                {finding.message}
              </li>
            ))}
          </ul>
        </section>
      )}

      {(Object.keys(DOC_TYPES) as DocType[]).map((docType) => {
        const document = batch.documents.find((d) => d.doc_type === docType);
        return (
          <section key={docType} className="space-y-3">
            <h2 className="font-semibold text-slate-200">
              {DOC_TYPES[docType]}
              {document && (
                <a
                  href={`/api${url}/documents/${document.id}/file`}
                  target="_blank"
                  rel="noreferrer"
                  className="ml-3 text-sm font-normal text-cyan-400 underline"
                >
                  Open {document.filename}
                </a>
              )}
            </h2>
            <ul className="divide-y divide-white/10 border-y border-white/10">
              {fields
                .filter((field) => field.doc_type === docType)
                .map((field) => {
                  const draft = drafts[field.id];
                  const open = field.status === "needs_check";
                  return (
                    <li key={field.id} className="py-3 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-3">
                        <label htmlFor={field.id} className="w-44 text-sm text-slate-300">
                          {fieldName(field.key)}
                        </label>
                        <input
                          id={field.id}
                          value={draft ?? shown(field.value)}
                          disabled={!canEdit || busy}
                          aria-describedby={`${field.id}-about`}
                          onChange={(event) => setDraft(field, event.target.value)}
                          className={`min-w-0 flex-1 rounded-lg border bg-slate-900 px-3 py-1.5 text-sm text-slate-100 ${open ? "border-yellow-400" : "border-white/20"}`}
                        />
                        {draft !== undefined && (
                          <>
                            <button
                              type="button"
                              className={BUTTON}
                              disabled={busy}
                              onClick={() => save(field)}
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              className={BUTTON}
                              disabled={busy}
                              onClick={() => setDraft(field, null)}
                            >
                              Undo
                            </button>
                          </>
                        )}
                        {open &&
                          draft === undefined &&
                          (field.value !== null || field.may_be_empty) && (
                            <button
                              type="button"
                              className={BUTTON}
                              disabled={!canEdit || busy}
                              onClick={() =>
                                act(() =>
                                  api(`${url}/fields/${field.id}/confirm`, "POST", {
                                    version: batch.version,
                                  }),
                                )
                              }
                            >
                              {field.value === null
                                ? "The document has none"
                                : "This value is right"}
                            </button>
                          )}
                      </div>
                      <p id={`${field.id}-about`} className="text-xs text-slate-400">
                        <span className={open ? "text-yellow-300" : ""}>
                          {FIELD_STATUS[field.status]}
                          {field.page !== null && `, page ${field.page}`}.
                        </span>{" "}
                        {field.message}
                        {field.note && ` Also printed there: ${field.note}.`}
                        {open &&
                          field.raw !== null &&
                          ` The model answered: ${typeof field.raw === "string" ? field.raw : JSON.stringify(field.raw)}`}
                      </p>
                    </li>
                  );
                })}
            </ul>
          </section>
        );
      })}

      <footer className="sticky bottom-0 space-y-2 border-t border-white/10 bg-background py-4">
        {error && (
          <p role="alert" className="text-sm text-red-300">
            {error}{" "}
            <button
              type="button"
              className="underline"
              disabled={busy}
              onClick={() => act(async () => {})}
            >
              Reload
            </button>
          </p>
        )}
        {batch.status === "needs_review" && (
          <div className="flex flex-wrap items-center gap-4">
            <button
              type="button"
              disabled={busy || unsaved > 0 || validation.status !== "ready"}
              onClick={() => act(() => api(`${url}/approve`, "POST", { version: batch.version }))}
              className="rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 disabled:opacity-40"
            >
              Approve version {batch.version}
            </button>
            <p aria-live="polite" className="text-sm text-slate-300">
              {unsaved > 0
                ? "Save or undo what you typed first."
                : validation.status === "ready"
                  ? "Everything is checked."
                  : `Still open: ${validation.open_fields.length} fields to check, ${validation.findings.filter((f) => f.severity === "ERROR").length} problems to solve.`}
            </p>
          </div>
        )}
      </footer>
    </div>
  );
}
