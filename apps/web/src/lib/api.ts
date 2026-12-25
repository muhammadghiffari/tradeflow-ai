export const DOC_TYPES = {
  bill_of_lading: "Bill of lading",
  packing_list: "Packing list",
  invoice: "Commercial invoice",
};
export type DocType = keyof typeof DOC_TYPES;

export const STATUSES = {
  extracting: "Reading documents",
  needs_review: "Needs review",
  approved: "Approved, waiting to be submitted",
  submitting: "Being submitted",
  uncertain: "Submitted, result not known",
  accepted: "Accepted",
  rejected: "Rejected",
  failed: "Submission failed",
};
export type Status = keyof typeof STATUSES;

/** Statuses in which a person may correct fields. Same as in modules/review/service.py. */
export const CAN_EDIT: Status[] = ["needs_review", "approved", "rejected", "failed"];

export interface Batch {
  id: string;
  status: Status;
  version: number;
  created_at: string;
  updated_at: string;
  documents: { id: string; doc_type: DocType; filename: string; mime: string; size: number }[];
}

export interface Field {
  id: string;
  document_id: string;
  doc_type: DocType;
  key: string;
  value: string | string[] | null;
  page: number | null;
  status: "ok" | "needs_check" | "confirmed" | "edited";
  message: string | null;
  may_be_empty: boolean;
  note: string | null;
  raw: unknown;
}

export interface Validation {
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
    throw new Error(
      typeof answer?.detail === "string" ? answer.detail : `The request failed (${res.status}).`,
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

const NAMES: Record<string, string> = {
  bl_number: "B/L number",
  bl_date: "B/L date",
  cif_value: "CIF value",
  fob_value: "FOB value",
  hs_codes: "HS codes",
  importer_nib: "Importer NIB",
  importer_npwp: "Importer NPWP",
  gross_weight: "Gross weight (kg)",
  net_weight: "Net weight (kg)",
};

export function fieldName(key: string): string {
  const words = key.replaceAll("_", " ");
  return NAMES[key] ?? words[0].toUpperCase() + words.slice(1);
}
