import { formatDate } from "../services/format";

const CHECKS = [
  ["registered", "Registered on the blockchain"],
  ["commitment_matches", "Certificate data matches the registered hash"],
  ["issuer_authorized", "Issued by an authorised institution"],
  ["not_revoked", "Not revoked"],
];

// Colour follows the verdict: green valid, red altered/invalid/revoked, grey not found, amber unable.
const TONE = {
  AUTHENTIC_VALID: "ok",
  COMMITMENT_MISMATCH: "bad",
  INVALID_ISSUER: "bad",
  REVOKED: "bad",
  UNKNOWN: "neutral",
  SERVICE_UNAVAILABLE: "warn",
};

function checkMark(value) {
  if (value === true) return ["ok", "✓", "Passed"];
  if (value === false) return ["bad", "✗", "Failed"];
  return ["skip", "–", "Not checked"];
}

export default function VerificationResult({ result }) {
  const tone = TONE[result.status] || "bad";
  const d = result.details;
  return (
    <section className="card result" aria-live="polite">
      <div className={`verdict verdict-${tone}`} role="status">
        <strong className="verdict-label">{result.label}</strong>
        <span>{result.message}</span>
      </div>

      {d && (
        <dl className="facts">
          <div><dt>Institution</dt><dd>{d.institution_name}</dd></div>
          <div><dt>Degree / course</dt><dd>{d.degree}</dd></div>
          <div><dt>Department</dt><dd>{d.department}</dd></div>
          <div><dt>Academic year</dt><dd>{d.graduation_year}</dd></div>
          {d.student_name && <div><dt>Student</dt><dd>{d.student_name}</dd></div>}
          {d.percentage && <div><dt>Percentage</dt><dd>{d.percentage}%</dd></div>}
        </dl>
      )}

      <h3>Checks</h3>
      <ul className="checks">
        {CHECKS.map(([key, label]) => {
          const [tone2, symbol, word] = checkMark(result.checks[key]);
          return (
            <li key={key} className={`check check-${tone2}`}>
              <span className="check-mark" aria-hidden="true">{symbol}</span>
              <span>{label}</span>
              <span className="visually-hidden">{word}</span>
            </li>
          );
        })}
      </ul>

      <dl className="facts">
        <div><dt>Certificate ID</dt><dd className="mono">{result.certificate_id}</dd></div>
        <div><dt>Registered</dt><dd>{formatDate(result.registered_at)}</dd></div>
        <div><dt>Issuer account</dt><dd className="mono">{result.issuer || "-"}</dd></div>
        <div><dt>Checked at</dt><dd>{formatDate(result.verified_at)}</dd></div>
      </dl>

      <p className="muted small">
        {result.basis === "institution_record"
          ? "Checked against the institution's stored record and the blockchain. "
          : "Checked against the data you supplied and the blockchain. "}
        {result.note}
      </p>
    </section>
  );
}
