import { HistoryTable } from "@/components/history-table";

export default function AuditPage() {
  return (
    <div className="p-8 space-y-6 max-w-7xl mx-auto">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold text-slate-100">History</h1>
        <p className="text-sm text-slate-400">
          Everything that happened in your company, the newest first. Rows are only added, never changed.
        </p>
      </div>
      <HistoryTable path="/history" showBatch />
    </div>
  );
}
