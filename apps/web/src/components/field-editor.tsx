"use client";

import { DOC_TYPES, FIELD_STATUS, type Field, fieldName, shownValue } from "@/lib/api";
import { TriangleAlert } from "lucide-react";

export interface Editing {
  drafts: Record<string, string>;
  refused: { id: string; text: string } | null; // what the API said about a typed value
  canEdit: boolean;
  onDraft: (field: Field, text: string | null) => void;
  onSave: (field: Field) => void;
  onConfirm: (field: Field, decision?: "not_applicable" | "operator_exception") => void;
  onLook: (field: Field) => void;
}

/** The input of one field, with where its value comes from and why it needs a check. `narrow`: one column of three. */
export function FieldEditor({
  field,
  problems = [],
  narrow = false,
  editing,
}: { field: Field; problems?: string[]; narrow?: boolean; editing: Editing }) {
  const { drafts, refused, canEdit, onDraft, onSave, onConfirm, onLook } = editing;
  const draft = drafts[field.id];
  const open = field.status === "needs_check";
  const error = refused?.id === field.id ? refused.text : "";
  const paper = DOC_TYPES[field.doc_type].toLowerCase();
  const about = `${field.id}-about`;
  const ofField = <span className="sr-only">{` (${fieldName(field.key)}, ${paper})`}</span>;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (draft !== undefined) onSave(field);
      }}
      onFocus={() => onLook(field)}
      className={`field grid gap-x-3 gap-y-1.5 ${narrow ? "" : "sm:grid-cols-[9.5rem_minmax(0,1fr)]"}`}
    >
      {field.key === "line_items" ? (
        <p className="font-semibold">Line items · {paper}</p>
      ) : (
        <label htmlFor={field.id} className="pt-1.5 text-sm font-semibold leading-tight">
          {fieldName(field.key)}
          <span className="sr-only">, {paper}</span>
        </label>
      )}
      <div className="min-w-0 space-y-1.5">
        {field.key === "line_items" ? (
          <ItemRows field={field} draft={draft} canEdit={canEdit} onDraft={onDraft} />
        ) : (
          <textarea
            id={field.id}
            rows={1}
            value={draft ?? shownValue(field.value)}
            placeholder={canEdit ? "No value" : undefined}
            readOnly={!canEdit}
            aria-describedby={about}
            aria-invalid={error ? true : undefined}
            onChange={(event) => onDraft(field, event.target.value.replaceAll("\n", " "))}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault(); // one line of text: Enter saves, as in a normal input
                event.currentTarget.form?.requestSubmit();
              }
            }}
            className="input resize-none placeholder:text-ink-soft leading-snug [field-sizing:content]"
          />
        )}
        {error && (
          <p role="alert" className="text-sm font-medium text-bad">
            {error}
          </p>
        )}
        <div id={about} className="space-y-1 text-sm">
          <p className="text-ink-soft">
            {(open || problems.length > 0) && (
              <span className="mr-1.5 inline-flex items-center gap-1 bg-marker px-1.5 font-semibold text-ink">
                <TriangleAlert aria-hidden className="h-3.5 w-3.5" />
                {open ? FIELD_STATUS.needs_check : "Rule not met"}
              </span>
            )}
            {!open && FIELD_STATUS[field.status]}
            {field.page !== null && `${open ? "Page" : ", page"} ${field.page}`}
          </p>
          {field.message && <p>{field.message}</p>}
          {problems.map((problem) => (
            <p key={problem}>{problem}</p>
          ))}
          {field.key !== "line_items" && field.origins && field.origins.length > 1 && (
            <p>Original source pages in reading order {field.origins.join(", ")}</p>
          )}
          {field.note && <p>Also printed there: {field.note}</p>}
          {open && field.raw !== null && field.key !== "line_items" && (
            <p className="break-words text-ink-soft">
              The model answered:{" "}
              {typeof field.raw === "string" ? field.raw : JSON.stringify(field.raw)}
            </p>
          )}
        </div>
        {draft !== undefined && (
          <div className="flex flex-wrap gap-2">
            <button type="submit" className="btn btn-primary">
              Save{ofField}
            </button>
            <button type="button" className="btn" onClick={() => onDraft(field, null)}>
              Undo{ofField}
            </button>
          </div>
        )}
        {canEdit && open && draft === undefined && (field.value !== null || field.may_be_empty) && (
          <>
            <button
              type="button"
              className="btn"
              onClick={() => onConfirm(field, field.value === null ? "not_applicable" : undefined)}
            >
              {field.value === null
                ? "The document has none (not applicable)"
                : "This value is right"}
              {ofField}
            </button>
            {field.value === null && (
              <button
                type="button"
                className="btn"
                onClick={() => onConfirm(field, "operator_exception")}
              >
                Record exception (cannot verify){ofField}
              </button>
            )}
          </>
        )}
      </div>
    </form>
  );
}

function ItemRows({
  field,
  draft,
  canEdit,
  onDraft,
}: { field: Field; draft?: string; canEdit: boolean; onDraft: Editing["onDraft"] }) {
  const columns = ["sku", "quantity", "unit"];
  if (field.doc_type === "invoice")
    columns.push("description", "hs_code", "unit_price", "amount", "currency");
  const original = Array.isArray(field.raw)
    ? field.raw
        .filter((r) => r && typeof r === "object")
        .map((row) =>
          Object.fromEntries(
            columns.map((key) => [key, typeof row[key] === "string" ? row[key] : ""]),
          ),
        )
    : [];
  const rows: Record<string, string>[] =
    draft !== undefined
      ? JSON.parse(draft)
      : ((field.value ?? original) as Record<string, string>[]);
  const save = (next: typeof rows) => onDraft(field, JSON.stringify(next));
  return (
    <div id={field.id} tabIndex={-1} className="space-y-3">
      {field.origins?.length ? (
        <p>Original rows came from pages {field.origins.join(", ")}</p>
      ) : null}
      {rows.map((row, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: Controlled inputs follow the printed row position, including duplicate SKUs.
        <fieldset key={index} className="grid gap-2 border border-line p-2 sm:grid-cols-2">
          <legend>Item {index + 1}</legend>
          {columns.map((key) => (
            <label key={key}>
              {fieldName(key)}
              <input
                className="input"
                value={row[key] ?? ""}
                readOnly={!canEdit}
                required
                onChange={(event) =>
                  save(rows.map((r, i) => (i === index ? { ...r, [key]: event.target.value } : r)))
                }
              />
            </label>
          ))}
          {canEdit && (
            <button
              type="button"
              className="btn"
              onClick={() => save(rows.filter((_, i) => i !== index))}
            >
              Remove item {index + 1}
            </button>
          )}
        </fieldset>
      ))}
      {canEdit && (
        <button className="btn" type="button" onClick={() => save([...rows, {}])}>
          Add item
        </button>
      )}
    </div>
  );
}
