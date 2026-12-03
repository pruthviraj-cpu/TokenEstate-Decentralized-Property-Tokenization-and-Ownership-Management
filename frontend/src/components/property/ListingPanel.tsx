import React, { useState } from 'react';
import { parseEther } from 'ethers';
import { Tag } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../ui/Card';
import { Button } from '../ui/Button';
import { useToast } from '../../context/ToastContext';
import { errorMessage, formatWei, propertiesApi, type ApiProperty } from '../../services/api/tokenestate';
import { APP_CONFIG } from '../../constants';

/** Owner-only: list a tokenized, unencumbered title on the marketplace. */
export const ListingPanel: React.FC<{ property: ApiProperty; onChange: () => void }> = ({ property, onChange }) => {
  const toast = useToast();
  const [price, setPrice] = useState('');
  const [inr, setInr] = useState('');
  const [busy, setBusy] = useState(false);
  const sym = APP_CONFIG.network.currencySymbol;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (property.registration_status !== 'TOKENIZED') return null;
  return (
    <Card>
      <CardHeader title="Marketplace listing" subtitle="Buyers deposit the asking price into escrow; nothing moves until you accept and a registrar approves." />
      <CardContent>
        {property.is_listed ? (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm">
              Listed at <strong>{formatWei(property.listing_price_wei)} {sym}</strong>
              {property.listing_price_inr ? ` (≈ ₹${Number(property.listing_price_inr).toLocaleString('en-IN')})` : ''}
            </p>
            <Button variant="outline" size="sm" isLoading={busy} onClick={() => run(() => propertiesApi.unlist(property.id), 'Listing removed')}>
              Remove listing
            </Button>
          </div>
        ) : (
          <div className="flex flex-col sm:flex-row gap-2">
            <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm flex-1" placeholder={`Asking price in ${sym}`} value={price} onChange={(e) => setPrice(e.target.value)} />
            <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm w-44" placeholder="Reference price (₹, optional)" value={inr} onChange={(e) => setInr(e.target.value)} />
            <Button
              size="sm"
              leftIcon={<Tag className="w-4 h-4" />}
              isLoading={busy}
              disabled={!price}
              onClick={() => {
                let wei: bigint;
                try {
                  wei = parseEther(price.trim());
                } catch {
                  return toast.error('Enter a valid amount, e.g. 1.5');
                }
                if (wei <= 0n) return toast.error('Price must be greater than zero');
                run(() => propertiesApi.list(property.id, wei.toString(), inr || undefined), 'Listed on the marketplace');
              }}
            >
              List for sale
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
};
