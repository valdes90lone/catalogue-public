import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, LogOut, Save, Upload } from 'lucide-react'
import { ApiError } from '../services/api.js'
import { lister } from '../services/catalogue.js'
import { connexion, deconnexion, ficheAdmin, importer, modifierFiche, telechargerExport, verifierSession } from '../services/admin.js'
import { nombre } from '../utils/format.js'

const CHAMPS = [
  ['auteur', 'Auteur'], ['theme', 'Thème'], ['filiere_llm', 'Filière (LLM)'], ['directeur', 'Directeur'],
  ['annee_llm', 'Année (LLM)'], ['filiere_chemin', 'Filière (chemin)'], ['sous_filiere', 'Sous-filière'],
  ['annee_chemin', 'Année (chemin)'], ['fichier', 'Fichier'],
]

const messageErreur = (e) => (e instanceof ApiError ? e.message : 'Une erreur inattendue est survenue.')

// Session expirée (8 h) ou jeton refusé : on revient au formulaire de connexion.
const erreurDe = (e, expirer) => {
  if (e instanceof ApiError && e.code === 'non_connecte') {
    expirer?.()
    return 'Votre session a expiré : reconnectez-vous.'
  }
  return messageErreur(e)
}

// Le jeton est gardé dans sessionStorage (onglet courant) pour survivre à l'actualisation de la page.
// Le serveur reste seul juge de sa validité. Si le stockage est indisponible, la session reste en mémoire.
const CLE_JETON = 'catalogue-admin-jeton'
const lireJeton = () => { try { return sessionStorage.getItem(CLE_JETON) } catch { return null } }
const ecrireJeton = (jeton) => {
  try { if (jeton) sessionStorage.setItem(CLE_JETON, jeton); else sessionStorage.removeItem(CLE_JETON) } catch { /* stockage indisponible */ }
}

function Connexion({ onConnecte }) {
  const [mot, setMot] = useState('')
  const [erreur, setErreur] = useState(null)
  const [envoi, setEnvoi] = useState(false)
  const soumettre = async (e) => {
    e.preventDefault()
    setEnvoi(true); setErreur(null)
    try {
      const { jeton } = await connexion(mot)
      setMot('')
      onConnecte(jeton)
    } catch (err) {
      setErreur(messageErreur(err))
    } finally {
      setEnvoi(false)
    }
  }
  return (
    <form onSubmit={soumettre} className="mx-auto mt-12 max-w-sm space-y-4 rounded-lg border border-ligne bg-white p-6">
      <h1 className="font-serif text-xl font-semibold">Administration du catalogue</h1>
      <label className="block text-sm">
        <span className="mb-1 block text-encre/70">Mot de passe</span>
        <input className="champ" type="password" autoComplete="current-password" value={mot}
          onChange={(e) => setMot(e.target.value)} required />
      </label>
      {erreur && <p role="alert" className="text-sm text-red-700">{erreur}</p>}
      <button type="submit" className="btn btn-plein w-full" disabled={envoi || !mot}>
        {envoi ? 'Vérification…' : 'Se connecter'}
      </button>
    </form>
  )
}

