import { HistoryList } from "@/components/history-list";

export default function AuditPage() {
  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 p-4 py-8">
      <title>History - TradeFlow</title>
      <div className="space-y-2">
        <h1>History of your company</h1>
        <p>Newest first, in Jakarta time. Entries are only added, never changed.</p>
      </div>
      <HistoryList path="/history" showBatch />
    </div>
  );
}
