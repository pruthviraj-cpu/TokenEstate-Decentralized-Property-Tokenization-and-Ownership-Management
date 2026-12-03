import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Html5Qrcode } from 'html5-qrcode';
import { Camera, QrCode, Search } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';

/** Scan a TokenEstate QR code (camera) or type a property ID to open its public record. */
export const QRVerificationPage: React.FC = () => {
  const navigate = useNavigate();
  const [ident, setIdent] = useState('');
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scanner = useRef<Html5Qrcode | null>(null);

  const open = (text: string) => {
    const m = text.match(/\/verify\/([^/?#\s]+)/);
    const id = (m ? m[1] : text).trim();
    if (id) navigate(`/verify/${encodeURIComponent(id)}`);
  };

  const stop = async () => {
    try {
      await scanner.current?.stop();
    } catch {
      /* already stopped */
    }
    scanner.current = null;
    setScanning(false);
  };

  const start = async () => {
    setError(null);
    setScanning(true);
    try {
      scanner.current = new Html5Qrcode('qr-reader');
      await scanner.current.start({ facingMode: 'environment' }, { fps: 10, qrbox: 220 }, (text) => {
        stop();
        open(text);
      }, () => undefined);
    } catch (e: any) {
      setError(e?.message || 'Camera unavailable. Type the property ID instead.');
      setScanning(false);
    }
  };

  useEffect(() => () => void stop(), []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">QR Title Verification</h1>
        <p className="text-xs text-slate-500 mt-1">Scan the QR code on a title certificate, or enter its property ID, to see the live registry record.</p>
      </div>
      <Card>
        <CardHeader title="Scan a QR code" subtitle="Works on phones and laptops with a camera" />
        <CardContent className="space-y-4">
          <div id="qr-reader" className={`w-full max-w-sm mx-auto ${scanning ? '' : 'hidden'}`} />
          {!scanning ? (
            <Button leftIcon={<Camera className="w-4 h-4" />} onClick={start}>
              Start camera
            </Button>
          ) : (
            <Button variant="outline" onClick={stop}>
              Stop
            </Button>
          )}
          {error && <p className="text-sm text-red-600">{error}</p>}
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Look up by ID" subtitle="Property UUID or PROP-… code" />
        <CardContent>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              open(ident);
            }}
          >
            <div className="relative flex-1">
              <QrCode className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input className="w-full h-10 pl-9 pr-3 rounded-lg border border-slate-200 text-sm font-mono" value={ident} onChange={(e) => setIdent(e.target.value)} placeholder="PROP-… or UUID" />
            </div>
            <Button type="submit" leftIcon={<Search className="w-4 h-4" />}>
              Verify
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
};

export default QRVerificationPage;
