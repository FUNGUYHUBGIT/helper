#!/usr/bin/env python3
"""Robot des « Actualités du monde » de Helper.

Il tourne tout seul sur GitHub Actions (voir .github/workflows/actus.yml), plusieurs fois par jour :
  1. il lit les flux RSS publics de grands médias francophones ;
  2. il regroupe les articles qui parlent du même événement : plus un événement est repris par plusieurs
     médias, plus il est jugé important ;
  3. il écarte ce qui ne convient pas à des collégiens (faits divers violents, directs, publicités…) ;
  4. pour chaque actu retenue, il ouvre la page de l'article pour récupérer son image d'aperçu
     (balise og:image) et l'icône du site ;
  5. il met à jour donnees/monde.json (lu par le site) et donnees/monde-maj.json (date de mise à jour).

Aucune bibliothèque à installer : seulement Python 3.
"""
import html, json, re, sys, unicodedata, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "donnees" / "monde.json"
FICHIER_MAJ = RACINE / "donnees" / "monde-maj.json"
UA = "Mozilla/5.0 (compatible; HelperActusBot/1.0; +https://funguyhubgit.github.io/helper/)"

# (adresse du flux, nom du média, rubrique par défaut ou None = à deviner, flux « à la une »)
FLUX = [
    ("https://www.francetvinfo.fr/titres.rss", "franceinfo", None, True),
    ("https://www.francetvinfo.fr/monde.rss", "franceinfo", "international", False),
    ("https://www.francetvinfo.fr/politique.rss", "franceinfo", "france", False),
    ("https://www.francetvinfo.fr/economie.rss", "franceinfo", "economie", False),
    ("https://www.francetvinfo.fr/sciences.rss", "franceinfo", "sciences", False),
    ("https://www.francetvinfo.fr/sante.rss", "franceinfo", "sante", False),
    ("https://www.francetvinfo.fr/culture.rss", "franceinfo", "culture", False),
    ("https://www.francetvinfo.fr/sports.rss", "franceinfo", "sport", False),
    ("https://www.francetvinfo.fr/internet.rss", "franceinfo", "techno", False),
    ("https://www.francetvinfo.fr/meteo/climat.rss", "franceinfo", "environnement", False),
    ("https://www.lemonde.fr/rss/une.xml", "Le Monde", None, True),
    ("https://www.lemonde.fr/international/rss_full.xml", "Le Monde", "international", False),
    ("https://www.lemonde.fr/politique/rss_full.xml", "Le Monde", "france", False),
    ("https://www.lemonde.fr/economie/rss_full.xml", "Le Monde", "economie", False),
    ("https://www.lemonde.fr/sciences/rss_full.xml", "Le Monde", "sciences", False),
    ("https://www.lemonde.fr/planete/rss_full.xml", "Le Monde", "environnement", False),
    ("https://www.lemonde.fr/pixels/rss_full.xml", "Le Monde", "techno", False),
    ("https://www.lemonde.fr/sante/rss_full.xml", "Le Monde", "sante", False),
    ("https://www.lemonde.fr/culture/rss_full.xml", "Le Monde", "culture", False),
    ("https://www.lemonde.fr/sport/rss_full.xml", "Le Monde", "sport", False),
    ("https://www.france24.com/fr/rss", "France 24", None, True),
    ("https://www.rfi.fr/fr/rss", "RFI", None, True),
    ("https://www.20minutes.fr/feeds/rss-une.xml", "20 Minutes", None, True),
    ("https://www.ouest-france.fr/rss/une", "Ouest-France", None, True),
    ("https://www.rfi.fr/fr/afrique/rss", "RFI", "international", False),
    ("https://www.rfi.fr/fr/science/rss", "RFI", "sciences", False),
    ("https://www.rfi.fr/fr/environnement/rss", "RFI", "environnement", False),
    ("https://www.1jour1actu.com/feed", "1jour1actu", None, False),
    ("https://www.futura-sciences.com/rss/actualites.xml", "Futura", "sciences", False),
    ("https://www.numerama.com/feed/", "Numerama", "techno", False),
]

