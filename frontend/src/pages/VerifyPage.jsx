import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import VerificationResult from "../components/VerificationResult";
import { errorMessage } from "../services/api";
import * as verificationService from "../services/verificationService";

const MODES = [
  ["id", "Certificate ID"],
  ["file", "Upload file"],
  ["text", "Paste JSON"],
];

export default function VerifyPage() {
  const [params, setParams] = useSearchParams();
  // QR codes and shareable links use ?certificate_id=...; older links used ?cert=...
  const linkedId = (params.get("certificate_id") || params.get("cert") || "").trim();

  const [mode, setMode] = useState("id");
  const [certId, setCertId] = useState(linkedId);
  const [file, setFile] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  async function run(task) {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await task());
    } catch (err) {
      setError(err.response ? errorMessage(err) : err.message);
    } finally {
      setBusy(false);
    }
  }

  // Opened from a QR code or a shared link: verify that certificate straight away.
  useEffect(() => {
    if (!linkedId) return;
    setMode("id");
    setCertId(linkedId);
    run(() => verificationService.verifyById(linkedId));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [linkedId]);

  function handleSubmit(event) {
    event.preventDefault();
    if (mode === "id") {
      const id = certId.trim();
      if (!id) return setError("Enter a certificate ID first.");
      setParams({ certificate_id: id }); // makes the address shareable; the effect above verifies
      if (id === linkedId) run(() => verificationService.verifyById(id));
      return undefined;
    }
    if (mode === "file") {
      if (!file) return setError("Choose a certificate file first.");
      return run(() => verificationService.verifyFile(file));
    }
    return run(async () => {
      let parsed;
      try {
        parsed = JSON.parse(text);
      } catch {
        throw new Error("That text is not valid JSON. Paste the whole certificate file.");
      }
      return verificationService.verifyPackage(parsed);
    });
  }

  function switchMode(next) {
    setMode(next);
    setResult(null);
    setError("");
  }

  return (
    <section className="narrow">
      <h1>Verify a certificate</h1>
      <p className="muted">
        Check a certificate without contacting the institution. Every check is made against the
        blockchain record.
      </p>

      <form className="card form" onSubmit={handleSubmit}>
        <div className="tabs" role="tablist">
          {MODES.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={mode === key}
              className={mode === key ? "tab active" : "tab"}
              onClick={() => switchMode(key)}
            >
              {label}
            </button>
          ))}
        </div>

        {mode === "id" && (
          <label>
            Certificate ID
            <input value={certId} onChange={(e) => setCertId(e.target.value)} placeholder="CERT-2026-8001" />
          </label>
        )}
        {mode === "file" && (
          <label>
            Certificate file (.json, max 64 KB)
            <input type="file" accept=".json,application/json" onChange={(e) => { setFile(e.target.files?.[0] || null); setResult(null); setError(""); }} />
          </label>
        )}
        {mode === "text" && (
          <label>
            Certificate JSON
            <textarea rows={10} value={text} onChange={(e) => { setText(e.target.value); setResult(null); setError(""); }}
              placeholder='{"schema": "ecv-cert/2", ...}' spellCheck={false} className="mono" />
          </label>
        )}

        {error && <div className="alert alert-bad" role="alert">{error}</div>}

        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? "Verifying…" : "Verify certificate"}
        </button>
        <p className="muted small">
          {mode === "id"
            ? "Checks the institution's stored record against the blockchain. Some personal details are hidden."
            : "The file is checked in memory and is not stored."}
        </p>
      </form>

      {result && <VerificationResult result={result} />}
    </section>
  );
}
