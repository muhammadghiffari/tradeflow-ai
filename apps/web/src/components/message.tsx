/** What went wrong, read aloud at once. */
export function ErrorMessage({ children }: { children: React.ReactNode }) {
  return (
    <div role="alert" className="empty:!mt-0">
      {children && (
        <p className="border-l-4 border-bad bg-white px-3 py-2 text-sm font-medium text-bad">
          {children}
        </p>
      )}
    </div>
  );
}
