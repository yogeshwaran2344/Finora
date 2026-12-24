export function DashboardSeal() {
  return <svg className="dashboard-seal" viewBox="0 0 420 220" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="seal-metal" x1="150" y1="32" x2="260" y2="185" gradientUnits="userSpaceOnUse">
        <stop stopColor="#d4bc88"/><stop offset=".42" stopColor="#8d7956"/><stop offset=".75" stopColor="#bba574"/><stop offset="1" stopColor="#746447"/>
      </linearGradient>
      <linearGradient id="seal-face" x1="165" y1="35" x2="255" y2="180" gradientUnits="userSpaceOnUse">
        <stop stopColor="#49493b"/><stop offset="1" stopColor="#292e28"/>
      </linearGradient>
    </defs>
    <g stroke="#bca271" strokeWidth=".8" opacity=".27">
      {[90, 108, 126, 145, 163, 181].map(r =>
        <ellipse key={r} cx="210" cy="111" rx={r} ry={r * .48} transform="rotate(-12 210 111)"/>)}
      <path d="M25 166 389 53M38 182 401 69M18 148 380 35"/>
    </g>
    <g transform="translate(153 25)">
      <path d="M57 2 108 20v43c0 31-20 54-51 71C26 117 6 94 6 63V20L57 2Z" fill="#252a24" stroke="url(#seal-metal)" strokeWidth="3"/>
      <path d="M57 9 101 25v37c0 27-17 47-44 63-27-16-44-36-44-63V25L57 9Z" fill="url(#seal-face)" stroke="#b39b6e" strokeWidth="1.2"/>
      <path d="M57 14 96 28v34c0 24-15 43-39 57-24-14-39-33-39-57V28L57 14Z" stroke="#c5ac78" strokeOpacity=".46" strokeWidth=".7"/>
      <text x="57" y="88" textAnchor="middle" fontFamily="Georgia, serif" fontSize="65" fill="url(#seal-metal)">F</text>
    </g>
    <g stroke="#c6ac7a" opacity=".35">
      <ellipse cx="210" cy="182" rx="77" ry="8"/>
      <ellipse cx="210" cy="185" rx="94" ry="11"/>
    </g>
  </svg>
}
