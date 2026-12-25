import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-xl space-y-3 p-8">
      <title>Page not found - TradeFlow</title>
      <h1>This page does not exist</h1>
      <p>
        <Link href="/batches">Go to the declarations</Link>
      </p>
    </main>
  );
}
