import type { CSSProperties, ReactNode } from "react";

/* Small pieces of the look: the eye mark, line icons and a counting number. Plain SVG and CSS:
   nothing is downloaded. Motion lives in look.css and stops for reduced motion. */

/** A number that counts to its new value. The real number is always in the page as text. */
export function Ticker({ value, className = "" }: { value: number; className?: string }) {
  return (
    <span className={`ticker ${className}`}>
      <span className="sr-only">{value.toLocaleString("en-IN")}</span>
      <span aria-hidden="true" className="ticker-face" style={{ "--n": value } as CSSProperties} />
    </span>
  );
}

export function Eye() {
  return (
    <svg className="eye" viewBox="0 0 48 34" width="38" height="27" aria-hidden="true">
      <path d="M3 17C11 3 37 3 45 17 37 31 11 31 3 17Z" className="eye-line" />
      <circle cx="24" cy="17" r="8.6" className="eye-pupil" />
      <circle cx="27.4" cy="13.8" r="2.4" className="eye-light" />
    </svg>
  );
}

const ICONS: Record<string, ReactNode> = {
  High: <path d="M12 4 2.8 19.5h18.4ZM12 10v4.2M12 16.9v.1" />,
  Medium: <path d="M6 18v-3M12 18v-7M18 18V6" />,
  Low: <path d="M5 12h14" />,
  takeover: (
    <path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M15 9h7m-3-3 3 3-3 3" />
  ),
  "slow-thief": <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5l3.5 2" />,
  "many-accounts": (
    <path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M16 3.2a4 4 0 0 1 0 7.6M22 21v-2a5 5 0 0 0-3.6-4.8" />
  ),
  "honest-trip": <path d="M4 8h16v12H4ZM8 8v12M16 8v12M9 8V5h6v3" />,
  go: <path d="M4 12h16m-6-6 6 6-6 6" />,
  open: <path d="m9 5 7 7-7 7" />,
};

export function Icon({ name }: { name: string }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {ICONS[name] ?? null}
    </svg>
  );
}
