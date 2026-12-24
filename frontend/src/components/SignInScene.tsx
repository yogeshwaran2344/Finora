import { useState } from 'react'
import { Building2, Umbrella, FileText, UsersRound, ShieldCheck, Infinity as InfinityIcon } from 'lucide-react'

const features = [
  { name: 'Banking', icon: Building2, detail: 'Organize declared accounts in your financial passport.', position: 'bank' },
  { name: 'Insurance', icon: Umbrella, detail: 'Keep policy details and renewal dates together.', position: 'insurance' },
  { name: 'Documents', icon: FileText, detail: 'Store documents privately and review extracted information.', position: 'documents' },
  { name: 'Trusted people', icon: UsersRound, detail: 'Configure limited access for trusted contacts.', position: 'people' },
]

export function SignInScene() {
  const [selected, setSelected] = useState<string | null>(null)
  const active = features.find(feature => feature.name === selected)
  return <div className="signin-scene">
    <div className="scene-stage">
      <svg className="shield-art" viewBox="0 0 540 480" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="chrome" x1="120" y1="60" x2="400" y2="390" gradientUnits="userSpaceOnUse">
            <stop stopColor="#e9fbff"/><stop offset=".08" stopColor="#738ca0"/><stop offset=".16" stopColor="#fff"/>
            <stop offset=".24" stopColor="#37546a"/><stop offset=".34" stopColor="#a6c3cf"/>
            <stop offset=".42" stopColor="#152e43"/><stop offset=".58" stopColor="#071a28"/>
            <stop offset=".71" stopColor="#b7e8ef"/><stop offset=".79" stopColor="#edfaff"/>
            <stop offset=".88" stopColor="#117b83"/><stop offset="1" stopColor="#5df8e4"/>
          </linearGradient>
          <linearGradient id="shield-face" x1="170" y1="80" x2="365" y2="355" gradientUnits="userSpaceOnUse">
            <stop stopColor="#355666"/><stop offset=".35" stopColor="#0b2636"/><stop offset=".75" stopColor="#041923"/><stop offset="1" stopColor="#07595d"/>
          </linearGradient>
          <linearGradient id="teal-metal" x1="230" y1="130" x2="306" y2="265" gradientUnits="userSpaceOnUse">
            <stop stopColor="#b9fff4"/><stop offset=".22" stopColor="#33e5d2"/><stop offset=".55" stopColor="#08a49c"/><stop offset=".8" stopColor="#087174"/><stop offset="1" stopColor="#70ffdf"/>
          </linearGradient>
          <linearGradient id="base-metal" x1="70" y1="400" x2="450" y2="430" gradientUnits="userSpaceOnUse">
            <stop stopColor="#102331"/><stop offset=".12" stopColor="#b8d9df"/><stop offset=".23" stopColor="#304755"/>
            <stop offset=".43" stopColor="#0c202f"/><stop offset=".61" stopColor="#479099"/><stop offset=".76" stopColor="#102330"/><stop offset=".92" stopColor="#8aabb7"/><stop offset="1" stopColor="#122a38"/>
          </linearGradient>
          <filter id="teal-glow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="5"/></filter>
          <linearGradient id="uplight" x1="270" y1="220" x2="270" y2="398" gradientUnits="userSpaceOnUse">
            <stop stopColor="#44e8d1" stopOpacity="0"/>
            <stop offset=".6" stopColor="#38d6bf" stopOpacity=".12"/>
            <stop offset="1" stopColor="#60ffe0" stopOpacity=".48"/>
          </linearGradient>
          <radialGradient id="base-light">
            <stop stopColor="#acffeb" stopOpacity=".85"/>
            <stop offset=".45" stopColor="#32d9bb" stopOpacity=".42"/>
            <stop offset="1" stopColor="#32d9bb" stopOpacity="0"/>
          </radialGradient>
          <filter id="beam-soften" x="-35%" y="-35%" width="170%" height="170%"><feGaussianBlur stdDeviation="13"/></filter>
          <linearGradient id="ring-metal" x1="115" y1="365" x2="425" y2="404" gradientUnits="userSpaceOnUse">
            <stop stopColor="#203b48"/><stop offset=".12" stopColor="#a5c9cd"/>
            <stop offset=".24" stopColor="#47747a"/><stop offset=".39" stopColor="#102c38"/>
            <stop offset=".53" stopColor="#76a9ad"/><stop offset=".65" stopColor="#d4e9e6"/>
            <stop offset=".78" stopColor="#246769"/><stop offset=".91" stopColor="#133542"/><stop offset="1" stopColor="#83c9c1"/>
          </linearGradient>
        </defs>
        <g className="shield-uplight">
          <path d="M174 398 106 245Q270 166 434 245L366 398Z" fill="url(#uplight)" filter="url(#beam-soften)"/>
          <ellipse cx="270" cy="397" rx="164" ry="28" fill="url(#base-light)"/>
        </g>
        <g className="pedestal">
          <ellipse cx="270" cy="447" rx="217" ry="23" stroke="#8ae9ec" strokeOpacity=".65"/>
          <path d="M75 419v13c0 28 390 28 390 0v-13" fill="url(#base-metal)" stroke="#789ba7"/>
          <ellipse cx="270" cy="418" rx="195" ry="25" fill="url(#base-metal)" stroke="#9ddce1"/>
          <path d="M117 399v15c0 24 306 24 306 0v-15" fill="url(#base-metal)" stroke="#6c959e"/>
          <ellipse cx="270" cy="398" rx="153" ry="20" fill="#16313f" stroke="#87cbd2"/>
          <ellipse cx="270" cy="397" rx="130" ry="13" stroke="#3afce2" strokeWidth="3"/>
          <ellipse cx="270" cy="397" rx="109" ry="8" fill="#32ead3" opacity=".25" filter="url(#teal-glow)"/>
        </g>
        <g className="raised-vault-ring">
          <path d="M115 384 A155 26 0 0 0 425 384 L425 392 A155 26 0 0 1 115 392Z"
            fill="url(#base-metal)" stroke="#80aaa8" strokeWidth="1.5"/>
          <path d="M115 384a155 26 0 1 0 310 0a155 26 0 1 0 -310 0Z
            M149 384a121 16 0 1 0 242 0a121 16 0 1 0 -242 0Z"
            fill="url(#ring-metal)" fillRule="evenodd" stroke="#b4ded7" strokeWidth="1.5"/>
          <ellipse cx="270" cy="384" rx="121" ry="16" fill="url(#base-light)" opacity=".7"/>
          <ellipse cx="270" cy="384" rx="120" ry="16" stroke="#77f5dc" strokeWidth="2"/>
          <g transform="translate(270 384) scale(1 .168)">
            <g className="vault-ring-spin" stroke="#91ffe5" strokeWidth="2.5">
              <circle r="148" fill="none" strokeOpacity=".7"/>
              <circle r="127" fill="none" strokeOpacity=".65"/>
              {Array.from({ length: 48 }, (_, i) => <line key={i} x1="0" y1={i % 4 === 0 ? -128 : -135}
                x2="0" y2="-145" transform={`rotate(${i * 7.5})`} strokeOpacity={i % 4 === 0 ? 1 : .45}/>)}
              <path d="M0 -148 A148 148 0 0 1 105 -105" stroke="#e0fff4" strokeWidth="5" strokeLinecap="round"/>
            </g>
          </g>
        </g>
        <g transform="translate(265 192) rotate(-22)">
          <ellipse rx="245" ry="58" stroke="#183544" strokeWidth="7"/>
          <ellipse rx="245" ry="58" stroke="url(#chrome)" strokeWidth="4.5"/>
          <ellipse rx="245" ry="58" stroke="#d5f8ff" strokeWidth="1.2" opacity=".9"/>
          <circle className="orbit-bead" r="5" fill="#84ffe7" filter="url(#teal-glow)"/>
          <circle className="orbit-bead" r="3.5" fill="#d6fff4"/>
        </g>
        <g className="scene-float">
          <path d="M277 53c-41 24-83 38-135 48l-4 101c-4 102 49 165 132 215l16-6c91-58 143-132 140-225l-4-85c-57-12-98-26-145-48Z" fill="#142f40" stroke="url(#chrome)" strokeWidth="9"/>
          <path d="M264 42c-40 25-88 43-141 54l-3 105c-4 94 45 163 139 218 92-56 145-129 141-224l-5-100c-51-10-91-28-131-53Z" fill="url(#shield-face)" stroke="url(#chrome)" strokeWidth="17" strokeLinejoin="round"/>
          <path d="M264 61c-39 22-80 36-125 46l-3 96c-3 85 43 148 123 198 83-52 128-114 126-204l-4-91c-47-12-80-25-117-45Z" stroke="#58e8dc" strokeWidth="3"/>
          <path d="M264 61c-39 22-80 36-125 46l-3 96c-3 85 43 148 123 198 83-52 128-114 126-204l-4-91c-47-12-80-25-117-45Z" stroke="#21ffe1" strokeWidth="9" opacity=".35" filter="url(#teal-glow)"/>
          <path d="M218 153c0-19 13-30 32-30h76l-10 23h-57c-8 0-12 4-12 11v10h61l-10 22h-51v61l-29 12V153Z" fill="#03494d" transform="translate(4 5)"/>
          <path d="M218 153c0-19 13-30 32-30h76l-10 23h-57c-8 0-12 4-12 11v10h61l-10 22h-51v61l-29 12V153Z" fill="url(#teal-metal)" stroke="#8bf7e9" strokeWidth="1.5"/>
        </g>
        <g transform="translate(265 192) rotate(-22)">
          <path d="M-245 0A245 58 0 0 0 245 0" stroke="#17313e" strokeWidth="7" strokeLinecap="round"/>
          <path d="M-245 0A245 58 0 0 0 245 0" stroke="url(#chrome)" strokeWidth="4.5" strokeLinecap="round"/>
          <path d="M-245 0A245 58 0 0 0 245 0" stroke="#ddffff" strokeWidth="1.2" opacity=".9"/>
          <circle className="orbit-bead orbit-bead-front" r="5" fill="#84ffe7" filter="url(#teal-glow)"/>
          <circle className="orbit-bead orbit-bead-front" r="3.5" fill="#d6fff4"/>
        </g>
      </svg>
      {features.map(({ name, icon: Icon, position }) => <button key={name} type="button" className={`scene-feature scene-feature-${position}`}
        aria-label={name} aria-pressed={selected === name} onClick={() => setSelected(selected === name ? null : name)}><Icon size={22}/></button>)}
      {active && <div className="scene-popover" role="status"><strong>{active.name}</strong><span>{active.detail}</span>
        <button type="button" onClick={() => setSelected(null)} aria-label="Close feature description">×</button></div>}
    </div>
    <div className="scene-values"><span><ShieldCheck size={15}/> Secure</span><i/><span><UsersRound size={15}/> Trusted</span><i/><span><InfinityIcon size={15}/> Continuous</span></div>
  </div>
}
