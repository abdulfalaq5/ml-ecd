/** Logo Paningal Sense ("paningal" = penglihatan): ikon teleskop hitam + wordmark Space Grotesk bold
 *  (Paningal merah, Sense biru) — pilihan klien Opsi B, 1 Des 2026. Ikon sementara sampai file logo resmi. */
export const BRAND = { ink: "#111111", red: "#C62828", blue: "#1F5FA8" };
export const TELESCOPE_PATHS = [
  "M6 10.5 L17 5 L19 9 L8 14.5 Z",                 // tabung
  "M16.7 4.4 L19.4 3.1 L22 8.25 L19.3 9.6 Z",      // ujung lensa objektif
  "M6.55 11.6 L7.45 13.4 L5.48 14.37 L4.58 12.59 Z", // eyepiece
  "M13.4 12 L9.5 21 M13.4 12 V21 M13.4 12 L17.3 21", // tripod
  "M4.5 2.5 V6.5 M2.5 4.5 H6.5",                   // kilau bintang
];

export function LogoIcon({ size = 28, color = BRAND.ink }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {TELESCOPE_PATHS.map((d) => <path key={d} d={d} />)}
    </svg>
  );
}

export function Wordmark({ size = 16 }: { size?: number }) {
  return (
    <span style={{ fontFamily: "'Space Grotesk', Inter, sans-serif", fontWeight: 700, fontSize: size, letterSpacing: "-0.01em", whiteSpace: "nowrap" }}>
      <span style={{ color: BRAND.red }}>Paningal</span> <span style={{ color: BRAND.blue }}>Sense</span>
    </span>
  );
}

/** Logo lengkap (ikon + wordmark), tanpa tagline — dipakai di mana saja. */
export function Logo({ size = 16, gap = 10 }: { size?: number; gap?: number }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap }}>
      <LogoIcon size={Math.round(size * 1.8)} /><Wordmark size={size} />
    </span>
  );
}
