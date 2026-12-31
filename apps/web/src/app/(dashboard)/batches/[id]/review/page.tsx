"use client";

import { ApprovalNote } from "@/components/approval-note";
import { type Editing, FieldEditor } from "@/components/field-editor";
import { ErrorMessage } from "@/components/message";
import { Paper, type Place } from "@/components/paper";
import { StatusText } from "@/components/status";
import {
  ApiError,
  type Batch,
  CAN_EDIT,
  DOC_TYPES,
  type DocType,
  type Field,
  type Review,
  type Submission,
  type Validation,
  api,
  batchName,
  canCompact,
  count,
  errorText,
  fieldName,
  shownValue,
} from "@/lib/api";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

interface Loaded {
  batch: Batch;
  fields: Field[];
  validation: Validation;
  review: Review | null;
  submission: Submission | null;
}

type Finding = Validation["findings"][number];

const PAPERS = Object.keys(DOC_TYPES) as DocType[];
const APPROVE = "approve";

const jump = (target: string) => window.document.getElementById(target)?.focus();

/** What a person has to do, in the order of the screen: conflicts between values, then single fields. */
function workOf({ fields, validation }: Loaded) {
  const fieldAt = (ref: Finding["fields"][number]) =>
    fields.find((field) => field.doc_type === ref.doc_type && field.key === ref.key);
  const errors = validation.findings.filter((finding) => finding.severity === "ERROR");

  const placed = new Set<string>(); // each field has one input on the page
  const conflicts = errors
    .filter((finding) => finding.fields.length > 1)
    .map((finding) => {
      const members = finding.fields.map(fieldAt).filter((field) => field !== undefined);
      const own = members.filter((field) => !placed.has(field.id));
      for (const field of own) placed.add(field.id);
      return { finding, members, own };
    });

  const problems = new Map<string, string[]>();
  for (const finding of errors.filter((one) => one.fields.length === 1)) {
    const field = fieldAt(finding.fields[0]);
    if (field) problems.set(field.id, [...(problems.get(field.id) ?? []), finding.message]);
  }
  const single = fields.filter((field) => field.status === "needs_check" || problems.has(field.id));
  const toCheck = single.filter((field) => !placed.has(field.id));
  for (const field of toCheck) placed.add(field.id);

  const blockers = [
    ...conflicts.map(({ finding, members }) => ({
      id: finding.rule_id + finding.message,
      target: members[0].id,
      text: `Conflict: ${fieldName(finding.fields[0].key)}`,
    })),
    ...single.map((field) => ({
      id: field.id,
      target: field.id,
      text: `${fieldName(field.key)}, ${DOC_TYPES[field.doc_type].toLowerCase()}`,
    })),
  ];
  const rest = fields.filter((field) => !placed.has(field.id));
  return { conflicts, problems, toCheck, blockers, rest };
}

