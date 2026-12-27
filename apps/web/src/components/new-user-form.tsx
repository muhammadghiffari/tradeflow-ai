"use client";

import { ErrorMessage } from "@/components/message";
import { api, errorText } from "@/lib/api";
import type { User } from "@/lib/session";
import { useState } from "react";

export function NewUserForm() {
  const [error, setError] = useState("");
  const [created, setCreated] = useState("");
  const [busy, setBusy] = useState(false);

  const create = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setCreated("");
    try {
      const user = await api<User>("/users", "POST", Object.fromEntries(new FormData(form)));
      setCreated(`${user.email} can sign in now, as ${user.role}.`);
      form.reset();
    } catch (reason) {
      setError(errorText(reason));
    }
    setBusy(false);
  };

  return (
    <form method="post" onSubmit={create} className="sheet space-y-5 p-6">
      <div className="space-y-1">
        <label htmlFor="email" className="font-semibold">
          E-mail
        </label>
        <input id="email" name="email" type="email" autoComplete="off" required className="input" />
      </div>
      <div className="space-y-1">
        <label htmlFor="password" className="font-semibold">
          Password
        </label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={12}
          maxLength={200}
          required
          aria-describedby="password-rule"
          className="input"
        />
        <p id="password-rule" className="text-sm text-ink-soft">
          12 to 200 characters.
        </p>
      </div>
      <fieldset className="space-y-1">
        <legend className="font-semibold">Role</legend>
        <label className="flex gap-2">
          <input
            type="radio"
            name="role"
            value="operator"
            defaultChecked
            className="accent-stamp"
          />
          Operator: uploads, checks and approves
        </label>
        <label className="flex gap-2">
          <input type="radio" name="role" value="admin" className="accent-stamp" />
          Admin: the same, and adds users
        </label>
      </fieldset>
      <ErrorMessage>{error}</ErrorMessage>
      <output className="block font-semibold text-good empty:hidden">{created}</output>
      <button type="submit" disabled={busy} className="btn btn-primary">
        Add user
      </button>
    </form>
  );
}
