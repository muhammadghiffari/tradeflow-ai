import { NewUserForm } from "@/components/new-user-form";
import { getUser } from "@/lib/session";
import { notFound } from "next/navigation";

export default async function UsersPage() {
  if ((await getUser())?.role !== "admin") notFound(); // the API refuses them too

  return (
    <div className="mx-auto w-full max-w-xl space-y-6 p-4 py-8">
      <title>Add user - TradeFlow</title>
      <div className="space-y-2">
        <h1>Add a user to your company</h1>
        <p>
          The new user sees all declarations of your company. Give them the password yourself:
          TradeFlow sends no e-mail, and a password cannot be changed here yet.
        </p>
      </div>
      <NewUserForm />
    </div>
  );
}
