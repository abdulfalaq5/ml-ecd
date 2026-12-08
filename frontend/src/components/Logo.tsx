/** Logo Paningal Sense ("paningal" = penglihatan): wordmark resmi dari klien (4 Des 2026),
 *  "Paningal" biru #1800A8 + "Sense" merah #F83030, tanpa ikon. File: public/logo.png (latar transparan). */
export const BRAND = { blue: "#1800A8", red: "#F83030" };

/** size = tinggi huruf kecil kira-kira setara font-size teks lama (lebar mengikuti rasio file). */
export function Logo({ size = 16 }: { size?: number; gap?: number }) {
  return <img src="/logo.png" alt="Paningal Sense" style={{ height: Math.round(size * 1.35), width: "auto", display: "block" }} />;
}
