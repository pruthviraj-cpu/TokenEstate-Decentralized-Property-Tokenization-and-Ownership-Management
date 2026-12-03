import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import QRCode from 'qrcode';
import { AlertTriangle, CheckCircle2, Download, ShieldCheck, XCircle } from 'lucide-react';
import { publicApi, shortHash, DOC_TYPE_LABELS } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { EncumbranceBadge, RegistryStatusBadge } from '../../components/common/ChainBits';
import { ParcelMap } from '../../components/map/ParcelMap';
import { APP_CONFIG } from '../../constants';

const Check: React.FC<{ ok: boolean | null | undefined; label: string; detail?: React.ReactNode }> = ({ ok, label, detail }) => (
  <li className="flex items-start gap-2 text-sm">
    {ok ? <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" /> : ok === false ? <XCircle className="w-5 h-5 text-red-600 shrink-0" /> : <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0" />}
    <span>
      <span className="font-medium text-slate-900">{label}</span>
      {detail && <span className="block text-xs text-slate-500">{detail}</span>}
    </span>
  </li>
);

/** Public, no-login verification page that a printed QR code points to. */
export const PublicVerifyPage: React.FC = () => {
  const { id = '' } = useParams<{ id: string }>();
  const { data: p, loading, error } = useAsync(() => publicApi.property(id), [id]);
  const [qr, setQr] = useState<string | null>(null);
  const url = `${window.location.origin}/verify/${p?.id || id}`;

  useEffect(() => {
    QRCode.toDataURL(url, { margin: 1, width: 240 }).then(setQr).catch(() => setQr(null));
  }, [url]);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between">
          <Link to="/" className="font-bold text-slate-900">
            {APP_CONFIG.appName}
          </Link>
          <span className="text-xs text-slate-500 inline-flex items-center gap-1">
            <ShieldCheck className="w-4 h-4" /> Public title verification
          </span>
        </div>
      </header>
      <main className="max-w-5xl mx-auto px-4 py-8 space-y-6">
        {loading && <p className="text-sm text-slate-500">Checking the registry…</p>}
        {error && (
          <div className="p-6 bg-white rounded-xl border border-red-200">
            <p className="font-semibold text-red-700">No public record found for “{id}”.</p>
            <p className="text-sm text-slate-500 mt-1">The identifier may be wrong, or the parcel has not been confirmed on-chain yet.</p>
          </div>
        )}
        {p && (
          <>
            <div className="flex flex-col md:flex-row gap-6">
              <div className="flex-1 bg-white rounded-xl border border-slate-200 p-6 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-xl font-bold text-slate-900">{p.title}</h1>
                  <RegistryStatusBadge status={p.registration_status} />
                  <EncumbranceBadge value={p.encumbrance} />
                </div>
                <p className="text-sm text-slate-600">
                  {p.property_type} · Survey {p.survey_number} · {p.city}, {p.district}, {p.state}
                  {p.ulpin && <> · ULPIN {p.ulpin}</>}
                </p>
                <p className="text-xs text-slate-500 font-mono">{p.property_id}</p>
                <p className="text-sm">
                  Registered owner: <span className="font-mono">{p.owner}</span>
                </p>
              </div>
              <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-col items-center gap-2">
                {qr && <img src={qr} alt="QR code linking to this page" className="w-40 h-40" />}
                {qr && (
                  <a href={qr} download={`tokenestate-${p.property_id}.png`} className="text-xs text-blue-700 inline-flex items-center gap-1">
                    <Download className="w-3 h-3" /> Download QR
                  </a>
                )}
              </div>
            </div>

            <div className="grid md:grid-cols-2 gap-6">
              <section className="bg-white rounded-xl border border-slate-200 p-6">
                <h2 className="font-semibold mb-3">Live on-chain checks</h2>
                <ul className="space-y-3">
                  <Check ok={p.on_chain.reachable} label="Registry reachable" detail={`Chain ${p.on_chain.chain_id ?? '—'}`} />
                  <Check ok={p.on_chain.status === 'VERIFIED'} label={`Registry status: ${p.on_chain.status ?? 'unknown'}`} detail="Only VERIFIED titles can be traded" />
                  <Check ok={p.on_chain.metadata_verified} label="Record matches the anchored metadata hash" detail={<span className="font-mono">{shortHash(p.on_chain.metadata_hash, 10)}</span>} />
                  <Check ok={p.on_chain.owner_matches} label="Registry owner matches this record" detail={p.on_chain.owner ?? undefined} />
                  <Check ok={p.encumbrance.status === 'CLEAR'} label="Free of liens and caveats" detail={`${p.encumbrance.active_liens} lien(s), ${p.encumbrance.open_caveats} caveat(s)`} />
                  {p.title_nft && <Check ok label={`Title NFT #${p.title_nft.token_id.slice(0, 12)}…`} detail="Non-transferable except through registry escrow" />}
                  {p.attestation && (
                    <Check
                      ok
                      label="Officer attestation (EAS)"
                      detail={
                        p.attestation.url ? (
                          <a className="text-blue-700" href={p.attestation.url} target="_blank" rel="noreferrer">
                            {shortHash(p.attestation.uid, 10)}
                          </a>
                        ) : (
                          <span className="font-mono">{shortHash(p.attestation.uid, 10)}</span>
                        )
                      }
                    />
                  )}
                </ul>
              </section>
              <section className="bg-white rounded-xl border border-slate-200 p-6">
                <h2 className="font-semibold mb-3">Anchored documents</h2>
                {p.documents.length === 0 && <p className="text-sm text-slate-500">No verified documents.</p>}
                <ul className="space-y-2 text-sm">
                  {p.documents.map((d) => (
                    <li key={d.keccak256_hash} className="flex items-center justify-between gap-2">
                      <span>{DOC_TYPE_LABELS[d.doc_type]}</span>
                      <span className="font-mono text-xs text-slate-500">{shortHash(d.keccak256_hash)}</span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-slate-500 mt-4">
                  Have a copy of one of these documents? Check it against the anchored hash with the{' '}
                  <Link to="/verification/document" className="text-blue-700">
                    tamper check
                  </Link>
                  .
                </p>
              </section>
            </div>

            {p.boundary && (
              <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
                <h2 className="font-semibold">Mapped boundary</h2>
                <ParcelMap parcels={[{ id: p.id, boundary: p.boundary, label: p.title, highlight: true }]} />
                {p.boundary_hash && <p className="text-xs text-slate-500 font-mono">boundary hash {p.boundary_hash}</p>}
              </section>
            )}
            <p className="text-[11px] text-slate-400">{APP_CONFIG.legalDisclaimer}</p>
          </>
        )}
      </main>
    </div>
  );
};

export default PublicVerifyPage;
