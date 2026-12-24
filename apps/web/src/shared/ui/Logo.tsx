import { useId } from "react";

/** The Orylunex mark: an orbit forming an "O", a crescent moon and a satellite. */
export function LogoMark({ className = "size-7" }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={`shrink-0 ${className}`}>
      <defs>
        <linearGradient id={`${id}-bg`} x1="4" y1="2" x2="28" y2="30" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#6d6af8" />
          <stop offset="0.55" stopColor="#5b4fe0" />
          <stop offset="1" stopColor="#7c3aed" />
        </linearGradient>
        <linearGradient id={`${id}-hl`} x1="16" y1="0" x2="16" y2="18" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity="0.28" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <mask id={`${id}-cut`}>
          <rect width="32" height="32" fill="#fff" />
          <circle cx="18.6" cy="13.4" r="4.3" fill="#000" />
        </mask>
      </defs>
      <rect width="32" height="32" rx="8" fill={`url(#${id}-bg)`} />
      <rect width="32" height="32" rx="8" fill={`url(#${id}-hl)`} />
      <rect x="0.5" y="0.5" width="31" height="31" rx="7.5" fill="none" stroke="#fff" strokeOpacity="0.18" />
      <path
        d="M24.41 14.21A8.6 8.6 0 1 1 17.79 7.59"
        fill="none"
        stroke="#fff"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
      <circle cx="15.2" cy="16.8" r="4.4" fill="#fff" fillOpacity="0.92" mask={`url(#${id}-cut)`} />
      <circle cx="22.08" cy="9.92" r="2.15" fill="#fff" />
    </svg>
  );
}

/** Mark + wordmark. */
export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`flex items-center gap-2.5 ${className}`}>
      <LogoMark />
      <span className="text-[16px] font-semibold tracking-[-0.02em]">Orylunex</span>
    </span>
  );
}
