import { useEffect, useState } from "react";

const DEFAULT_ACCENT = "56, 114, 168"; // Soft steel-blue ambient fallback

/**
 * Samples a loaded same-origin cover/poster image on a tiny 16x16 canvas to extract
 * a vibrant, readable RGB accent string ("r, g, b") for dynamic ambient backgrounds.
 */
export function useCoverAccent(imageUrl: string | null | undefined): string {
  const [accent, setAccent] = useState<string>(DEFAULT_ACCENT);

  useEffect(() => {
    if (!imageUrl) {
      setAccent(DEFAULT_ACCENT);
      return;
    }
    let cancelled = false;
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      if (cancelled) return;
      try {
        const canvas = document.createElement("canvas");
        canvas.width = 16;
        canvas.height = 16;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        ctx.drawImage(img, 0, 0, 16, 16);
        const { data } = ctx.getImageData(0, 0, 16, 16);
        let rSum = 0;
        let gSum = 0;
        let bSum = 0;
        let weightSum = 0;

        for (let i = 0; i < data.length; i += 4) {
          const r = data[i];
          const g = data[i + 1];
          const b = data[i + 2];
          const max = Math.max(r, g, b);
          const min = Math.min(r, g, b);
          const sat = max === 0 ? 0 : (max - min) / max;
          const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
          // Prefer mid-tone saturated pixels over near-black or near-white backgrounds
          if (lum < 0.08 || lum > 0.92) continue;
          const weight = 0.25 + sat * 2.5;
          rSum += r * weight;
          gSum += g * weight;
          bSum += b * weight;
          weightSum += weight;
        }

        if (weightSum > 0) {
          const r = Math.min(220, Math.max(48, Math.round(rSum / weightSum)));
          const g = Math.min(220, Math.max(48, Math.round(gSum / weightSum)));
          const b = Math.min(220, Math.max(48, Math.round(bSum / weightSum)));
          setAccent(`${r}, ${g}, ${b}`);
        } else {
          setAccent(DEFAULT_ACCENT);
        }
      } catch {
        setAccent(DEFAULT_ACCENT);
      }
    };
    img.onerror = () => {
      if (!cancelled) setAccent(DEFAULT_ACCENT);
    };
    img.src = imageUrl;

    return () => {
      cancelled = true;
    };
  }, [imageUrl]);

  return accent;
}
