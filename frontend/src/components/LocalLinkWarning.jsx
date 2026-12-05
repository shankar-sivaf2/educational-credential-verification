// QR codes and shared links are only useful if the address works on the OTHER person's device.
const LOCAL = new Set(["localhost", "127.0.0.1", "::1", "0.0.0.0"]);

export function isLocalUrl(url) {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return LOCAL.has(host) || host.endsWith(".local");
  } catch {
    return false;
  }
}

export default function LocalLinkWarning({ url }) {
  if (!url || !isLocalUrl(url)) return null;
  return (
    <div className="alert alert-warn" role="note">
      This link points to <strong>{new URL(url).host}</strong>, which only works on this computer. A
      phone or an employer cannot open it. Set <code>PUBLIC_BASE_URL</code> in <code>backend\.env</code> to
      an address they can reach, then restart the backend.
    </div>
  );
}