RUBRIQUES = ["international", "france", "economie", "sciences", "environnement", "techno", "sante", "culture", "sport"]
# mots qui permettent de deviner la rubrique (textes sans accents, en minuscules)
INDICES = {
    "sport": ["football", "ligue 1", "ligue des champions", "match", "rugby", "tennis", "olympi", "tour de france", "coupe du monde", "psg", "championnat", "handball", "basket", "formule 1", "athletisme", "mbappe", "biathlon", "ski alpin"],
    "sciences": ["espace", "nasa", "fusee", "satellite", "astronom", "scientifique", "decouverte", "chercheur", "telescope", "asteroide", " lune ", "planete mars", "physique", "archeolog", "fossile", "dinosaure"],
    "environnement": ["climat", "cop3", "rechauffement", "biodiversite", "pollution", "ecolog", "inondation", "secheresse", "canicule", "tempete", "ouragan", "cyclone", "incendie de foret", "glacier", "especes"],
    "sante": ["sante", "hopital", "virus", "epidemie", "vaccin", "maladie", "medecin", "cancer", "grippe", "medicament"],
    "techno": ["intelligence artificielle", " ia ", "numerique", "smartphone", "apple", "google", "internet", "reseaux sociaux", "cyber", "tiktok", "chatgpt", "robot", "jeu video"],
    "economie": ["economie", "inflation", "chomage", "entreprise", "bourse", "budget", "impot", "emploi", "salaire", "croissance", "banque", "carburant", "prix de", "commerce", "douane"],
    "culture": ["film", "cinema", "musique", "livre", "festival", "exposition", "musee", "artiste", "concert", "serie ", "theatre", "prix goncourt", "patrimoine"],
    "france": ["gouvernement", "assemblee", "senat", "premier ministre", "macron", "depute", "ministre", "elysee", "municipales", "projet de loi", "en france", "francais", "paris", "region"],
}
# sujets écartés : pas adaptés à des élèves de 14-15 ans, ou pas des articles
ECARTES = ["viol ", "violee", "violees", "viols", "pedocrim", "pedophil", "sexuel", "inceste", "proxenet", "porno", "suicid", "decapit", "tortur", "egorg", "feminicide",
           "meurtre", "meurtri", "assassin", "poignard", "fait divers", "faits divers", "horoscope", "jeu concours", "bon plan", "code promo", " promo ", " soldes",
           "en direct", "direct.", "direct -", " live ", "replay", "podcast", "revue de presse", "quiz", "mots croises", "programme tv", "abonnez", "newsletter",
           "cadavre", "corps sans vie", " pendu", " noye", "enlevement", "kidnapp", " otage"]
MOTS_VIDES = set("""le la les un une des du de d l a au aux et ou en dans sur pour par avec sans sous ce cet cette ces son sa ses leur leurs qui que quoi dont ne pas plus moins
est sont ete etre fait faire apres avant entre contre vers chez comme mais aussi tres tout tous toute toutes selon face pourquoi comment quand alors deja encore
il elle ils elles on nous vous je se s y n qu c ans an jour jours an nouvelle nouveau nouveaux nouvelles premier premiere deux trois video info infos direct""".split())

def sans_accent(t):
    t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode()
    return t.lower()

