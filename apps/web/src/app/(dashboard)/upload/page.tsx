"use client";

import { ErrorMessage } from "@/components/message";
import { DOC_TYPES, type DocType } from "@/lib/api";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

const MAX_MB = 20;
const HINTS: Record<DocType, string> = {
  bill_of_lading: "From the carrier: vessel, ports, containers, packages and gross weight.",
  packing_list: "From the exporter: packages, net and gross weight, containers.",
  invoice: "From the exporter: prices, delivery terms, HS codes, tax and business numbers.",
};

// Only in the public demo: fictional files that its recorded answers know, and the 4.5 MB that its host takes at once.
const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
const SAMPLES: Record<string, Record<DocType, string>> = {
  "Set that is accepted": {
    bill_of_lading: "CIPL_HappyPath_CDP_01/BL_MAEU-CT-08842.pdf",
    packing_list: "CIPL_HappyPath_CDP_01/PL_ZSI-2026-0614.pdf",
    invoice: "CIPL_HappyPath_CDP_01/Invoice_ZSI-2026-0614.pdf",
  },
  "Set with a mistake": {
    bill_of_lading: "CIPL_Rejected_CDP_01/BL_EGLV560500223104.pdf",
    packing_list: "CIPL_Rejected_CDP_01/PL_GEC-2026-0311.pdf",
    invoice: "CIPL_Rejected_CDP_01/Invoice_GEC-2026-0311.pdf",
  },
};

export default function UploadPage() {
  const router = useRouter();
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  const sheet = useRef<HTMLFormElement>(null);

  const fillIn = async (paths: Record<DocType, string>) => {
    setError("");
    try {
      for (const [type, path] of Object.entries(paths)) {
        const res = await fetch(`/samples/${path}`);
        if (!res.ok) throw new Error();
        const chosen = new DataTransfer();
        chosen.items.add(new File([await res.blob()], path.split("/")[1]));
        (sheet.current?.elements.namedItem(type) as HTMLInputElement).files = chosen.files;
      }
    } catch {
      setError("The sample documents cannot be loaded. Try again.");
    }
  };

  const upload = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const chosen = new FormData(event.currentTarget);
    const form = new FormData();
    let total = 0;
    for (const type of Object.keys(DOC_TYPES)) {
      const file = chosen.get(type) as File;
      if (file.size > MAX_MB * 1024 * 1024) {
        setError(`${file.name} is larger than ${MAX_MB} MB.`);
        return;
      }
      total += file.size;
      form.append("files", file);
      form.append("doc_types", type);
    }
    if (DEMO && total > 4_000_000) {
      setError("This demo takes up to 4 MB for the three files together.");
      return;
    }
    setUploading(true);
    setError("");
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
    <form ref={sheet} onSubmit={upload} className="mx-auto w-full max-w-5xl space-y-6 p-4 py-8">
      <title>Upload documents - TradeFlow</title>
      <div className="space-y-2">
        <h1>Upload the documents of one shipment</h1>
        <p>
          One file for each paper: PDF, PNG or JPG, up to {MAX_MB} MB. You can also drop a file on
          its field. A photo works when the page is flat, sharp, evenly lit and fills the picture;
          one that cannot be read is refused with advice.
        </p>
      </div>

      {DEMO && (
        <section className="space-y-2">
          <h2>Sample documents</h2>
          <p>Fictional. Choose a set, then upload it. Do not use real documents in this demo.</p>
          <div className="flex flex-wrap gap-2">
            {Object.entries(SAMPLES).map(([name, paths]) => (
              <button key={name} type="button" onClick={() => fillIn(paths)} className="btn">
                {name}
              </button>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {(Object.keys(DOC_TYPES) as DocType[]).map((type) => (
          <div key={type} className="sheet flex flex-col">
            <label
              htmlFor={type}
              className={`paper-${type} px-4 py-2 text-lg font-bold [font-stretch:85%]`}
            >
              {DOC_TYPES[type]}
            </label>
            <div className="flex flex-1 flex-col gap-4 p-4">
              <p id={`${type}-hint`} className="flex-1 text-sm text-ink-soft">
                {HINTS[type]}
              </p>
              <input
                id={type}
                name={type}
                type="file"
                required
                accept=".pdf,.png,.jpg,.jpeg"
                aria-describedby={`${type}-hint`}
                className="w-full min-w-0 border border-dashed border-edge p-3 text-sm file:mb-2 file:mr-3 file:block file:rounded file:border file:border-solid file:border-edge file:bg-white file:px-3 file:py-1.5 file:font-semibold"
              />
            </div>
          </div>
        ))}
      </div>

      <ErrorMessage>{error}</ErrorMessage>
      <button type="submit" disabled={uploading} className="btn btn-primary">
        {uploading ? "Uploading" : "Upload and read"}
      </button>
    </form>
  );
}
