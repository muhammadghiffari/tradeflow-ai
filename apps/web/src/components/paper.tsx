"use client";

import { type Batch, DOC_TYPES, type DocType, api, errorText } from "@/lib/api";
import { useCallback, useEffect, useRef, useState } from "react";

/** For each page: where the text of a field is printed, as [x0, y0, x1, y1] in parts of the page. */
type Pages = Record<string, number[][]>[];

export interface Place {
  docType: DocType;
  key?: string; // the field to mark
  page?: number | null; // when it is not known, the first page where the text is printed
}

/** One page of one document, with the text of the chosen field marked as with a highlighter pen. */
export function Paper({
  batch,
  place,
  onTurn,
}: { batch: Batch; place: Place; onTurn: (place: Place) => void }) {
  const [found, setFound] = useState<Record<string, Pages>>({});
  const [error, setError] = useState("");
  const [shown, setShown] = useState(""); // the address of the picture that is on screen
  const frame = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);

  const { docType, key } = place;
  const document = batch.documents.find((d) => d.doc_type === docType);
  const documentId = document?.id ?? "";
  const url = `/batches/${batch.id}/documents/${documentId}`;
  const pages = found[documentId];
  const printedOn = pages?.findIndex((marks) => key !== undefined && marks[key]) ?? -1;
  const number = place.page ?? Math.max(printedOn, 0) + 1;
  const marks = (key !== undefined && pages?.[number - 1]?.[key]) || [];
  const src = `/api${url}/pages/${number}`;
  const first = marks[0];

  useEffect(() => {
    if (!documentId || pages) return;
    let left = false;
    api<Pages>(`${url}/pages`).then(
      (answer) => !left && setFound((others) => ({ ...others, [documentId]: answer })),
      (reason) => !left && setError(errorText(reason)),
    );
    return () => {
      left = true;
    };
  }, [documentId, pages, url]);

  const scrollToMark = useCallback(() => {
    if (!frame.current || !sheet.current || !first) return;
    const [x, y] = [(first[0] + first[2]) / 2, (first[1] + first[3]) / 2];
    // not scrollIntoView: that would also move the page under the field that is being typed in
    frame.current.scrollTo({
      left: x * sheet.current.offsetWidth - frame.current.clientWidth / 2,
      top: y * sheet.current.offsetHeight - frame.current.clientHeight / 2,
    });
  }, [first]);

  useEffect(() => {
    if (shown !== src) return;
    scrollToMark();
    window.addEventListener("resize", scrollToMark); // a phone that is turned, for example
    return () => window.removeEventListener("resize", scrollToMark);
  }, [shown, src, scrollToMark]);

  return (
    <section aria-label="Documents" className="flex min-h-0 min-w-0 flex-col">
      <div className="flex gap-1 px-2 pt-2 lg:px-4">
        {(Object.keys(DOC_TYPES) as DocType[]).map((type) => (
          <button
            key={type}
            type="button"
            aria-pressed={type === docType}
            onClick={() => onTurn({ docType: type, page: 1 })}
            className={`paper-${type} min-h-9 rounded-t border-t-4 px-3 text-sm font-bold [font-stretch:85%] ${type === docType ? "border-stamp" : "border-transparent"}`}
          >
            {DOC_TYPES[type]}
          </button>
        ))}
      </div>
      <div className={`paper-${docType} flex min-h-0 flex-1 flex-col p-1.5 lg:p-2`}>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 pb-1.5 text-sm">
          {pages && pages.length > 1 && (
            <>
              <button
                type="button"
                className="btn"
                disabled={number <= 1}
                onClick={() => onTurn({ ...place, page: number - 1 })}
              >
                Previous page
              </button>
              <button
                type="button"
                className="btn"
                disabled={number >= pages.length}
                onClick={() => onTurn({ ...place, page: number + 1 })}
              >
                Next page
              </button>
            </>
          )}
          {pages && (
            <p aria-live="polite">
              Page {number} of {pages.length}
            </p>
          )}
          {document && (
            <a
              href={`/api${url}/file`}
              target="_blank"
              rel="noreferrer"
              className="ml-auto min-w-0 truncate"
            >
              Open {document.filename}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          )}
        </div>
        {document?.warning && (
          <p className="bg-white px-3 py-2 text-sm font-medium text-bad">
            {document.warning} Compare every letter and digit.
          </p>
        )}
        <section
          ref={frame}
          // biome-ignore lint/a11y/noNoninteractiveTabindex: what scrolls must be reachable by keyboard
          tabIndex={0}
          aria-label={`Picture of the ${DOC_TYPES[docType].toLowerCase()}, page ${number}`}
          className="min-h-0 flex-1 overflow-auto bg-white"
        >
          {error && (
            <p role="alert" className="p-4 text-sm text-bad">
              {error}
            </p>
          )}
          <div ref={sheet} className="relative w-full min-w-[46rem]">
            {/* next/image would keep a copy of a private document on the server */}
            <img
              key={src}
              src={src}
              alt={`${DOC_TYPES[docType]}, page ${number}. The original file has the text.`}
              className="block w-full"
              onLoad={() => {
                setShown(src);
                setError("");
              }}
              onError={() => setError("The page cannot be shown. Open the file instead.")}
            />
            {shown === src &&
              marks.map(([x0, y0, x1, y1]) => (
                <span
                  key={`${x0} ${y0}`}
                  aria-hidden
                  className="mark absolute"
                  style={{
                    left: `${x0 * 100}%`,
                    top: `${y0 * 100}%`,
                    width: `${(x1 - x0) * 100}%`,
                    height: `${(y1 - y0) * 100}%`,
                  }}
                />
              ))}
          </div>
        </section>
      </div>
    </section>
  );
}
