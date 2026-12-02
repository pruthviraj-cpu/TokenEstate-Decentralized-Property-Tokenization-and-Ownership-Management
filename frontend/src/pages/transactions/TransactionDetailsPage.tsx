import React, { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { auditService } from '../../services/blockchain/auditService';
import type { BlockchainTx } from '../../types';
import { BlockchainTransactionCard } from '../../components/blockchain/BlockchainTransactionCard';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Input';
import { Card, CardHeader, CardContent } from '../../components/ui/Card';
import { Search, ArrowLeft, AlertCircle } from 'lucide-react';

export const TransactionDetailsPage: React.FC = () => {
  const { hash } = useParams<{ hash?: string }>();
  const navigate = useNavigate();

  const [queryHash, setQueryHash] = useState(hash || '');
  const [currentTx, setCurrentTx] = useState<BlockchainTx | null>(null);
  const [recentTxs, setRecentTxs] = useState<BlockchainTx[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [notFoundHash, setNotFoundHash] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setNotFoundHash(null);
      try {
        const list = await auditService.fetchTransactions();
        if (!active) return;
        setRecentTxs(list);

        if (hash) {
          setQueryHash(hash);
          const tx = await auditService.fetchTransactionByHash(hash);
          if (!active) return;
          if (tx) {
            setCurrentTx(tx);
          } else {
            setCurrentTx(null);
            setNotFoundHash(hash);
          }
        } else if (list.length > 0) {
          setCurrentTx(list[0]);
          setQueryHash(list[0].hash);
        }
      } finally {
        if (active) setIsLoading(false);
      }
    };
    load();
    return () => {
      active = false;
    };
  }, [hash]);

  const handleLookup = async () => {
    const trimmed = queryHash.trim();
    if (!trimmed) return;
    setIsLoading(true);
    setNotFoundHash(null);
    try {
      const tx = await auditService.fetchTransactionByHash(trimmed);
      if (tx) {
        setCurrentTx(tx);
        navigate(`/transactions/${trimmed}`, { replace: true });
      } else {
        setCurrentTx(null);
        setNotFoundHash(trimmed);
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Polygon Consensus Transaction Ledger
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            Raw cryptographic state transitions, decoded smart contract event logs, and gas receipts.
          </p>
        </div>

        <Link to="/audit">
          <Button
            variant="outline"
            size="sm"
            leftIcon={<ArrowLeft className="w-4 h-4" />}
          >
            Back to Audit Trail
          </Button>
        </Link>
      </div>

      {/* Query Bar */}
      <Card>
        <CardContent className="p-4">
          <div className="flex gap-2">
            <Input
              placeholder="Search by transaction hash (0x...)"
              value={queryHash}
              onChange={(e) => setQueryHash(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleLookup();
              }}
              className="flex-1 font-mono"
            />
            <Button
              variant="primary"
              size="md"
              onClick={handleLookup}
              isLoading={isLoading}
              leftIcon={<Search className="w-4 h-4" />}
            >
              Lookup Hash
            </Button>
          </div>
        </CardContent>
      </Card>

      {notFoundHash && (
        <Card>
          <CardContent className="p-6 flex items-center gap-3 text-xs text-amber-800 bg-amber-50/70 rounded-xl">
            <AlertCircle className="w-5 h-5 text-amber-600 shrink-0" />
            <div>
              <p className="font-semibold text-sm">Transaction Hash Not Found</p>
              <p className="mt-0.5 font-mono break-all">
                No verified transaction matching "{notFoundHash}" exists in the audit ledger.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Transaction Details Component */}
      {currentTx && <BlockchainTransactionCard tx={currentTx} />}

      {/* Recent Transactions Ledger */}
      {recentTxs.length > 0 && (
        <Card>
          <CardHeader
            title="Recent Indexed Transactions"
            subtitle="Select any recorded blockchain transaction to inspect its state receipt and event logs."
          />
          <CardContent className="space-y-2">
            {recentTxs.map((tx) => {
              const isSelected =
                currentTx?.hash.toLowerCase() === tx.hash.toLowerCase();
              return (
                <Link
                  key={tx.hash}
                  to={`/transactions/${tx.hash}`}
                  className={`block p-3 rounded-lg border text-xs transition-colors ${
                    isSelected
                      ? 'border-slate-900 bg-slate-50'
                      : 'border-slate-200 bg-white hover:border-slate-300'
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                    <span className="font-mono font-semibold text-slate-900 truncate max-w-md">
                      {tx.hash}
                    </span>
                    <span className="font-mono text-slate-500">
                      Block #{tx.blockNumber} · {new Date(tx.timestamp).toLocaleString()}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 font-mono truncate">
                    {tx.functionName}
                  </div>
                </Link>
              );
            })}
          </CardContent>
        </Card>
      )}
    </div>
  );
};
