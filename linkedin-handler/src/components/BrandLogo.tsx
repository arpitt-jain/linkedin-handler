import React from "react";

interface BrandLogoProps {
  size?: number;
  withWordmark?: boolean;
  subtitle?: string;
}

export const BrandMark: React.FC<{ size?: number; className?: string }> = ({
  size = 24,
  className = "text-zinc-100",
}) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 64 64"
    fill="none"
    aria-hidden="true"
    className={className}
  >
    <path
      d="M32 6L54 18.7V45.3L32 58L10 45.3V18.7L32 6Z"
      stroke="currentColor"
      strokeWidth="4.2"
      strokeLinejoin="miter"
    />
    <path d="M32 10V54" stroke="currentColor" strokeWidth="4.2" strokeLinecap="square" />
    <path
      d="M20.5 21V42.5H27.5"
      stroke="currentColor"
      strokeWidth="4.2"
      strokeLinecap="square"
      strokeLinejoin="miter"
    />
    <path d="M32 32H43.5M43.5 21V42.5" stroke="#8F96A3" strokeWidth="4.2" strokeLinecap="square" />
  </svg>
);

export const BrandLogo: React.FC<BrandLogoProps> = ({
  size = 28,
  withWordmark = true,
  subtitle,
}) => (
  <div className="flex items-center gap-2.5 select-none">
    <div className="flex items-center justify-center rounded-md border border-zinc-800 bg-zinc-950 p-1.5">
      <BrandMark size={size} className="text-zinc-100" />
    </div>
    {withWordmark && (
      <div className="min-w-0">
        <div className="truncate text-[13px] font-semibold tracking-wider text-zinc-100 uppercase">
          LinkedIn Handler
        </div>
        {subtitle && <div className="truncate text-[11px] text-zinc-500">{subtitle}</div>}
      </div>
    )}
  </div>
);