/** Values that do not fit together, side by side. For the same field on several papers there is a column for each. */
function Conflict({
  finding,
  members,
  own,
  problems,
  editing,
}: {
  finding: Finding;
  members: Field[];
  own: Field[];
  problems: Map<string, string[]>;
  editing: Editing;
}) {
  const { key } = finding.fields[0];
  const acrossPapers = finding.fields.every((ref) => ref.key === key);
  const cell = (field: Field) =>
    own.includes(field) ? (
      <FieldEditor field={field} problems={problems.get(field.id)} narrow editing={editing} />
    ) : (
      <p className="text-sm">
        {fieldName(field.key)}:{" "}
        <strong>
          {field.key === "line_items" ? "See the item list" : shownValue(field.value)}
        </strong>
        . Its input is in the conflict above.
      </p>
    );

  return (
    <li className="sheet">
      <div className="border-l-[6px] border-marker px-4 py-3">
        <h3 className="text-lg">
          {fieldName(key)}
          {acrossPapers ? ": the papers do not agree" : " does not add up"}
        </h3>
        <p className="text-sm">{finding.message}</p>
      </div>
      <div
        className={`grid border-t border-line ${acrossPapers ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}
      >
        {acrossPapers
          ? PAPERS.map((docType) => {
              const field = members.find((one) => one.doc_type === docType);
              return (
                <div key={docType} className="min-w-0">
                  <p className={`paper-${docType} px-3 py-1 text-sm font-bold [font-stretch:85%]`}>
                    {DOC_TYPES[docType]}
                  </p>
                  <div className="p-3">
                    {field ? (
                      cell(field)
                    ) : (
                      <p className="text-sm text-ink-soft">No value to compare.</p>
                    )}
                  </div>
                </div>
              );
            })
          : members.map((field) => (
              <div key={field.id} className="min-w-0 p-3">
                {cell(field)}
              </div>
            ))}
      </div>
    </li>
  );
}

export default function ReviewPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [compactVersion, setCompactVersion] = useState<number | null>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [place, setPlace] = useState<Place>({ docType: "bill_of_lading", page: 1 });
  const [error, setError] = useState<{ text: string; old?: boolean } | null>(null);
  const [refused, setRefused] = useState<Editing["refused"]>(null);
  const [said, setSaid] = useState(""); // read aloud after a change
  // One change after the other. Buttons are not disabled meanwhile, because that would lose the keyboard focus.
  const queue = useRef(Promise.resolve());
  const waiting = useRef(new Set<string>()); // what is in the queue, so that a double click counts once
  const version = useRef(0); // of the data on screen, also for a change that waits for another one
  const focusOn = useRef<string | null>(null);

  const url = `/batches/${id}`;

  const load = useCallback(async () => {
    // The version comes first. If somebody changes the batch while the rest loads, our version is too old and the
    // server refuses it, so nobody can approve data that is not on the screen.
    const batch = await api<Batch>(url);
    const [fields, validation, review, submission] = await Promise.all([
      api<Field[]>(`${url}/fields`),
      api<Validation>(`${url}/validation`),
      api<Review | null>(`${url}/review`),
      api<Submission | null>(`${url}/submission`),
    ]);
    const now = { batch, fields, validation, review, submission };
    setCompactVersion(null);
    version.current = batch.version;
    setLoaded(now);
    return now;
  }, [url]);

  useEffect(() => {
    load().catch((reason) => setError({ text: errorText(reason) }));
  }, [load]);

  // A field may have moved to another part of the page, so the focus is set after the new data is drawn.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs for every new `loaded`
  useEffect(() => {
    if (focusOn.current) jump(focusOn.current);
    focusOn.current = null;
  }, [loaded]);

  const act = (id: string, action: () => Promise<unknown>) => {
    if (waiting.current.has(id)) return;
    waiting.current.add(id);
    queue.current = queue.current.then(async () => {
      setError(null);
      setRefused(null);
      setSaid("");
      try {
        await action();
      } catch (reason) {
        const status = reason instanceof ApiError ? reason.status : 0;
        if (status === 422 && id !== APPROVE) {
          setRefused({ id, text: errorText(reason) });
          const input = window.document.getElementById(id);
          if (input?.closest("form")?.contains(window.document.activeElement)) input.focus();
        } else setError({ text: errorText(reason), old: status === 409 });
      }
      waiting.current.delete(id);
    });
  };

  /** Change one field, then go to what is still open, so that a review can be done without a mouse. */
  const change = (field: Field, action: () => Promise<unknown>, done: string) =>
    act(field.id, async () => {
      const wasOpen = loaded && workOf(loaded).blockers.length > 0;
      const form = window.document.getElementById(field.id)?.closest("form");
      const sent = drafts[field.id];
      await action();
      setDrafts((now) => {
        const { [field.id]: draft, ...others } = now;
        return draft === sent ? others : now; // typed on in the meantime
      });
      const { blockers } = workOf(await load());
      const stillOpen = blockers.some((blocker) => blocker.target === field.id);
      // the focus is never taken away from another field
      const active = window.document.activeElement;
      if (active === window.document.body || form?.contains(active))
        focusOn.current = !wasOpen || stillOpen ? field.id : (blockers[0]?.target ?? APPROVE);
      setSaid(
        `${fieldName(field.key)} ${done}. ${blockers.length ? `${count(blockers.length, "point")} still open.` : "Nothing is open any more."}`,
      );
    });

  if (!loaded) {
    return (
      <div className="p-8">
        <title>Check the documents - TradeFlow</title>
        {error ? <ErrorMessage>{error.text}</ErrorMessage> : <p>Loading</p>}
      </div>
    );
  }

  const { batch, fields, validation, review, submission } = loaded;
  const { conflicts, problems, toCheck, blockers, rest } = workOf(loaded);
  const notes = validation.findings.filter((finding) => finding.severity !== "ERROR");
  const steps = [
    ...blockers,
    ...fields
      .filter((field) => drafts[field.id] !== undefined)
      .map((field) => ({
        id: `draft ${field.id}`,
        target: field.id,
        text: `Not saved: ${fieldName(field.key)}, ${DOC_TYPES[field.doc_type].toLowerCase()}`,
      })),
  ];

  const eligible =
    !error &&
    canCompact(batch.status, validation, steps.length) &&
    fields.length > 0 &&
    fields.every((field) => field.status === "ok" && field.value !== null && field.page);
  const compact = eligible && compactVersion === batch.version;

  const editing: Editing = {
    drafts,
    refused,
    canEdit: CAN_EDIT.includes(batch.status),
    onDraft: (field, text) => {
      setRefused(null);
      setDrafts(({ [field.id]: _, ...others }) =>
        text === null || text === shownValue(field.value)
          ? others
          : { ...others, [field.id]: text },
      );
      if (text === null) jump(field.id); // the button that was pressed is gone
    },
    onSave: (field) =>
      change(
        field,
        () =>
          api(`${url}/fields/${field.id}`, "PATCH", {
            version: version.current,
            value: drafts[field.id],
          }),
        "saved",
      ),
    onConfirm: (field, decision) =>
      change(
        field,
        () =>
          api(`${url}/fields/${field.id}/confirm`, "POST", { version: version.current, decision }),
        "confirmed",
      ),
    onLook: (field) => {
      if (place.docType !== field.doc_type || place.key !== field.key)
        setPlace({ docType: field.doc_type, key: field.key, page: field.page });
    },
  };

  const approve = () =>
    act(APPROVE, async () => {
      await api(`${url}/approve`, "POST", {
        version: batch.version,
        view: compact ? "compact" : "full",
      });
      router.push(url);
    });

  return (
    // On a wide screen the page fills the window, and only the paper and the fields scroll
    <div className="flex flex-col lg:min-h-[32rem] lg:flex-[1_1_0px] lg:overflow-hidden">
      <title>{`Check ${batchName(id)} - TradeFlow`}</title>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-4 pt-3 lg:px-6">
        <h1 className="!text-2xl">Check the documents</h1>
        <Link href={url}>Declaration {batchName(id)}</Link>
        <span className="text-sm">
          <StatusText status={batch.status} />
        </span>
        <span className="text-sm">Version {batch.version}</span>
      </div>

      <div className="flex flex-col lg:grid lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,42rem)]">
        <div className="sticky top-0 z-10 grid h-[36vh] grid-rows-[minmax(0,1fr)] bg-desk pb-2 lg:static lg:pl-4 lg:h-auto lg:min-h-0">
          <Paper batch={batch} place={place} onTurn={setPlace} />
        </div>

        <section
          aria-label="Fields"
          className="relative min-w-0 space-y-8 px-2 py-4 lg:overflow-y-auto lg:px-4"
        >
          {eligible && (
            <div className="sheet px-4 py-3">
              <button
                type="button"
                className="btn"
                aria-pressed={compact}
                onClick={() => setCompactVersion(compact ? null : batch.version)}
              >
                {compact ? "Show full review" : "Use compact review"}
              </button>
              <p className="mt-2 text-sm">
                Select a value to check the source page. Use full review to edit. Approval is still
                required.
              </p>
            </div>
          )}
          {batch.status === "rejected" && submission?.reason && (
            <div className="sheet border-l-4 border-l-bad px-4 py-3">
              <p className="text-sm text-ink-soft">
                Reason given by the simulator for the rejection
              </p>
              <p className="font-semibold">{submission.reason}</p>
            </div>
          )}

          {(conflicts.length > 0 || toCheck.length > 0) && (
            <section className="space-y-3">
              <h2>For you to check</h2>
              <ul className="space-y-4">
                {conflicts.map((conflict) => (
                  <Conflict
                    key={conflict.finding.rule_id + conflict.finding.message}
                    {...conflict}
                    problems={problems}
                    editing={editing}
                  />
                ))}
                {PAPERS.map((docType) => {
                  const own = toCheck.filter((field) => field.doc_type === docType);
                  return (
                    own.length > 0 && (
                      <li key={docType} className="sheet">
                        <h3 className={`paper-${docType} px-4 py-1.5 text-lg`}>
                          {DOC_TYPES[docType]}
                        </h3>
                        <ul className="divide-y divide-line border-l-[6px] border-l-marker">
                          {own.map((field) => (
                            <li key={field.id} className="px-3 py-3">
                              <FieldEditor
                                field={field}
                                problems={problems.get(field.id)}
                                editing={editing}
                              />
                            </li>
                          ))}
                        </ul>
                      </li>
                    )
                  );
                })}
              </ul>
            </section>
          )}

          {PAPERS.map((docType) => {
            const own = rest.filter((field) => field.doc_type === docType);
            return (
              own.length > 0 && (
                <section key={docType} className="sheet">
                  <h2 className={`paper-${docType} px-4 py-1.5 !text-lg`}>{DOC_TYPES[docType]}</h2>
                  <ul className="divide-y divide-line">
                    {own.map((field) =>
                      compact ? (
                        <li key={field.id}>
                          <button
                            type="button"
                            className="grid min-h-10 w-full grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_auto] items-center gap-2 px-4 py-1 text-left text-sm hover:bg-desk aria-pressed:bg-marker"
                            aria-pressed={place.docType === docType && place.key === field.key}
                            onClick={() => setPlace({ docType, key: field.key, page: field.page })}
                          >
                            <span>{fieldName(field.key)}</span>
                            <span className="break-words">
                              <strong>{shownValue(field.value)}</strong>
                              {field.note && (
                                <span className="block text-ink-soft">{field.note}</span>
                              )}
                            </span>
                            <span>p. {field.page}</span>
                          </button>
                          {Array.from(new Set(field.origins ?? []))
                            .filter((page) => page !== field.page)
                            .map((page) => (
                              <button
                                type="button"
                                key={page}
                                className="btn ml-4 mb-1"
                                onClick={() => setPlace({ docType, key: field.key, page })}
                              >
                                {fieldName(field.key)} · page {page}
                              </button>
                            ))}
                        </li>
                      ) : (
                        <li key={field.id} className="px-4 py-3">
                          <FieldEditor field={field} editing={editing} />
                        </li>
                      ),
                    )}
                  </ul>
                </section>
              )
            );
          })}

          {notes.length > 0 && (
            <section className="space-y-2">
              <h2>Notes that do not block approval</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {notes.map((finding) => (
                  <li key={finding.rule_id + finding.message}>{finding.message}</li>
                ))}
              </ul>
            </section>
          )}
        </section>
      </div>

      <section
        aria-label="Approval"
        className="sticky bottom-0 z-10 space-y-2 border-t-2 border-ink bg-white px-4 py-3 lg:static lg:px-6"
      >
        <output className="sr-only">{said}</output>
        <ErrorMessage>
          {error && (
            <>
              {error.text}{" "}
              {error.old && (
                <button type="button" className="underline" onClick={() => act("load", load)}>
                  Load the newest version
                </button>
              )}
            </>
          )}
        </ErrorMessage>
        {batch.status === "needs_review" ? (
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            {steps.length > 0 ? (
              <div className="min-w-0 max-w-full">
                <p className="font-semibold">
                  {steps.length === 1
                    ? "1 point still blocks"
                    : `${steps.length} points still block`}{" "}
                  approval
                </p>
                <ul className="mt-1 flex max-h-20 gap-x-4 gap-y-1 overflow-auto p-1 text-sm sm:flex-wrap">
                  {steps.map((step) => (
                    <li key={step.id}>
                      <button
                        type="button"
                        onClick={() => jump(step.target)}
                        className="min-h-6 whitespace-nowrap text-left text-stamp underline underline-offset-2 hover:text-stamp-dark"
                      >
                        {step.text}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="max-w-[70ch]">
                No points are open. Your approval is recorded with your e-mail address, and exactly
                version {batch.version} is sent to the simulator.
              </p>
            )}
            <button
              id={APPROVE}
              type="button"
              disabled={steps.length > 0 || validation.status !== "ready"}
              onClick={approve}
              className="btn btn-primary shrink-0 !px-5 !py-2.5 !text-base"
            >
              Approve and send version {batch.version}
            </button>
          </div>
        ) : (
          <div className="space-y-1">
            <p>
              {!editing.canEdit
                ? "The data cannot be changed in this status."
                : batch.status === "approved"
                  ? "This version is approved. Saving a change cancels the approval."
                  : "Save a correction first. Then the new version can be approved and sent."}
            </p>
            <ApprovalNote review={review} />
          </div>
        )}
      </section>
    </div>
  );
}
