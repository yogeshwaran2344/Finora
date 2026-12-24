
import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { BrandMark, PassportArt } from '../components/Brand'


export function Welcome() {
  return <div className="welcome">
    <header className="welcome-header"><Link to="/welcome" className="welcome-brand"><BrandMark/> FINORA</Link>
      <div><Link className="text-link" to="/login">Sign in</Link><Link className="primary-button" to="/register">Create account</Link></div></header>
    <main className="welcome-main">
      <div className="eyebrow"><span className="eyebrow-line"/> FINANCIAL CONTINUITY</div>
      <h1>Your financial emergency and continuity passport.</h1>
      <p>Organize your financial information and prepare a controlled path for the people you trust.</p>
      <div className="welcome-actions"><Link className="primary-button" to="/register">Get started <ArrowRight size={17}/></Link>
        <Link className="secondary-button" to="/demo">Explore demo</Link></div>
      <div className="welcome-art"><PassportArt/></div>
    </main>
  </div>
}
