"use client";

import { DOC_TYPES } from "@/lib/api";
import { FileText, Loader2, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

const MAX_MB = 20;

interface Item {
  id: string;
  file: File;
  type: keyof typeof DOC_TYPES | "";
}

export default function UploadPage() {
  const router = useRouter();
  const [items, setItems] = useState<Item[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  const ready =
    items.length === 3 &&
    Object.keys(DOC_TYPES).every((type) => items.some((item) => item.type === type));

  const addFiles = (files: File[]) => {
    const tooLarge = files.filter((file) => file.size > MAX_MB * 1024 * 1024);
    setError(tooLarge.map((file) => `${file.name} is larger than ${MAX_MB} MB.`).join(" "));
    const added = files.filter((file) => !tooLarge.includes(file));
    setItems((prev) => [
      ...prev,
      ...added.map((file): Item => ({ id: crypto.randomUUID(), file, type: "" })),
    ]);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setUploading(true);
    setError("");
    const form = new FormData();
    for (const { file, type } of items) {
      form.append("files", file);
      form.append("doc_types", type);
    }
    try {
      // Asked first, because the web server hides the API's refusal when a large body is still on its way.
      if ((await fetch("/api/auth/me")).status === 401) {
        setError("Your session has ended. Sign in again in a new tab, then upload here.");
        setUploading(false);
        return;
      }
      const res = await fetch("/api/batches", { method: "POST", body: form });
      const body = await res.json().catch(() => null);
      if (res.ok) {
        router.push(`/batches/${body.id}`);
        return;
      }
      setError(
        typeof body?.detail === "string" ? body.detail : `The upload failed (${res.status}).`,
      );
    } catch {
      setError("The server cannot be reached. Try again.");
    }
    setUploading(false);
  };

  return (
    <form onSubmit={handleSubmit} className="p-8 max-w-2xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-100">Upload documents</h1>
        <p className="text-sm text-slate-400 mt-1.5">
          Add one bill of lading, one packing list and one invoice, and choose the type of each
          file.
        </p>
      </div>

      <div className="space-y-2">
        <label htmlFor="files" className="text-sm font-semibold text-slate-300">
          Files (PDF, PNG or JPG, up to {MAX_MB} MB each)
        </label>
        <input
          id="files"
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg"
          disabled={uploading}
          onChange={(event) => {
            addFiles(Array.from(event.target.files ?? []));
            event.target.value = ""; // so that a removed file can be chosen again
          }}
          className="block w-full rounded-xl border-2 border-dashed border-white/10 p-6 text-sm text-slate-400 file:mr-4 file:rounded-lg file:border-0 file:bg-cyan-500 file:px-4 file:py-2 file:text-sm file:font-semibold file:text-slate-950"
        />
      </div>

      <ul className="space-y-3">
        {items.map(({ id, file, type }) => (
          <li
            key={id}
            className="flex items-center gap-3 rounded-xl border border-white/10 px-4 py-3"
          >
            <span className="flex-1 min-w-0 truncate text-sm text-slate-200">{file.name}</span>
            <select
              aria-label={`Document type of ${file.name}`}
              required
              value={type}
              disabled={uploading}
              onChange={(event) => {
                const chosen = event.target.value as Item["type"];
                setItems((prev) =>
                  prev.map((item) => (item.id === id ? { ...item, type: chosen } : item)),
                );
              }}
              className="rounded-lg border border-white/10 bg-slate-900 px-3 py-2 text-sm text-slate-200"
            >
              <option value="">Choose type</option>
              {Object.entries(DOC_TYPES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <button
              type="button"
              aria-label={`Remove ${file.name}`}
              disabled={uploading}
              onClick={() => setItems((prev) => prev.filter((item) => item.id !== id))}
              className="rounded-lg p-1.5 text-slate-400 hover:text-red-400"
            >
              <X className="h-4 w-4" />
            </button>
          </li>
        ))}
      </ul>

      {error && (
        <p
          role="alert"
          className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300"
        >
          {error}
        </p>
      )}

      <button
        type="submit"
        disabled={!ready || uploading}
        className="w-full flex items-center justify-center gap-2 rounded-xl bg-cyan-500 px-6 py-4 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:bg-white/5 disabled:text-slate-500 disabled:cursor-not-allowed"
      >
        {uploading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <FileText className="h-4 w-4" />
        )}
        {uploading ? "Uploading" : "Upload and read documents"}
      </button>
    </form>
  );
}
