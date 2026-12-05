import { type FormEvent, useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api, ApiError } from "../api";
import { Logo } from "../components/Logo";
import { useT } from "../i18n";

type Props = { onLogin: (session: Schemas["Session"]) => void };

export function Login({ onLogin }: Props) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onLogin(await api.login({ username: username.trim(), password }));
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "error.generic"));
      setBusy(false);
    }
  }

  return (
    <main className="page page-narrow">
      <Logo variant="stacked" className="login-logo" />
      <form className="card form" onSubmit={submit} aria-labelledby="login-title">
        <h1 id="login-title">
          <FormattedMessage id="login.title" />
        </h1>
        <label>
          <FormattedMessage id="login.username" />
          <input
            name="username"
            autoComplete="username"
            dir="ltr"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label>
          <FormattedMessage id="login.password" />
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            dir="ltr"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p role="alert" className="error">
            {t(error.key, error.params, "error.generic")}
          </p>
        )}
        <button type="submit" className="primary" disabled={busy}>
          <FormattedMessage id={busy ? "login.submitting" : "login.submit"} />
        </button>
      </form>
    </main>
  );
}
