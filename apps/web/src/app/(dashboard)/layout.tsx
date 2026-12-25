import { Header } from "@/components/header";
import { getSystem, getUser } from "@/lib/session";
import { redirect } from "next/navigation";

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  const [user, system] = await Promise.all([getUser(), getSystem()]);
  if (!user || !system) redirect("/sign-in");

  return (
    <div className="flex min-h-dvh flex-col">
      <Header user={user} system={system} />
      <main id="main" tabIndex={-1} className="flex min-w-0 flex-1 flex-col outline-none">
        {children}
      </main>
    </div>
  );
}
