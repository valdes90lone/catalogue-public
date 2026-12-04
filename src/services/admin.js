// Client de l'espace d'administration. Seul fichier du site qui envoie des écritures, et uniquement
// vers /api/admin/… avec le jeton obtenu par le mot de passe. Le jeton n'est gardé qu'en mémoire (onglet).
import { ApiError, construireQuery, urlApi } from './api.js'

async function requete(methode, chemin, { jeton, corps, brut, type, params } = {}) {
  const entetes = { Accept: 'application/json' }
  if (jeton) entetes.Authorization = `Bearer ${jeton}`
  let donnees
  if (brut !== undefined) {
    entetes['Content-Type'] = type || 'application/octet-stream'
    donnees = brut
  } else if (corps !== undefined) {
    entetes['Content-Type'] = 'application/json'
    donnees = JSON.stringify(corps)
  }
  let reponse
  try {
    reponse = await fetch(`${urlApi(chemin)}${construireQuery(params)}`, { method: methode, headers: entetes, body: donnees })
  } catch {
    throw new ApiError('Impossible de joindre le serveur du catalogue.', 'reseau')
  }
  if (!reponse.ok) {
    let detail = null
    try { detail = (await reponse.json()).detail } catch { /* corps non JSON */ }
    throw new ApiError(detail?.message || `Le serveur a répondu avec une erreur (${reponse.status}).`,
      detail?.code || 'serveur', reponse.status)
  }
  return reponse
}

export const connexion = async (motDePasse) => (await requete('POST', '/admin/connexion', { corps: { mot_de_passe: motDePasse } })).json()
export const deconnexion = (jeton) => requete('POST', '/admin/deconnexion', { jeton })
export const verifierSession = (jeton) => requete('GET', '/admin/session', { jeton })
export const ficheAdmin = async (jeton, id) => (await requete('GET', `/admin/memoires/${encodeURIComponent(id)}`, { jeton })).json()
export const modifierFiche = async (jeton, id, champs) =>
  (await requete('PATCH', `/admin/memoires/${encodeURIComponent(id)}`, { jeton, corps: champs })).json()

export const importer = async (jeton, fichier, { type, synchroniser, feuille }) =>
  (await requete('POST', '/admin/import', {
    jeton, brut: fichier, type: 'application/octet-stream',
    params: { type, synchroniser: synchroniser ? '1' : '0', feuille: feuille || undefined },
  })).json()

export async function telechargerExport(jeton) {
  const reponse = await requete('GET', '/admin/export', { jeton })
  const blob = await reponse.blob()
  const brut = reponse.headers.get('Content-Disposition') || ''
  const nom = /filename="([^"]+)"/.exec(brut)?.[1] || 'memoires.xlsx'
  return { blob, nom }
}
