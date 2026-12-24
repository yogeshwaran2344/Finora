export function BrandMark({ size = 36 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 40 44" fill="none" aria-hidden="true">
    <path d="M20 2 36 8v12c0 10-6.8 16.8-16 22C10.8 36.8 4 30 4 20V8L20 2Z" fill="#159879"/>
    <path d="M13 13h15v4H17v4h9v4h-9v7l-4-2V13Z" fill="white"/>
    <path d="M20 5.5 32.5 10v9.5" stroke="#8cdec7" strokeWidth="1.2" strokeLinecap="round"/>
  </svg>
}

export function PassportArt() {
  return <svg className="passport-art" viewBox="0 0 370 220" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="cover" x1="90" y1="10" x2="260" y2="210" gradientUnits="userSpaceOnUse">
        <stop stopColor="#285f64"/><stop offset="1" stopColor="#153d49"/>
      </linearGradient>
      <pattern id="lines" width="5" height="5" patternUnits="userSpaceOnUse">
        <path d="M0 0 5 5" stroke="#a3cfbc" strokeOpacity=".16" strokeWidth=".7"/>
      </pattern>
    </defs>
    <g opacity=".23" stroke="#91d1b7" strokeWidth=".8">
      <ellipse cx="216" cy="110" rx="142" ry="92" transform="rotate(-17 216 110)"/>
      <ellipse cx="216" cy="110" rx="121" ry="78" transform="rotate(-17 216 110)"/>
      <ellipse cx="216" cy="110" rx="100" ry="64" transform="rotate(-17 216 110)"/>
      <path d="M37 172 345 54M47 194 360 75M53 148 326 40"/>
    </g>
    <g transform="translate(124 18) rotate(12 70 90)">
      <rect x="7" y="8" width="132" height="180" rx="9" fill="#102b35"/>
      <rect x="3" y="4" width="132" height="180" rx="9" fill="#91b8a7"/>
      <rect width="132" height="180" rx="9" fill="url(#cover)" stroke="#6aab97" strokeWidth="1.3"/>
      <rect x="5" y="5" width="122" height="170" rx="6" fill="url(#lines)" stroke="#6aab97" strokeOpacity=".65"/>
      <path d="M15 8v163" stroke="#102e37" strokeWidth="2"/>
      <text x="71" y="30" textAnchor="middle" fill="#b5dfcc" fontSize="9" fontFamily="Segoe UI, sans-serif" letterSpacing="2">FINORA</text>
      <g transform="translate(43 48)" stroke="#9dd3b9" strokeWidth="1.2">
        <circle cx="27" cy="27" r="24"/><ellipse cx="27" cy="27" rx="11" ry="24"/>
        <path d="M3 27h48M7 15h40M7 39h40"/>
      </g>
      <text x="71" y="125" textAnchor="middle" fill="#b5dfcc" fontSize="7" fontFamily="Segoe UI, sans-serif" letterSpacing="1.1">FINANCIAL</text>
      <text x="71" y="137" textAnchor="middle" fill="#b5dfcc" fontSize="7" fontFamily="Segoe UI, sans-serif" letterSpacing="1.1">PASSPORT</text>
      <path d="M60 155h22" stroke="#9dd3b9" strokeWidth="2" strokeLinecap="round"/>
    </g>
  </svg>
}
