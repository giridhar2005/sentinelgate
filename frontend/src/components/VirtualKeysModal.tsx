import React, { useState, useEffect, useCallback, useRef } from "react";
import { X, Key, Plus, Trash2, Copy, Loader2 } from "lucide-react";
import { VirtualKey } from "../types";
import { apiFetch } from "../api";

interface VirtualKeysModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCopySuccess: () => void;
  onToast: (title: string, message?: string, type?: "success" | "error" | "info") => void;
}

export const VirtualKeysModal: React.FC<VirtualKeysModalProps> = ({
  isOpen,
  onClose,
  onCopySuccess,
  onToast,
}) => {
  const [keys, setKeys] = useState<VirtualKey[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [issuedKey, setIssuedKey] = useState<string | null>(null);

  // New key form state
  const [name, setName] = useState<string>("");
  const [rpm, setRpm] = useState<number>(60);
  const [tpm, setTpm] = useState<number>(60000);
  const [budget, setBudget] = useState<number>(50);
  const [isCreating, setIsCreating] = useState<boolean>(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);

  const fetchKeys = useCallback(async () => {
    try {
      setLoading(true);
      setLoadError(null);
      const res = await apiFetch("/v1/keys");
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data: unknown = await res.json();
      if (
        data === null ||
        typeof data !== "object" ||
        !Array.isArray((data as { keys?: unknown }).keys)
      ) {
        throw new Error("Invalid virtual key response");
      }
      setKeys((data as { keys: VirtualKey[] }).keys);
    } catch {
      setLoadError("Could not load virtual keys. Check administrator access and retry.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setIssuedKey(null);
    if (isOpen) {
      previousFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      fetchKeys();
      requestAnimationFrame(() => dialogRef.current?.querySelector<HTMLElement>("button, input")?.focus());
    } else {
      previousFocus.current?.focus();
    }
  }, [isOpen, fetchKeys]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      } else if (event.key === "Tab" && dialogRef.current) {
        const focusable = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), [contenteditable="true"]',
        )).filter((element) => element.getClientRects().length > 0 && getComputedStyle(element).visibility !== "hidden");
        if (!focusable.length) {
          event.preventDefault();
          dialogRef.current.focus();
          return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!dialogRef.current.contains(document.activeElement)) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
        } else if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;

    setIsCreating(true);
    try {
      const res = await apiFetch("/v1/keys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          rate_limit_rpm: Number(rpm),
          rate_limit_tpm: Number(tpm),
          monthly_budget_usd: Number(budget),
        }),
      });

      if (!res.ok) {
        throw new Error("Failed to create key");
      }

      const { key } = await res.json();
      setIssuedKey(key);
      setName("");
      await fetchKeys();
      onToast("Virtual Key Created", "Copy the new token before closing this dialog", "success");
    } catch {
      onToast("Error", "Could not issue virtual key", "error");
    } finally {
      setIsCreating(false);
    }
  };

  const handleRevoke = async (keyVal: string) => {
    if (!confirm(`Revoke key ${keyVal}? Clients using this key will immediately receive 401 Unauthorized.`)) return;
    try {
      const res = await apiFetch(`/v1/keys/${encodeURIComponent(keyVal)}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Revocation failed");
      await fetchKeys();
      onToast("Key Revoked", `Virtual key ${keyVal} marked inactive`, "info");
    } catch {
      onToast("Error", "Failed to revoke key", "error");
    }
  };

  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="virtual-keys-title" tabIndex={-1} className="keys-dialog">
        {/* Header */}
        <div className="keys-dialog-header">
          <div className="keys-dialog-title">
            <Key size={16} aria-hidden="true" />
            <span id="virtual-keys-title">Virtual keys</span>
            <span className="keys-count">
              ({keys.length} active)
            </span>
          </div>
          <button
            onClick={onClose}
            aria-label="Close virtual keys dialog"
            className="icon-button"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="keys-dialog-content">
          {/* Create Key Form */}
          <form onSubmit={handleCreateKey} className="key-create-form">
            <div className="field-label">Issue a scoped virtual key</div>
            <div className="key-create-fields">
              <input
                type="text"
                placeholder="Key label (e.g. dev-cluster-1)"
                aria-label="Key label"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                className="bg-[#111113] border border-[#27272A] rounded px-2.5 py-1.5 text-xs text-zinc-200 focus:outline-none focus:border-zinc-500"
              />
              <input
                type="number"
                placeholder="RPM Limit"
                aria-label="Requests per minute limit"
                value={rpm}
                onChange={(e) => setRpm(Number(e.target.value))}
                min={1}
                max={100000}
                className="bg-[#111113] border border-[#27272A] rounded px-2.5 py-1.5 text-xs text-zinc-200 focus:outline-none focus:border-zinc-500"
              />
              <input
                type="number"
                placeholder="TPM Limit"
                aria-label="Tokens per minute limit"
                value={tpm}
                onChange={(e) => setTpm(Number(e.target.value))}
                min={100}
                max={10000000}
                className="bg-[#111113] border border-[#27272A] rounded px-2.5 py-1.5 text-xs text-zinc-200 focus:outline-none focus:border-zinc-500"
              />
              <input
                type="number"
                placeholder="Monthly Budget ($)"
                aria-label="Monthly budget in US dollars"
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                min={1}
                max={100000}
                className="bg-[#111113] border border-[#27272A] rounded px-2.5 py-1.5 text-xs text-zinc-200 focus:outline-none focus:border-zinc-500"
              />
              <button
                type="submit"
                disabled={isCreating || !name.trim()}
                className="button button-primary"
              >
                {isCreating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                <span>Issue Key</span>
              </button>
            </div>
          </form>

          {issuedKey && (
            <button type="button" onClick={async () => {
              await navigator.clipboard.writeText(issuedKey);
              onCopySuccess();
            }} className="copy-key-button">
              <Copy className="w-3.5 h-3.5" />
              Copy newly issued token
            </button>
          )}

          {/* Keys Table */}
          <div className="table-scroll keys-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Token</th>
                  <th scope="col">Name</th>
                  <th scope="col">RPM limit</th>
                  <th scope="col">Monthly budget</th>
                  <th scope="col">Status</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1F1F23]">
                {loading ? (
                  <tr>
                    <td colSpan={6}>
                      Loading virtual keys...
                    </td>
                  </tr>
                ) : loadError ? (
                  <tr>
                    <td colSpan={6} role="alert">
                      {loadError}{" "}
                      <button type="button" onClick={fetchKeys} className="text-button">
                        Retry
                      </button>
                    </td>
                  </tr>
                ) : keys.length === 0 ? (
                  <tr>
                    <td colSpan={6}>
                      No virtual keys issued yet. Issue one above to enforce team rate limits.
                    </td>
                  </tr>
                ) : (
                  keys.map((k) => (
                    <tr key={k.principal_id}>
                      <td>
                        {k.key_prefix}
                      </td>
                      <td>{k.name}</td>
                      <td>
                        {k.rate_limit_rpm} rpm
                      </td>
                      <td>
                        ${k.spent_this_month_usd?.toFixed(2) ?? "0.00"} / ${k.monthly_budget_usd}
                      </td>
                      <td>
                        {k.is_active ? (
                          <span className="status-label good-text">
                            ACTIVE
                          </span>
                        ) : (
                          <span className="status-label warn-text">
                            REVOKED
                          </span>
                        )}
                      </td>
                      <td>
                        {Boolean(k.is_active) && (
                          <button
                            onClick={() => handleRevoke(k.principal_id)}
                            title="Revoke key"
                            aria-label={`Revoke key ${k.key_prefix}`}
                            className="icon-button"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
