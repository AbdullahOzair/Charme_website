// frontend/src/components/configurator/SaveDesignModal.jsx
import { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import useAuthStore from '../../stores/authStore';
import { X, Save, CheckCircle, AlertCircle, ImageOff } from 'lucide-react';
import toast from 'react-hot-toast';
import useConfiguratorStore from '../../stores/configuratorStore';
import useCanvasCapture from '../../hooks/useCanvasCapture';
import { saveDesign } from '../../services/designService';

const SaveDesignModal = ({ canvasRef, onClose }) => {
  const {
    category,
    braceletLength,
    selectedBeads,
    selectedChain,
    selectedCharms,
    selectedMaterial,
    selectedColor,
    charmRingColor,
    totalPrice,
  } = useConfiguratorStore();

  const signedIn = useAuthStore(state => state.isAuthenticated);
  const { capturePreview } = useCanvasCapture(canvasRef);

  const defaultName = `Design ${new Date().toLocaleDateString('en-PK')}`;
  const [name,        setName]        = useState(defaultName);
  const [previewUrl,  setPreviewUrl]  = useState(null);
  const [saving,      setSaving]      = useState(false);
  const [savedId,     setSavedId]     = useState(null);
  const [error,       setError]       = useState('');

  const config_json = useMemo(() => ({
      charmRingColor,
      category:        category?.id ?? null,
      braceletLength:  braceletLength ?? null,
      selectedBeads:   selectedBeads.map((b) => b.id),
      selectedChain:   selectedChain?.id ?? null,
      selectedCharms:  selectedCharms.map((c) => ({
        id: c.id, angle: c.angle ?? 0, variantId: c.variantId ?? null,
      })),
      selectedMaterial: selectedMaterial?.id ?? null,
      selectedColor:    selectedColor?.id ?? null,
  }), [charmRingColor, category, braceletLength, selectedBeads, selectedChain,
       selectedCharms, selectedMaterial, selectedColor]);


  const [preview, setPreview] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    let url;
    setPreview(null);
    setPreviewUrl(null);
    const timer = setTimeout(async () => {
      const blob = await capturePreview(JSON.stringify(config_json)).catch(() => null);
      if (cancelled) return;
      if (blob) {
        url = URL.createObjectURL(blob);
        setPreviewUrl(url);
      }
      setPreview({ blob, config: config_json });
    }, 180);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      if (url) URL.revokeObjectURL(url);
    };
  }, [capturePreview, config_json, attempt]);

  const handleSave = async () => {
    if (saving || preview?.config !== config_json) return;
    if (!name.trim()) {
      setError('Please enter a name for your design.');
      return;
    }
    if (!selectedBeads.length && !selectedChain && !selectedCharms.length) {
      setError('Add at least one bead, chain, or charm before saving.');
      return;
    }

    setError('');
    setSaving(true);

    try {
      const result = await saveDesign({
        name: name.trim(),
        config_json,
        preview_image: preview.blob,
      });

      // Persist design ID globally so AddToCartButton can use it immediately
      const current = useConfiguratorStore.getState();
      if (current.selectedBeads === selectedBeads && current.selectedChain === selectedChain &&
          current.selectedCharms === selectedCharms && current.charmRingColor === charmRingColor &&
          current.selectedMaterial === selectedMaterial && current.selectedColor === selectedColor &&
          current.braceletLength === braceletLength && current.category === category) {
        useConfiguratorStore.setState({ savedDesignId: result.id, totalPrice: Number(result.total_price) });
      }
      setSavedId(result.id);
      toast.success('Design saved!');
    } catch (err) {
      const msg =
        err.response?.status === 401
          ? 'Please log in to save your design.'
          : err.response?.data?.detail ??
            err.response?.data?.error?.message ??
            err.message ??
            'Failed to save design.';
      setError(msg);
      console.error('SaveDesignModal:', err);
    } finally {
      setSaving(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleSave();
    if (e.key === 'Escape') onClose();
  };

  return (
    <div className="fixed inset-0 flex items-center justify-center" style={{ zIndex: 16777272 }}>
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={!saving ? onClose : undefined}
      />

      {/* Panel */}
      <div className="relative bg-white rounded-2xl shadow-2xl w-full max-w-sm mx-4 overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-neutral-100">
          <h2 className="text-xs font-semibold text-neutral-900 uppercase tracking-widest">
            Save Design
          </h2>
          <button
            onClick={onClose}
            disabled={saving}
            className="text-neutral-400 hover:text-neutral-700 transition-colors disabled:opacity-40"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-5 py-5 space-y-4">
          {/* ── Success state ── */}
          {savedId ? (
            <div className="flex flex-col items-center gap-3 py-4 text-center">
              <CheckCircle className="w-10 h-10 text-green-500" />
              <div>
                <p className="text-sm font-semibold text-neutral-900">Saved!</p>
                <p className="text-xs text-neutral-500 mt-1">
                  Design #{savedId} — "{name}"
                </p>
              </div>
              <button
                onClick={onClose}
                className="mt-2 px-5 py-2 bg-neutral-900 text-white text-xs font-semibold rounded-lg hover:bg-neutral-700 transition-colors"
              >
                Done
              </button>
            </div>
          ) : (
            <>
              {/* ── Canvas preview ── */}
              <div className="rounded-xl overflow-hidden bg-neutral-100 border border-neutral-200 aspect-video flex items-center justify-center">
                {previewUrl ? (
                  <img
                    src={previewUrl}
                    alt="Design preview"
                    className="w-full h-full object-contain"
                  />
                ) : (
                  <div className="flex flex-col items-center gap-2 text-neutral-400">
                    <ImageOff className="w-6 h-6" />
                    {preview ? (
                      <button type="button" onClick={() => setAttempt(n => n + 1)}>
                        Preview unavailable. Retry capture
                      </button>
                    ) : <span className="text-xs">Capturing preview...</span>}
                  </div>
                )}
              </div>

              {/* ── Design name input ── */}
              <div>
                <label
                  htmlFor="design-name"
                  className="block text-xs font-medium text-neutral-700 mb-1.5"
                >
                  Design name
                </label>
                <input
                  id="design-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onKeyDown={handleKeyDown}
                  maxLength={200}
                  disabled={saving}
                  placeholder="e.g. Midnight Luxury Bracelet"
                  className="w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm text-neutral-900 placeholder-neutral-400 focus:outline-none focus:ring-2 focus:ring-neutral-400 focus:border-transparent disabled:opacity-50 disabled:bg-neutral-50 transition-colors"
                />
              </div>

              {/* ── Price summary ── */}
              <div className="flex items-center justify-between bg-neutral-50 border border-neutral-100 rounded-lg px-3 py-2">
                <span className="text-xs text-neutral-500">Total price</span>
                <span className="text-sm font-semibold text-neutral-900">
                  Rs. {Number(totalPrice).toLocaleString('en-PK', { minimumFractionDigits: 2 })}
                </span>
              </div>

              {/* ── Error ── */}
              {error && (
                <div className="flex items-start gap-2 bg-red-50 border border-red-200 rounded-lg px-3 py-2.5">
                  <AlertCircle className="w-4 h-4 text-red-500 flex-shrink-0 mt-0.5" />
                  <p className="text-xs text-red-700">{error}</p>
                </div>
              )}

              {/* ── Actions ── */}
              <div className="flex items-center gap-2 pt-1">
                <button
                  onClick={onClose}
                  disabled={saving}
                  className="flex-1 py-2 rounded-lg text-xs font-medium text-neutral-600 border border-neutral-200 hover:bg-neutral-100 transition-colors disabled:opacity-40"
                >
                  Cancel
                </button>
                {!signedIn ? (
                  <Link to="/login" state={{ from: { pathname: '/configurator', resumeDesign: true } }}
                    className="flex-1 text-center py-2 rounded-lg bg-neutral-900 text-white text-xs font-semibold">
                    Sign in to save
                  </Link>
                ) : <button
                  onClick={handleSave}
                  disabled={saving || !name.trim() || preview?.config !== config_json}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 rounded-lg bg-neutral-900 text-white text-xs font-semibold hover:bg-neutral-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {saving ? (
                    <>
                      <span className="w-3.5 h-3.5 border-2 border-white/40 border-t-white rounded-full animate-spin" />
                      Saving…
                    </>
                  ) : (
                    <>
                      <Save className="w-3.5 h-3.5" />
                      {preview && !preview.blob ? "Save without preview" : "Save Design"}
                    </>
                  )}
                </button>}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default SaveDesignModal;