function Importer({ jeton, expirer }) {
  const [type, setType] = useState('excel')
  const [synchroniser, setSynchroniser] = useState(false)
  const [fichier, setFichier] = useState(null)
  const [etat, setEtat] = useState({ occupe: false, erreur: null, rapport: null })
  const entree = useRef(null)

  const lancer = async (e) => {
    e.preventDefault()
    if (!fichier) return
    if (synchroniser && !window.confirm('Les fiches absentes du fichier seront RETIRÉES du catalogue (sauf celles modifiées ici). Continuer ?')) return
    setEtat({ occupe: true, erreur: null, rapport: null })
    try {
      const rapport = await importer(jeton, fichier, { type, synchroniser })
      setEtat({ occupe: false, erreur: null, rapport })
      setFichier(null)
      if (entree.current) entree.current.value = ''
    } catch (err) {
      setEtat({ occupe: false, erreur: erreurDe(err, expirer), rapport: null })
    }
  }

  return (
    <section className="space-y-4 rounded-lg border border-ligne bg-white p-5">
      <h2 className="font-serif text-lg font-semibold">Importer des mémoires</h2>
      <form onSubmit={lancer} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm"><span className="mb-1 block text-encre/70">Type de fichier</span>
            <select className="champ" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="excel">Excel (.xlsx)</option>
              <option value="base">Base de l'application principale (.db)</option>
            </select>
          </label>
          <label className="text-sm"><span className="mb-1 block text-encre/70">Fichier</span>
            <input ref={entree} className="champ" type="file" accept={type === 'excel' ? '.xlsx' : '.db,.sqlite,.sqlite3'}
              onChange={(e) => setFichier(e.target.files?.[0] || null)} />
          </label>
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={synchroniser} onChange={(e) => setSynchroniser(e.target.checked)} />
          <span>Miroir exact : retirer du catalogue les fiches absentes du fichier. Les fiches modifiées à la main sont toujours conservées.</span>
        </label>
        <button type="submit" className="btn btn-plein" disabled={!fichier || etat.occupe}>
          <Upload size={15} aria-hidden="true" />{etat.occupe ? 'Import en cours…' : 'Importer'}
        </button>
      </form>
      {etat.erreur && <p role="alert" className="text-sm text-red-700">{etat.erreur}</p>}
      {etat.rapport && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 rounded-md bg-vert-clair/40 p-3 text-sm sm:grid-cols-4">
          {[['Lues', etat.rapport.lignes_lues], ['Ajoutées', etat.rapport.ajoutees], ['Mises à jour', etat.rapport.mises_a_jour],
            ['Inchangées', etat.rapport.inchangees], ['Préservées (modifiées)', etat.rapport.preservees_manuelles],
            ['Conflits', etat.rapport.conflits], ['Retirées', etat.rapport.supprimees], ['Total', etat.rapport.total]].map(([l, v]) => (
            <div key={l}><dt className="text-encre/70">{l}</dt><dd className="font-semibold">{nombre(v)}</dd></div>
          ))}
          {!etat.rapport.controle_ok && <p className="col-span-full text-red-700">Le contrôle après import a signalé une anomalie.</p>}
        </dl>
      )}
    </section>
  )
}

function Exporter({ jeton, expirer }) {
  const [occupe, setOccupe] = useState(false)
  const [erreur, setErreur] = useState(null)
  const telecharger = async () => {
    setOccupe(true); setErreur(null)
    try {
      const { blob, nom } = await telechargerExport(jeton)
      const url = URL.createObjectURL(blob)
      const lien = document.createElement('a')
      lien.href = url; lien.download = nom
      document.body.appendChild(lien); lien.click(); lien.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) {
      setErreur(erreurDe(err, expirer))
    } finally {
      setOccupe(false)
    }
  }
  return (
    <section className="space-y-3 rounded-lg border border-ligne bg-white p-5">
      <h2 className="font-serif text-lg font-semibold">Exporter les mémoires</h2>
      <p className="text-sm text-encre/70">Classeur Excel avec les 9 colonnes d'origine ; il peut être réimporté tel quel.</p>
      <button type="button" className="btn btn-contour" onClick={telecharger} disabled={occupe}>
        <Download size={15} aria-hidden="true" />{occupe ? 'Préparation…' : 'Télécharger le fichier Excel'}
      </button>
      {erreur && <p role="alert" className="text-sm text-red-700">{erreur}</p>}
    </section>
  )
}

