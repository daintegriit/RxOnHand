import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, setStore } from "../api";
import ThemePicker from "../components/ThemePicker";

export default function Login() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("pharmacist@rxonhand.local");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.login(email, password);
      const me = await api.me();
      if (me.store_id) setStore(me.store_id);
      navigate("/staff");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="spread" style={{ alignItems: "center", marginBottom: 20 }}>
        <div className="wordmark">
          Rx<span>OnHand</span>
        </div>
        <ThemePicker compact />
      </div>
      <div className="panel">
        <h2>Staff sign in</h2>
        <label className="stack" style={{ gap: 4 }}>
          <span className="muted">Email</span>
          <input value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" />
        </label>
        <label className="stack" style={{ gap: 4 }}>
          <span className="muted">Password</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
            autoComplete="current-password"
          />
        </label>
        {error && <div className="notice critical">{error}</div>}
        <button className="primary" onClick={submit} disabled={busy || !password}>
          {busy ? "Signing in" : "Sign in"}
        </button>
        <p className="muted" style={{ fontSize: 13, margin: 0 }}>
          Demo data: pharmacist@rxonhand.local, password pharmacy123
        </p>
      </div>
    </div>
  );
}
