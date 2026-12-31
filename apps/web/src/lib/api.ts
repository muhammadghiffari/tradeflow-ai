export const DOC_TYPES = {
  bill_of_lading: "Bill of lading",
  packing_list: "Packing list",
  invoice: "Commercial invoice",
};
export type DocType = keyof typeof DOC_TYPES;

export const STATUSES = {
  extracting: "Reading documents",
  needs_review: "Needs review",
  approved: "Approved, about to be sent",
  submitting: "Being submitted",
  uncertain: "Result not known",
  accepted: "Accepted",
  rejected: "Rejected",
  failed: "Submission failed",
};
export type Status = keyof typeof STATUSES;

/** Statuses that change by themselves, because the worker is busy. */
export const MOVING: Status[] = ["extracting", "approved", "submitting"];

/** Statuses in which a person may correct fields. Same as in modules/review/service.py. */
export const CAN_EDIT: Status[] = ["needs_review", "approved", "rejected", "failed"];

export interface Batch {
  id: string;
  status: Status;
  version: number;
  created_at: string;
  updated_at: string;
  documents: {
    id: string;
    doc_type: DocType;
    filename: string;
    mime: string;
    size: number;
    warning: string | null; // why a scan or photo is hard to read
  }[];
}

/** Always in the same order: bill of lading, packing list, invoice. */
export function papersOf(batch: Batch) {
  return Object.keys(DOC_TYPES).flatMap((type) =>
    batch.documents.filter((document) => document.doc_type === type),
  );
}

export interface Field {
  id: string;
  document_id: string;
  doc_type: DocType;
  key: string;
  value: string | string[] | Record<string, string>[] | null;
  origins?: number[] | null;
  page: number | null;
  status: "ok" | "needs_check" | "confirmed" | "edited";
  message: string | null;
  may_be_empty: boolean;
  note: string | null;
  raw: unknown;
}

export const FIELD_STATUS = {
  ok: "Read",
  needs_check: "Needs a check",
  confirmed: "Confirmed by a person",
  edited: "Typed by a person",
};

export function shownValue(value: Field["value"]): string {
  if (!Array.isArray(value)) return value ?? "";
  return typeof value[0] === "object" ? JSON.stringify(value) : value.join(", ");
}

export function canCompact(status: Status, validation: Validation, pending: number): boolean {
  return (
    status === "needs_review" &&
    pending === 0 &&
    validation.compact_review === true &&
    validation.status === "ready" &&
    validation.findings.length === 0 &&
    validation.open_fields.length === 0 &&
    validation.reasons.length === 0
  );
}

export interface Validation {
  compact_review: boolean;
  reasons: string[];
  status: "blocked" | "ready";
  open_fields: { doc_type: DocType; key: string }[];
  findings: {
    rule_id: string;
    severity: "ERROR" | "WARNING" | "NOT_CHECKED";
    fields: { doc_type: DocType; key: string }[];
    message: string;
  }[];
}

export interface Review {
  version: number;
  approved_by: string;
  approved_at: string;
  data_sha256: string;
  cancelled_at: string | null;
}

export interface Submission {
  aju: string;
  status: "queued" | "uncertain" | "received" | "accepted" | "rejected" | "failed";
  version: number;
  reason: string | null;
  reference: string | null;
  updated_at: string;
}

/** What the API refused, with the text for the user. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Call the API. An error has a text for the user; without a session the sign-in page opens. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("The server cannot be reached. Try again.");
  }
  if (res.status === 401 && path !== "/auth/sign-in") window.location.assign("/sign-in");
  const answer = res.status === 204 ? undefined : await res.json().catch(() => null);
  if (!res.ok) {
    throw new ApiError(
      typeof answer?.detail === "string" ? answer.detail : `The request failed (${res.status}).`,
      res.status,
    );
  }
  return answer;
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function batchName(id: string): string {
  return id.slice(0, 8).toUpperCase();
}

/** "3 fields", "1 field" */
export function count(number: number, word: string): string {
  return `${number} ${word}${number === 1 ? "" : "s"}`;
}

export function formatDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Jakarta",
  }).format(new Date(iso));
}

const NAMES: Record<string, string> = {
  bl_number: "B/L number",
  bl_date: "B/L date",
  cif_value: "CIF value",
  fob_value: "FOB value",
  hs_codes: "HS codes",
  importer_nib: "Importer NIB",
  importer_npwp: "Importer NPWP",
  total_packages: "Packages",
  data_sha256: "SHA-256 of the data",
  aju: "Application number (AJU)",
  doc_type: "Document",
  gross_weight: "Gross weight (kg)",
  net_weight: "Net weight (kg)",
};

export function fieldName(key: string): string {
  const words = key.replaceAll("_", " ");
  return NAMES[key] ?? words[0].toUpperCase() + words.slice(1);
}
