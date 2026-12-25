import type { Metadata } from "next";
import { connection } from "next/server";
import "./globals.css";

export const metadata: Metadata = {
  description: "Check shipping documents and submit an import declaration to a CEISA simulator.",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  await connection(); // every page is made for its request, because the script nonce of src/proxy.ts changes
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