def telecharger(url, limite=600_000, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "fr-FR,fr;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        brut = r.read(limite)
        enc = r.headers.get_content_charset() or "utf-8"
    return brut.decode(enc, "replace")

def nettoyer(t):
    t = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", str(t or ""), flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(html.unescape(t))
    return re.sub(r"\s+", " ", t).strip()

def balise(bloc, nom):
    m = re.search(rf"<{nom}\b[^>]*>(.*?)</{nom}>", bloc, re.S | re.I)
    return nettoyer(m.group(1)) if m else ""

def attribut(bloc, nom, attr):
    m = re.search(rf"<{nom}\b[^>]*\b{attr}\s*=\s*[\"']([^\"']+)[\"']", bloc, re.I)
    return html.unescape(m.group(1)) if m else ""

def lire_date(t):
    t = (t or "").strip()
    if not t: return None
    try:
        d = parsedate_to_datetime(t)
    except Exception:
        try: d = datetime.fromisoformat(t.replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def nettoyer_titre(t):
    # « VIDEO. », « INFO FRANCEINFO. », « RECIT - » … en début de titre
    t = re.sub(r"^(?:[A-ZÀ-ÖØ-Þ'’ ]{3,40})(?:\.|\s[-–:]) ", "", t).strip()
    return t[:1].upper() + t[1:] if t else t

def lire_flux(url, source, rubrique, une):
    try:
        texte = telecharger(url)
    except Exception as e:
        print(f"  ✗ {source} {url} : {e}", file=sys.stderr); return []
    blocs = re.findall(r"<item\b.*?</item>", texte, re.S | re.I) or re.findall(r"<entry\b.*?</entry>", texte, re.S | re.I)
    sortie = []
    for b in blocs[:60]:
        titre = nettoyer_titre(balise(b, "title"))
        lien = balise(b, "link") or attribut(b, "link", "href")
        if not lien.startswith("http"):
            lien = attribut(b, "link", "href")
        desc = balise(b, "description") or balise(b, "summary") or balise(b, "content")
        date = lire_date(balise(b, "pubDate") or balise(b, "dc:date") or balise(b, "published") or balise(b, "updated"))
        image = attribut(b, "media:content", "url") or attribut(b, "media:thumbnail", "url") or attribut(b, "enclosure", "url")
        if image and not re.search(r"\.(jpe?g|png|webp)(\?|$)|/img|image|photo", image, re.I): image = ""
        if not titre or not lien.startswith("http") or not date: continue
        sortie.append({"titre": titre, "url": lien.strip(), "resume": desc, "date": date, "image": image, "source": source, "rubrique": rubrique, "une": une})
    print(f"  ✓ {source:<11} {len(sortie):>3} articles  {url}")
    return sortie

def mots(t):
    return {m for m in re.findall(r"[a-z0-9]+", sans_accent(t)) if len(m) > 3 and m not in MOTS_VIDES}

def meme_evenement(a, b):
    ma, mb = a["_mots"], b["_mots"]
    if not ma or not mb: return False
    commun = len(ma & mb)
    return commun >= 3 or (commun >= 2 and commun / min(len(ma), len(mb)) >= 0.5)

def deviner_rubrique(art):
    if art["rubrique"]: return art["rubrique"]
    t = " " + sans_accent(art["titre"] + " " + art["resume"][:300]) + " "
    scores = {r: sum(t.count(m) for m in ms) for r, ms in INDICES.items()}
    meilleure = max(scores, key=scores.get)
    return meilleure if scores[meilleure] else "international"

def convient(art):
    t = " " + sans_accent(art["titre"] + " " + art["resume"][:400]) + " "
    return not any(m in t for m in ECARTES)

def resume_court(desc, titre, n=280):
    d = nettoyer(desc)
    if not d or sans_accent(d).startswith(sans_accent(titre)[:40]) and len(d) < len(titre) + 20: return ""
    if len(d) <= n: return d
    coupe = d[:n]
    p = max(coupe.rfind(". "), coupe.rfind("! "), coupe.rfind("? "))
    return (coupe[:p + 1] if p > 120 else coupe[:coupe.rfind(" ")] + "…").strip()

def apercu_page(url):
    """Image d'aperçu (og:image) et icône du site, lues dans la page de l'article."""
    try:
        page = telecharger(url, limite=400_000, timeout=15)
    except Exception as e:
        print(f"    (page illisible : {e})", file=sys.stderr); return "", ""
    tete = page[:200_000]
    def meta(*noms):
        for n in noms:
            for motif in (rf"<meta[^>]+(?:property|name)\s*=\s*[\"']{n}[\"'][^>]*content\s*=\s*[\"']([^\"']+)", rf"<meta[^>]+content\s*=\s*[\"']([^\"']+)[\"'][^>]*(?:property|name)\s*=\s*[\"']{n}[\"']"):
                m = re.search(motif, tete, re.I)
                if m: return html.unescape(m.group(1))
        return ""
    image = meta("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")
    icone = ""
    for rel in ("apple-touch-icon", "icon", "shortcut icon"):
        m = re.search(rf"<link[^>]+rel\s*=\s*[\"']{rel}[\"'][^>]*href\s*=\s*[\"']([^\"']+)", tete, re.I) or re.search(rf"<link[^>]+href\s*=\s*[\"']([^\"']+)[\"'][^>]*rel\s*=\s*[\"']{rel}[\"']", tete, re.I)
        if m: icone = urllib.parse.urljoin(url, html.unescape(m.group(1))); break
    image = urllib.parse.urljoin(url, image) if image else ""
    return (image if image.startswith("https://") else ""), (icone if icone.startswith("https://") else "")

def slug(t, n=6):
    return "-".join(list(re.findall(r"[a-z0-9]+", sans_accent(t)))[:n]) or "actu"

def main():
    maintenant = datetime.now(timezone.utc)
    try: existantes = json.loads(FICHIER.read_text(encoding="utf-8"))
    except Exception: existantes = []
    # ménage : on garde 21 jours d'actus
    limite = (maintenant - timedelta(days=21)).date().isoformat()
    existantes = [a for a in existantes if isinstance(a, dict) and a.get("id") and str(a.get("date", "")) >= limite]
    for a in existantes: a["_mots"] = mots(a.get("titre", ""))
    urls_connues = {a.get("url") for a in existantes}

    print("Lecture des flux :")
    articles = []
    for url, source, rub, une in FLUX:
        articles += lire_flux(url, source, rub, une)
    recents = [a for a in articles if maintenant - a["date"] <= timedelta(hours=48) and convient(a)]
    for a in recents: a["_mots"] = mots(a["titre"])

    # regroupement par événement
    groupes = []
    for a in sorted(recents, key=lambda x: x["date"], reverse=True):
        for g in groupes:
            if any(meme_evenement(a, b) for b in g): g.append(a); break
        else: groupes.append([a])

    candidats = []
    for g in groupes:
        sources = {a["source"] for a in g}
        # l'article principal : celui d'un flux « à la une », sinon le plus récent avec une image
        g.sort(key=lambda a: (a["une"], bool(a["image"]), bool(a["resume"]), a["date"]), reverse=True)
        p = g[0]
        if p["url"] in urls_connues or any(a["url"] in urls_connues for a in g): continue
        recent_existant = [e for e in existantes if str(e.get("date", "")) >= (maintenant - timedelta(days=5)).date().isoformat()]
        if any(meme_evenement(p, e) for e in recent_existant): continue
        heures = (maintenant - p["date"]).total_seconds() / 3600
        score = 3 * (len(sources) - 1) + 2 * any(a["une"] for a in g) + len(g) * 0.5 - heures / 24
        rub = next((a["rubrique"] for a in g if a["rubrique"]), None) or deviner_rubrique(p)
        aussi, vus = [], {p["source"]}
        for a in g[1:]:
            if a["source"] not in vus: vus.add(a["source"]); aussi.append({"source": a["source"], "url": a["url"]})
        candidats.append({"p": p, "score": score, "rub": rub, "aussi": aussi[:4], "nb": len(sources)})

    candidats.sort(key=lambda c: c["score"], reverse=True)
    choisis, par_rub = [], {}
    # d'abord les grands événements (repris par plusieurs médias ou à la une), puis quelques sujets plus légers
    # (un seul média) pour que chaque rubrique soit vivante, sans en mettre trop
    seuls = {}
    for c in candidats:
        if len(choisis) >= 26: break
        if par_rub.get(c["rub"], 0) >= 6: continue
        if c["nb"] < 2 and not c["p"]["une"]:
            if seuls.get(c["rub"], 0) >= 2 or not c["p"]["resume"]: continue
            seuls[c["rub"]] = seuls.get(c["rub"], 0) + 1
        choisis.append(c); par_rub[c["rub"]] = par_rub.get(c["rub"], 0) + 1

    print(f"\n{len(recents)} articles récents, {len(groupes)} événements, {len(choisis)} retenus :")
    ids = {a["id"] for a in existantes}
    nouvelles = []
    for c in choisis:
        p = c["p"]
        image, icone = apercu_page(p["url"])
        jour = p["date"].astimezone(timezone(timedelta(hours=1))).date().isoformat()
        base = f"m-{jour}-{slug(p['titre'])}"; ident, k = base, 2
        while ident in ids: ident = f"{base}-{k}"; k += 1
        ids.add(ident)
        nouvelles.append({"id": ident, "titre": p["titre"][:160], "resume": resume_court(p["resume"], p["titre"]), "categorie": c["rub"],
                          "source": p["source"], "url": p["url"], "date": jour, "heure": p["date"].astimezone(timezone.utc).isoformat(timespec="minutes"),
                          "image": image or p["image"] if (image or p["image"] or "").startswith("https://") else "", "icone": icone, "aussi": c["aussi"],
                          "importance": round(c["score"], 1), "ajoutePar": "robot"})
        print(f"  + [{c['rub']:<13}] {p['source']:<10} {p['titre'][:90]}")

    toutes = nouvelles + existantes
    for a in toutes: a.pop("_mots", None)
    toutes.sort(key=lambda a: (str(a.get("date", "")), str(a.get("heure", ""))), reverse=True)
    toutes = toutes[:220]
    FICHIER.write_text(json.dumps(toutes, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sources = sorted({s for _, s, _, _ in FLUX})
    FICHIER_MAJ.write_text(json.dumps({"le": maintenant.isoformat(timespec="minutes"), "ajoutees": len(nouvelles), "total": len(toutes), "sources": sources}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n{len(nouvelles)} actus ajoutées, {len(toutes)} au total.")

if __name__ == "__main__":
    main()
