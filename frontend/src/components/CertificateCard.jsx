import { useState } from "react";
import { downloadFile } from "../services/api";
import { copyText } from "../services/clipboard";
import { formatDate, shortHash } from "../services/format";
import QRCodeView from "./QRCodeView";
import StatusBadge from "./StatusBadge";

/**
 * Shows one certificate. Used for the student's records (package + verifyUrl supplied)
 * and for the result after issuing.
 */
export default function CertificateCard({ certificate, pkg, verifyUrl, onDownloadPdf, pdfBusy }) {
  const [copied, setCopied] = useState(false);
  const link = verifyUrl || certificate.verify_url;

  async function copyLink() {
    setCopied(await copyText(link));
    setTimeout(() => setCopied(false), 2500);
  }

  function downloadPackage() {
    downloadFile(
      JSON.stringify(pkg, null, 2),
      `${certificate.certificate_id}.json`,
      "application/json"
    );
  }

  return (
    <article className="card cert">
      <header className="cert-head">
        <div>
          <p className="eyebrow">{certificate.institution_name}</p>
          <h3>{certificate.degree}</h3>
          <p className="muted">{certificate.department} · Class of {certificate.graduation_year}</p>
        </div>
        <StatusBadge status={certificate.status} />
      </header>

      <dl className="facts">
        <div><dt>Student</dt><dd>{certificate.student_name}</dd></div>
        <div><dt>Student ID</dt><dd>{certificate.student_id}</dd></div>
        {certificate.percentage && (
          <div><dt>Percentage</dt><dd>{certificate.percentage}%</dd></div>
        )}
        <div><dt>Certificate ID</dt><dd className="mono">{certificate.certificate_id}</dd></div>
        <div><dt>Registered</dt><dd>{formatDate(certificate.registered_at)}</dd></div>
        {certificate.revoked_at && (
          <div><dt>Revoked</dt><dd>{formatDate(certificate.revoked_at)}</dd></div>
        )}
        <div><dt>Commitment</dt><dd className="mono" title={certificate.commitment}>{shortHash(certificate.commitment)}</dd></div>
        <div><dt>Transaction</dt><dd className="mono" title={certificate.tx_hash || ""}>{shortHash(certificate.tx_hash)}</dd></div>
      </dl>

      {(pkg || link) && (
        <footer className="cert-foot">
          {link && <QRCodeView url={link} size={120} />}
          <div className="cert-actions">
            <div className="row">
              {onDownloadPdf && (
                <button type="button" className="btn btn-primary btn-sm" onClick={onDownloadPdf} disabled={pdfBusy}>
                  {pdfBusy ? "Preparing PDF…" : "Download PDF"}
                </button>
              )}
              {link && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={copyLink}>
                  {copied ? "Link copied" : "Copy verification link"}
                </button>
              )}
              {pkg && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={downloadPackage}>
                  Certificate file (.json)
                </button>
              )}
            </div>
            <p className="muted small">
              Share the PDF or the link with an employer: they can scan the QR code or open the link
              to check it. The .json file is the complete private record; share it only with people you choose.
            </p>
            {link && <p className="muted small mono">{link}</p>}
          </div>
        </footer>
      )}
    </article>
  );
}