function Modifier({ jeton, expirer }) {
  const [q, setQ] = useState('')
  const [resultats, setResultats] = useState([])
  const [choisie, setChoisie] = useState(null)   // fiche complète (admin)
  const [brouillon, setBrouillon] = useState({})
  const [etat, setEtat] = useState({ occupe: false, erreur: null, ok: false })

  useEffect(() => {
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      lister({ q: q.trim() || undefined, taille: 12 }, ctrl.signal).then((r) => setResultats(r.items)).catch(() => {})
    }, 250)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [q])

  const ouvrir = async (id) => {
    setEtat({ occupe: true, erreur: null, ok: false })
    try {
      const f = await ficheAdmin(jeton, id)
      setChoisie(f)
      setBrouillon(Object.fromEntries(CHAMPS.map(([c]) => [c, f[c] ?? ''])))
    } catch (err) {
      setEtat({ occupe: false, erreur: erreurDe(err, expirer), ok: false })
      return
    }
    setEtat({ occupe: false, erreur: null, ok: false })
  }

  const enregistrer = async (e) => {
    e.preventDefault()
    const modifies = Object.fromEntries(CHAMPS.filter(([c]) => (brouillon[c] ?? '') !== (choisie[c] ?? '')).map(([c]) => [c, brouillon[c]]))
    if (Object.keys(modifies).length === 0) return setEtat({ occupe: false, erreur: null, ok: true })
    setEtat({ occupe: true, erreur: null, ok: false })
    try {
      const f = await modifierFiche(jeton, choisie.id, modifies)
      setChoisie(f)
      setBrouillon(Object.fromEntries(CHAMPS.map(([c]) => [c, f[c] ?? ''])))
      setEtat({ occupe: false, erreur: null, ok: true })
    } catch (err) {
      setEtat({ occupe: false, erreur: erreurDe(err, expirer), ok: false })
    }
  }

  return (
    <section className="space-y-4 rounded-lg border border-ligne bg-white p-5">
      <h2 className="font-serif text-lg font-semibold">Modifier une mémoire</h2>
      <input className="champ" type="search" placeholder="Rechercher par auteur, thème, filière…" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Rechercher une mémoire" />
      <ul className="max-h-64 divide-y divide-ligne/70 overflow-auto rounded-md border border-ligne text-sm">
        {resultats.map((m) => (
          <li key={m.id}>
            <button type="button" onClick={() => ouvrir(m.id)}
              className={`w-full px-3 py-2 text-left hover:bg-vert-clair/40 ${choisie?.id === m.id ? 'bg-vert-clair/60' : ''}`}>
              <span className="font-medium">{m.theme || 'Sans thème'}</span>
              <span className="block text-encre/70">{m.auteur || 'Auteur inconnu'}</span>
            </button>
          </li>
        ))}
        {resultats.length === 0 && <li className="px-3 py-2 text-encre/70">Aucune mémoire trouvée.</li>}
      </ul>

      {choisie && (
        <form onSubmit={enregistrer} className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            {CHAMPS.map(([c, libelle]) => (
              <label key={c} className={`text-sm ${c === 'theme' ? 'sm:col-span-2' : ''}`}>
                <span className="mb-1 block text-encre/70">{libelle}</span>
                <input className="champ" value={brouillon[c] ?? ''} onChange={(e) => setBrouillon({ ...brouillon, [c]: e.target.value })} />
              </label>
            ))}
          </div>
          <p className="text-xs text-encre/70">
            {choisie.modifie_admin ? 'Cette fiche a été modifiée ici : les imports ne l’écrasent plus. ' : ''}
            Modifier l’auteur, le thème ou le fichier change l’identité de la fiche (un doublon est refusé).
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn btn-plein" disabled={etat.occupe}>
              <Save size={15} aria-hidden="true" />{etat.occupe ? 'Enregistrement…' : 'Enregistrer'}
            </button>
            <Link to={`/memoire/${choisie.id}`} className="text-sm text-vert underline">Voir la fiche publique</Link>
            {etat.ok && <span className="text-sm text-vert-fonce">Enregistré.</span>}
          </div>
        </form>
      )}
      {etat.erreur && <p role="alert" className="text-sm text-red-700">{etat.erreur}</p>}
    </section>
  )
}

export default function Admin() {
  const [jeton, setJeton] = useState(null)
  const [verification, setVerification] = useState(() => Boolean(lireJeton()))

  useEffect(() => {
    document.title = 'Administration — Catalogue des mémoires'
    const memorise = lireJeton()
    if (!memorise) return
    verifierSession(memorise)
      .then(() => setJeton(memorise))
      .catch(() => ecrireJeton(null))
      .finally(() => setVerification(false))
  }, [])

  const connecter = (nouveau) => { ecrireJeton(nouveau); setJeton(nouveau) }
  const expirer = () => { ecrireJeton(null); setJeton(null) }

  const sortir = async () => {
    try { await deconnexion(jeton) } catch { /* session déjà expirée : sans effet */ }
    expirer()
  }

  if (verification) return <div className="mx-auto max-w-3xl px-4 py-16 text-center text-sm text-encre/70">Vérification de la session…</div>
  if (!jeton) return <div className="mx-auto max-w-3xl px-4 pb-12"><Connexion onConnecte={connecter} /></div>

  return (
    <div className="mx-auto max-w-3xl space-y-6 px-4 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-serif text-2xl font-semibold">Administration du catalogue</h1>
        <button type="button" onClick={sortir} className="btn btn-contour"><LogOut size={15} aria-hidden="true" />Se déconnecter</button>
      </div>
      <Importer jeton={jeton} expirer={expirer} />
      <Exporter jeton={jeton} expirer={expirer} />
      <Modifier jeton={jeton} expirer={expirer} />
    </div>
  )
}
