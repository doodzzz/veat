import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import type { AuthState } from "../App";
import { api } from "../api";
import { StatusGlyph } from "../components/icons";
import { Banner, Loading } from "../components/ui";

export function Login() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data } = useQuery({ queryKey: ["auth"], queryFn: () => api.get<AuthState>("/auth/state"), staleTime: 0 });
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!data) return <div className="login"><Loading /></div>;
  if (data.authenticated) return <Navigate to="/projects" replace />;
  const setup = data.setup_required;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if (setup && password !== repeat) return setError("The two passwords do not match.");
    setBusy(true);
    try {
      await api.post(setup ? "/auth/setup" : "/auth/login", { password });
      await qc.invalidateQueries({ queryKey: ["auth"] });
      navigate("/projects", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <form className="panel" onSubmit={submit} noValidate>
        <div className="over">Virtual Estate Analysis Tool</div>
        <h1>VEAT</h1>
        <p className="tag">vSphere estate analysis and VCF 9.1 planning</p>
        {setup && <Banner>First start: choose the administrator password (at least {data.min_password_length} characters).</Banner>}
        <label className="field">
          <span>User name</span>
          <input className="input" value="admin" readOnly autoComplete="username" />
        </label>
        <label className="field">
          <span>{setup ? "New password" : "Password"}</span>
          <input className="input" type="password" value={password} autoFocus autoComplete={setup ? "new-password" : "current-password"}
            onChange={(e) => setPassword(e.target.value)} />
        </label>
        {setup && (
          <label className="field">
            <span>Repeat password</span>
            <input className="input" type="password" value={repeat} autoComplete="new-password" onChange={(e) => setRepeat(e.target.value)} />
          </label>
        )}
        <button className="btn primary" disabled={busy || !password}>
          {setup ? "Set password and continue" : "Sign in"}
        </button>
        <div className="err" role="alert">{error && <><StatusGlyph tone="crit" size={16} /><span>{error}</span></>}</div>
      </form>
      <div className="art">
        <p><b>Import once, analyse everywhere.</b> Topology, capacity, hardware compatibility, VCF 9.1 readiness and convergence,
          health findings and sizing from RVTools and VEAT Collector exports, on an appliance that keeps the data on site.</p>
      </div>
    </div>
  );
}
