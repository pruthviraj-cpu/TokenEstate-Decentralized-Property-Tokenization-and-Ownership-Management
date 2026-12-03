import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useWallet } from '../../context/WalletContext';
import { walletService } from '../../services/blockchain/walletService';
import { propertyService } from '../../services/blockchain/propertyService';
import { IPFSService } from '../../services/ipfs/ipfsService';

import { Card, CardHeader, CardContent, CardFooter } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Input';
import { Select } from '../../components/ui/Select';
import { HashDisplay } from '../../components/ui/HashDisplay';
import { AddressDisplay } from '../../components/ui/AddressDisplay';
import { ExplorerLink } from '../../components/ui/ExplorerLink';
import { APP_CONFIG } from '../../constants';
import { ParcelDrawMap } from '../../components/map/ParcelMap';
import { DocumentsPanel } from '../../components/property/DocumentsPanel';
import { propertiesApi, type ApiDocument, type GeoJSONPolygon } from '../../services/api/tokenestate';
import {
  CheckCircle2,
  Loader2,
  Building,
  UserCheck,
  FileText,
  FileCheck2,
  ShieldCheck,
  ArrowRight,
  ArrowLeft,
} from 'lucide-react';

export const PropertyRegisterPage: React.FC = () => {
  const navigate = useNavigate();
  const { user, hasVerifiedWallet } = useAuth();
  const { wallet, connectWallet } = useWallet();
  const [currentStep, setCurrentStep] = useState(1);

  const verifiedAddress = user?.wallet_address || wallet.address || '';

  // Form State
  const [formData, setFormData] = useState({
    title: '',
    surveyNumber: '',
    propertyType: 'Residential' as 'Residential' | 'Commercial' | 'Agricultural' | 'Industrial',
    address: '',
    city: 'Pune',
    state: 'Maharashtra',
    district: 'Pune',
    pinCode: '411001',
    areaSqFt: 2400,
    landType: 'Freehold Non-Agricultural (NA)',
    lat: 18.5204,
    lng: 73.8567,
    ownerWallet: verifiedAddress,
    ownershipType: 'Sole Ownership' as 'Sole Ownership' | 'Joint Tenancy' | 'Corporate Title',
    valuationInINR: 28500000,
    valuationInMATIC: 42500,
  });

  useEffect(() => {
    if (user?.wallet_address) {
      setFormData(prev => ({ ...prev, ownerWallet: user.wallet_address }));
    }
  }, [user?.wallet_address]);

  const [boundary, setBoundary] = useState<GeoJSONPolygon | null>(null);
  const [ulpin, setUlpin] = useState('');
  const [uploadedDocs, setUploadedDocs] = useState<ApiDocument[]>([]);

  // Step 5 Blockchain execution state
  const [txState, setTxState] = useState<{
    status: 'idle' | 'preparing' | 'signing' | 'confirming' | 'confirmed' | 'failed';
    txHash?: string;
    blockNumber?: number;
    newPropertyId?: string;
    error?: string;
  }>({ status: 'idle' });

  const walletMatchesAccount =
    Boolean(wallet.isConnected && wallet.address && user?.wallet_address) &&
    wallet.address!.toLowerCase() === user!.wallet_address.toLowerCase();

  const handleExecuteRegistration = async () => {
    if (!user || !hasVerifiedWallet) {
      setTxState({
        status: 'failed',
        error: 'You must verify your MetaMask wallet before registering a property.',
      });
      return;
    }

    if (!formData.title.trim() || !formData.surveyNumber.trim() || !formData.address.trim()) {
      setTxState({
        status: 'failed',
        error: 'Please fill in Property Title, Survey Number, and Address before submitting.',
      });
      return;
    }

    setTxState({ status: 'preparing' });

    try {
      let activeAddress = wallet.address;
      if (!wallet.isConnected || !activeAddress) {
        const connected = await connectWallet('metamask');
        activeAddress = connected.address;
      }

      if (!activeAddress || activeAddress.toLowerCase() !== user.wallet_address.toLowerCase()) {
        throw new Error(
          `Connected MetaMask account (${activeAddress || 'none'}) does not match your verified account wallet (${user.wallet_address}). Please switch accounts in MetaMask.`,
        );
      }

      await walletService.ensureTargetNetwork();

      setTxState({ status: 'signing' });
      const signatureMessage =
        `TokenEstate Property Registration Authorization\n` +
        `Owner Wallet: ${user.wallet_address}\n` +
        `Survey Number: ${formData.surveyNumber.trim()}\n` +
        `Title: ${formData.title.trim()}\n` +
        `Area: ${Number(formData.areaSqFt)}\n` +
        `City: ${formData.city.trim()}\n` +
        `Timestamp: ${new Date().toISOString()}`;

      const walletSignature = await walletService.signMessage(signatureMessage, activeAddress);

      setTxState({ status: 'confirming' });
      const result = await propertyService.registerProperty({
        title: formData.title.trim() || `Cadastral Parcel ${formData.surveyNumber}`,
        surveyNumber: formData.surveyNumber.trim(),
        propertyType: formData.propertyType,
        address: formData.address.trim(),
        city: formData.city.trim(),
        state: formData.state.trim(),
        district: formData.district.trim(),
        pinCode: formData.pinCode.trim(),
        areaSqFt: Number(formData.areaSqFt),
        landType: formData.landType,
        coordinates: { lat: Number(formData.lat), lng: Number(formData.lng) },
        currentOwnerAddress: user.wallet_address,
        ownershipType: formData.ownershipType,
        valuationInINR: Number(formData.valuationInINR),
        valuationInMATIC: Number(formData.valuationInMATIC),
        image: '/src/assets/images/property_pune_villa_1790929193894.jpg',
        documents: [],
        boundaryGeojson: boundary || undefined,
        ulpin: ulpin.trim() ? ulpin.trim().toUpperCase() : undefined,
        walletSignature,
        signatureMessage,
      });

      setTxState({
        status: 'confirmed',
        txHash: result.txHash,
        blockNumber: result.blockNumber,
        newPropertyId: result.property.id,
      });
    } catch (err: any) {
      setTxState({
        status: 'failed',
        error: err?.message || 'Smart contract transaction rejected by user or RPC.',
      });
    }
  };

  const stepsHeader = [
    { num: 1, title: 'Parcel Details', icon: <Building className="w-4 h-4" /> },
    { num: 2, title: 'Title & Ownership', icon: <UserCheck className="w-4 h-4" /> },
    { num: 3, title: 'Parcel Boundary', icon: <FileText className="w-4 h-4" /> },
    { num: 4, title: 'Review Dossier', icon: <FileCheck2 className="w-4 h-4" /> },
    { num: 5, title: 'Blockchain Anchor', icon: <ShieldCheck className="w-4 h-4" /> },
  ];

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Page Title */}
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
          Cadastral Land Parcel Registration
        </h1>
        <p className="text-xs text-slate-500 mt-1">
          Initiate statutory property intake. All geographic surveys and revenue deeds will be anchored to Polygon state.
        </p>
      </div>

      {!walletMatchesAccount && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <span>
            {!wallet.isConnected
              ? `MetaMask is disconnected. Connect your verified wallet (${user?.wallet_address}) to sign and submit property registration.`
              : `MetaMask account mismatch: connected (${wallet.address}) does not match your verified account wallet (${user?.wallet_address}).`}
          </span>
          <Button variant="outline" size="sm" onClick={() => connectWallet('metamask')}>
            Connect MetaMask
          </Button>
        </div>
      )}

      {/* Stepper Navigation */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 border-b border-slate-200 pb-4">
        {stepsHeader.map(s => {
          const isDone = currentStep > s.num;
          const isCurrent = currentStep === s.num;
          return (
            <div
              key={s.num}
              className={`p-2 rounded-lg border text-xs flex items-center gap-2 ${
                isDone
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : isCurrent
                  ? 'border-slate-900 bg-slate-50 text-slate-900 font-semibold'
                  : 'border-slate-200 bg-white text-slate-400'
              }`}
            >
              <div
                className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-mono ${
                  isDone
                    ? 'bg-emerald-600 text-white'
                    : isCurrent
                    ? 'bg-slate-900 text-white'
                    : 'bg-slate-100 text-slate-500'
                }`}
              >
                {isDone ? <CheckCircle2 className="w-3.5 h-3.5" /> : s.num}
              </div>
              <span className="truncate">{s.title}</span>
            </div>
          );
        })}
      </div>

      {/* Step 1: Parcel Details */}
      {currentStep === 1 && (
        <Card>
          <CardHeader
            title="Step 1: Geographic & Municipal Parcel Details"
            subtitle="Enter the formal cadastral survey boundary specifications as documented by the Revenue Department."
          />
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label="Property Dossier Title"
                placeholder="e.g., Riverside Courtyard Residence"
                value={formData.title}
                onChange={e => setFormData({ ...formData, title: e.target.value })}
                required
              />
              <Input
                label="Cadastral Revenue Survey Number"
                placeholder="e.g., SRV-MH-PUN-512/3B"
                value={formData.surveyNumber}
                onChange={e => setFormData({ ...formData, surveyNumber: e.target.value })}
                required
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <Select
                label="Property Classification"
                value={formData.propertyType}
                onChange={e => setFormData({ ...formData, propertyType: e.target.value as any })}
                options={[
                  { value: 'Residential', label: 'Residential' },
                  { value: 'Commercial', label: 'Commercial' },
                  { value: 'Agricultural', label: 'Agricultural' },
                  { value: 'Industrial', label: 'Industrial' },
                ]}
              />
              <Input
                label="Total Parcel Area (sq.ft)"
                type="number"
                value={formData.areaSqFt}
                onChange={e => setFormData({ ...formData, areaSqFt: Number(e.target.value) })}
                required
              />
              <Input
                label="Land Tenure / Classification"
                placeholder="e.g., Freehold Non-Agricultural (NA)"
                value={formData.landType}
                onChange={e => setFormData({ ...formData, landType: e.target.value })}
              />
            </div>

            <Input
              label="Physical Postal Address"
              placeholder="e.g., Plot 14, Koregaon Park North Avenue"
              value={formData.address}
              onChange={e => setFormData({ ...formData, address: e.target.value })}
              required
            />

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <Input
                label="City / Taluka"
                value={formData.city}
                onChange={e => setFormData({ ...formData, city: e.target.value })}
              />
              <Input
                label="District"
                value={formData.district}
                onChange={e => setFormData({ ...formData, district: e.target.value })}
              />
              <Input
                label="State"
                value={formData.state}
                onChange={e => setFormData({ ...formData, state: e.target.value })}
              />
              <Input
                label="PIN Code"
                value={formData.pinCode}
                onChange={e => setFormData({ ...formData, pinCode: e.target.value })}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
              <Input
                label="GPS Latitude"
                type="number"
                step="0.0001"
                value={formData.lat}
                onChange={e => setFormData({ ...formData, lat: Number(e.target.value) })}
              />
              <Input
                label="GPS Longitude"
                type="number"
                step="0.0001"
                value={formData.lng}
                onChange={e => setFormData({ ...formData, lng: Number(e.target.value) })}
              />
            </div>
          </CardContent>
          <CardFooter>
            <div className="flex justify-end w-full">
              <Button
                variant="primary"
                onClick={() => setCurrentStep(2)}
                disabled={!formData.surveyNumber.trim()}
                rightIcon={<ArrowRight className="w-4 h-4" />}
              >
                Proceed to Title Information
              </Button>
            </div>
          </CardFooter>
        </Card>
      )}

      {/* Step 2: Ownership Information */}
      {currentStep === 2 && (
        <Card>
          <CardHeader
            title="Step 2: Legal Ownership & Beneficiary Structure"
            subtitle="Link the verified Web3 wallet address representing the statutory beneficiary."
          />
          <CardContent className="space-y-4">
            <Input
              label="Primary Owner Wallet Address (Polygon)"
              value={formData.ownerWallet}
              onChange={e => setFormData({ ...formData, ownerWallet: e.target.value })}
              helperText="The private key of this address will hold minting and conveyancing rights."
              required
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Select
                label="Title Ownership Type"
                value={formData.ownershipType}
                onChange={e => setFormData({ ...formData, ownershipType: e.target.value as any })}
                options={[
                  { value: 'Sole Ownership', label: 'Sole Ownership' },
                  { value: 'Joint Tenancy', label: 'Joint Tenancy' },
                  { value: 'Corporate Title', label: 'Corporate Title' },
                ]}
              />

              <Input
                label="Current Cadastral Valuation (INR)"
                type="number"
                value={formData.valuationInINR}
                onChange={e =>
                  setFormData({
                    ...formData,
                    valuationInINR: Number(e.target.value),
                    valuationInMATIC: Math.round(Number(e.target.value) / 670),
                  })
                }
              />
            </div>

            <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 text-xs space-y-1">
              <span className="font-semibold text-slate-800">Equivalent Token Valuation:</span>
              <p className="font-mono text-slate-700 text-sm">
                {formData.valuationInMATIC.toLocaleString()} MATIC (Estimated via Polygon Oracle)
              </p>
            </div>
          </CardContent>
          <CardFooter>
            <Button variant="outline" onClick={() => setCurrentStep(1)} leftIcon={<ArrowLeft className="w-4 h-4" />}>
              Back
            </Button>
            <Button
              variant="primary"
              onClick={() => setCurrentStep(3)}
              rightIcon={<ArrowRight className="w-4 h-4" />}
            >
              Proceed to Parcel Boundary
            </Button>
          </CardFooter>
        </Card>
      )}

      {/* Step 3: Documents Upload */}
      {currentStep === 3 && (
        <Card>
          <CardHeader
            title="Step 3: Parcel Boundary & ULPIN"
            subtitle="Draw the parcel on the map. The boundary is checked for overlaps with registered parcels and its hash is anchored with the record. Documents are uploaded after registration."
          />
          <CardContent className="space-y-4">
            <ParcelDrawMap value={boundary} onChange={setBoundary} center={[Number(formData.lat), Number(formData.lng)]} />
            <Input
              label="ULPIN / Bhu-Aadhaar (optional, 14 characters)"
              value={ulpin}
              maxLength={14}
              onChange={(e) => setUlpin(e.target.value.replace(/[^A-Za-z0-9]/g, ''))}
              placeholder="e.g. MH12AB34CD56EF"
            />
            {ulpin && ulpin.length !== 14 && <p className="text-xs text-amber-700">A ULPIN has exactly 14 letters and digits.</p>}
            <p className="text-xs text-slate-500">
              Boundary is optional but recommended: parcels without one cannot be checked for overlapping claims.
            </p>
          </CardContent>
          <CardFooter>
            <Button variant="outline" onClick={() => setCurrentStep(2)} leftIcon={<ArrowLeft className="w-4 h-4" />}>
              Back
            </Button>
            <Button
              variant="primary"
              onClick={() => setCurrentStep(4)}
              rightIcon={<ArrowRight className="w-4 h-4" />}
            >
              Review Dossier
            </Button>
          </CardFooter>
        </Card>
      )}

      {/* Step 4: Review Dossier */}
      {currentStep === 4 && (
        <Card>
          <CardHeader
            title="Step 4: Review Registration Dossier"
            subtitle="Verify all cadastral details before generating the immutable smart contract creation transaction."
          />
          <CardContent className="space-y-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 bg-slate-50 rounded-xl border border-slate-200 text-xs">
              <div>
                <span className="text-slate-400 block mb-1">Title</span>
                <span className="font-semibold text-slate-900">{formData.title || 'Untitled Parcel'}</span>
              </div>
              <div>
                <span className="text-slate-400 block mb-1">Revenue Survey Number</span>
                <span className="font-mono font-semibold text-slate-900">{formData.surveyNumber}</span>
              </div>
              <div>
                <span className="text-slate-400 block mb-1">Location</span>
                <span className="text-slate-800">{formData.address}, {formData.city}, {formData.state} - {formData.pinCode}</span>
              </div>
              <div>
                <span className="text-slate-400 block mb-1">Area & Tenure</span>
                <span className="text-slate-800">{formData.areaSqFt} sq.ft · {formData.landType}</span>
              </div>
              <div>
                <span className="text-slate-400 block mb-1">Beneficiary Wallet</span>
                <AddressDisplay address={formData.ownerWallet} truncateLength={6} />
              </div>
              <div>
                <span className="text-slate-400 block mb-1">Parcel Boundary</span>
                <span className="font-semibold text-slate-900">{boundary ? `Boundary mapped (${boundary.coordinates[0].length - 1} vertices)` : 'No boundary drawn'}{ulpin ? ` · ULPIN ${ulpin.toUpperCase()}` : ''}</span>
              </div>
            </div>

            <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-900">
              <strong className="block mb-0.5">Statutory Submission Notice:</strong>
              Submitting this record commits the parcel hash to the Polygon testnet. A Sub-Registrar officer will review deeds before issuing statutory title endorsement.
            </div>
          </CardContent>
          <CardFooter>
            <Button variant="outline" onClick={() => setCurrentStep(3)} leftIcon={<ArrowLeft className="w-4 h-4" />}>
              Back
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setCurrentStep(5);
                handleExecuteRegistration();
              }}
              rightIcon={<ShieldCheck className="w-4 h-4" />}
            >
              Sign & Register on Blockchain
            </Button>
          </CardFooter>
        </Card>
      )}

      {/* Step 5: Blockchain Registration Execution */}
      {currentStep === 5 && (
        <Card>
          <CardHeader
            title="Step 5: Polygon Blockchain Registration"
            subtitle="Processing smart contract intake on LandRegistry contract."
          />
          <CardContent className="space-y-6">
            <div className="space-y-3 p-4 bg-slate-50 rounded-xl border border-slate-200">
              <div className="flex items-center gap-3 text-xs">
                {txState.status === 'confirmed' ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
                ) : txState.status === 'failed' ? (
                  <div className="w-5 h-5 rounded-full bg-red-600 text-white flex items-center justify-center font-bold text-[10px]">✕</div>
                ) : (
                  <Loader2 className="w-5 h-5 text-slate-800 animate-spin shrink-0" />
                )}
                <div>
                  <p className="font-semibold text-slate-900">
                    {txState.status === 'preparing' && 'Preparing Cadastral Payload...'}
                    {txState.status === 'signing' && 'Waiting for Wallet EIP-712 Signature...'}
                    {txState.status === 'confirming' && 'Transaction Broadcast: Waiting for Block Consensus...'}
                    {txState.status === 'confirmed' && 'Property Registered Successfully on Blockchain!'}
                    {txState.status === 'failed' && 'Registration Transaction Failed'}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Target Contract: {APP_CONFIG.contracts.landRegistry}
                  </p>
                  {txState.status === 'failed' && txState.error && (
                    <p className="text-xs text-red-600 mt-2 font-medium">
                      {txState.error}
                    </p>
                  )}
                </div>
              </div>

              {txState.status === 'confirmed' && txState.txHash && (
                <div className="pt-4 border-t border-slate-200 space-y-2 text-xs">
                  <div className="flex justify-between">
                    <span className="text-slate-500">Assigned Property ID:</span>
                    <span className="font-mono font-bold text-slate-900">{txState.newPropertyId}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Transaction Hash:</span>
                    <HashDisplay hash={txState.txHash} truncateLength={8} />
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Block Height:</span>
                    <span className="font-mono font-medium text-slate-900">#{txState.blockNumber}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Status:</span>
                    <span className="text-emerald-700 font-semibold">Pending Government Review</span>
                  </div>
                </div>
              )}
              {txState.status === 'confirmed' && txState.newPropertyId && (
                <div className="pt-4">
                  <p className="text-xs text-slate-600 mb-2">
                    Next: upload the sale deed and 7/12 extract. Each file is forensically analysed and reviewed by an officer, who anchors it on-chain.
                  </p>
                  <DocumentsPanel
                    propertyId={txState.newPropertyId}
                    documents={uploadedDocs}
                    canUpload
                    canReview={false}
                    onChange={() => propertiesApi.documents(txState.newPropertyId!).then(setUploadedDocs).catch(() => undefined)}
                  />
                </div>
              )}
            </div>
          </CardContent>
          <CardFooter>
            {txState.status === 'confirmed' ? (
              <div className="flex justify-between w-full">
                <ExplorerLink type="tx" value={txState.txHash || ''} label="View on PolygonScan" />
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => navigate(`/properties/${txState.newPropertyId}`)}
                >
                  View Property Dossier
                </Button>
              </div>
            ) : txState.status === 'failed' ? (
              <Button variant="outline" size="sm" onClick={() => setCurrentStep(4)}>
                Retry
              </Button>
            ) : null}
          </CardFooter>
        </Card>
      )}
    </div>
  );
};
