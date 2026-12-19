"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import styles from "./SecureAccessModal.module.css";

interface SecureAccessModalProps {
  isOpen: boolean;
  onClose: () => void;
  targetUrl: string;
  title?: string;
  onAuthenticated?: () => void;
}

export default function SecureAccessModal({
  isOpen,
  onClose,
  targetUrl,
  title = "ACCESS REQUIRED",
  onAuthenticated,
}: SecureAccessModalProps) {
  const [accessCode, setAccessCode] = useState("");
  const [error, setError] = useState("");
  const [isValidating, setIsValidating] = useState(false);
  const router = useRouter();

  useEffect(() => {
    if (isOpen) {
      setAccessCode("");
      setError("");
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "unset";
    }

    return () => {
      document.body.style.overflow = "unset";
    };
  }, [isOpen]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setIsValidating(true);

    // The server checks the code and sets the login cookie; nothing is validated in the browser.
    let accepted = false;
    try {
      const response = await fetch("/api/auth/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ code: accessCode }),
      });
      const data = await response.json();
      accepted = data.success === true;
      if (response.status === 429) {
        setError("TOO MANY ATTEMPTS - WAIT A MINUTE");
        setAccessCode("");
        setIsValidating(false);
        return;
      }
    } catch {
      setError("CONNECTION ERROR");
      setIsValidating(false);
      return;
    }

    if (accepted) {
      // Call onAuthenticated callback if provided, otherwise redirect
      if (onAuthenticated) {
        onAuthenticated();
      } else {
        router.push(targetUrl);
      }
      onClose();
    } else {
      setError("INVALID ACCESS CODE");
      setAccessCode("");
    }

    setIsValidating(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      onClose();
    }
  };

  if (!isOpen) return null;

  return (
    <div className={styles.overlay} onClick={onClose}>
      <div
        className={styles.modal}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={handleKeyDown}
      >
        {/* Corner Brackets */}
        <div className={styles.cornerTL} />
        <div className={styles.cornerTR} />
        <div className={styles.cornerBL} />
        <div className={styles.cornerBR} />

        {/* Close Button */}
        <button
          className={styles.closeBtn}
          onClick={onClose}
          aria-label="Close"
        >
          ×
        </button>

        {/* Content */}
        <div className={styles.content}>
          <h2 className={styles.title}>{title}</h2>

          <div className={styles.glitchLine} />

          <form onSubmit={handleSubmit} className={styles.form}>
            <div className={styles.inputWrapper}>
              <input
                type="text"
                value={accessCode}
                onChange={(e) => setAccessCode(e.target.value.toUpperCase())}
                placeholder="ENTER ACCESS CODE"
                className={styles.input}
                autoFocus
                disabled={isValidating}
                maxLength={20}
              />
              <div className={styles.inputBorder} />
            </div>

            {error && (
              <div className={styles.error}>
                <span className={styles.errorIcon}>⚠</span>
                {error}
              </div>
            )}

            <button
              type="submit"
              className={styles.submitBtn}
              disabled={!accessCode || isValidating}
            >
              <span className={styles.submitText}>
                {isValidating ? "VALIDATING..." : "GRANT ACCESS"}
              </span>
              <div className={styles.btnCornerTL} />
              <div className={styles.btnCornerTR} />
              <div className={styles.btnCornerBL} />
              <div className={styles.btnCornerBR} />
            </button>
          </form>

          <p className={styles.hint}>ENTER CLEARANCE CODE TO PROCEED</p>
        </div>
      </div>
    </div>
  );
}
