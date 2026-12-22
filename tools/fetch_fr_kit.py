#!/usr/bin/env python3
"""Télécharge, vérifie et installe le kit de survie français + Stack Exchange pour Lastbook.

Dépendances : bibliothèque standard Python uniquement (aucun import de server.py ou engine/).
Voir docs/KIT-SURVIE-FR-NORMANDIE.md pour le guide complet Mac, iPhone et clé USB-C EvaKit.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / 'derived' / 'fr-kit'
RECEIPT_NAME = 'fr-kit-receipt.json'
FICHE_FAMILLE_SRC = ROOT / 'docs' / 'FICHE-FAMILLE-NORMANDIE.md'
USER_AGENT = 'lastbook-fr-kit/1.0'

MAGIC_BYTES = {
    'pdf': b'%PDF-',
    'zim': b'ZIM\x04',
}

KIWIX_WIKIPEDIA = 'https://download.kiwix.org/zim/wikipedia/'
KIWIX_IFIXIT = 'https://download.kiwix.org/zim/ifixit/'
KIWIX_STACKEXCHANGE = 'https://download.kiwix.org/zim/stack_exchange/'
MSF_FR_INDEX = 'https://medicalguidelines.msf.org/fr'

PROFILES = ('essentiel', 'complet', 'iphone')

# Catalogue vérifié en HTTP 200 (octobre-décembre 2026).
# Les tailles en octets servent d'estimation pour `list` ; `fetch` résout aussi
# dynamiquement la dernière édition datée sur les index Kiwix (avec repli sur l'URL vérifiée).
CATALOG = (
    # --- Kiwix FR ---
    {
        'id': 'wikimed-fr-maxi',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'wikipedia_fr_medicine_maxi_2026-10.zim',
        'url': KIWIX_WIKIPEDIA + 'wikipedia_fr_medicine_maxi_2026-10.zim',
        'index_url': KIWIX_WIKIPEDIA,
        'pattern': r'^wikipedia_fr_medicine_maxi_(\d{4}-\d{2})\.zim$',
        'bytes': 864254351,
        'title': 'WikiMed FR complet (avec illustrations)',
        'description': (
            'Encyclopédie médicale Wikipédia en français avec schémas et images '
            '(ne remplace pas un médecin).'
        ),
        'source': 'Kiwix / Wiki Project Med / Wikipédia FR',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'wikimed-fr-nopic',
        'kind': 'zim',
        'profiles': ('iphone',),
        'filename': 'wikipedia_fr_medicine_nopic_2026-10.zim',
        'url': KIWIX_WIKIPEDIA + 'wikipedia_fr_medicine_nopic_2026-10.zim',
        'index_url': KIWIX_WIKIPEDIA,
        'pattern': r'^wikipedia_fr_medicine_nopic_(\d{4}-\d{2})\.zim$',
        'bytes': 320851596,
        'title': 'WikiMed FR léger (sans images, spécial iPhone)',
        'description': (
            'Encyclopédie médicale Wikipédia en français sans images pour Kiwix iOS '
            '(ne remplace pas un médecin).'
        ),
        'source': 'Kiwix / Wiki Project Med / Wikipédia FR',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'ifixit-fr',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'ifixit_fr_all_2026-03.zim',
        'url': KIWIX_IFIXIT + 'ifixit_fr_all_2026-03.zim',
        'index_url': KIWIX_IFIXIT,
        'pattern': r'^ifixit_fr_all_(\d{4}-\d{2})\.zim$',
        'bytes': 3652280723,
        'title': 'iFixit en français',
        'description': 'Guides pas-à-pas de réparation d’appareils, outillage et électronique.',
        'source': 'Kiwix / iFixit',
        'licence': 'CC BY-NC-SA 3.0',
    },
    {
        'id': 'wikipedia-fr-mini',
        'kind': 'zim',
        'profiles': (),
        'optional': True,
        'filename': 'wikipedia_fr_all_mini_2026-11.zim',
        'url': KIWIX_WIKIPEDIA + 'wikipedia_fr_all_mini_2026-11.zim',
        'index_url': KIWIX_WIKIPEDIA,
        'pattern': r'^wikipedia_fr_all_mini_(\d{4}-\d{2})\.zim$',
        'bytes': 5669741696,
        'title': 'Wikipédia FR Mini (optionnel, --with-wikipedia-mini)',
        'description': 'Résumés introductifs de toute Wikipédia en français, sans images.',
        'source': 'Kiwix / Wikipédia FR',
        'licence': 'CC BY-SA 4.0',
    },
    # --- Stack Exchange survie & résilience (profil essentiel) ---
    {
        'id': 'se-diy',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'diy.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'diy.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^diy\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 2086024326,
        'title': 'Stack Exchange — Bricolage / Maison (DIY, EN)',
        'description': 'Plomberie, électricité domestique, chauffage, isolation et réparations maison.',
        'source': 'Kiwix / Stack Exchange (diy.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-gardening',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'gardening.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'gardening.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^gardening\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 933097375,
        'title': 'Stack Exchange — Potager & Jardinage (Gardening, EN)',
        'description': 'Potager, semences, sols, compost, ravageurs et cultures vivrières.',
        'source': 'Kiwix / Stack Exchange (gardening.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-outdoors',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'outdoors.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'outdoors.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^outdoors\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 141820374,
        'title': 'Stack Exchange — Plein air & Survie (Outdoors, EN)',
        'description': 'Bivouac, orientation, filtration d’eau, froid, pluie et matériel de terrain.',
        'source': 'Kiwix / Stack Exchange (outdoors.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-ham',
        'kind': 'zim',
        'profiles': ('essentiel', 'complet'),
        'filename': 'ham.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'ham.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^ham\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 77108284,
        'title': 'Stack Exchange — Radioamateur & Secours radio (Ham, EN)',
        'description': 'Antennes de fortune, propagation, VHF/UHF, alimentation secours et communications.',
        'source': 'Kiwix / Stack Exchange (ham.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    # --- Stack Exchange survie & résilience (ajouts profil complet) ---
    {
        'id': 'se-cooking',
        'kind': 'zim',
        'profiles': ('complet',),
        'filename': 'cooking.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'cooking.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^cooking\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 238098128,
        'title': 'Stack Exchange — Cuisine & Conservation (Cooking, EN)',
        'description': 'Sécurité alimentaire, conserves, fermentation, substitutions et cuisson sobre.',
        'source': 'Kiwix / Stack Exchange (cooking.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-electronics',
        'kind': 'zim',
        'profiles': ('complet',),
        'filename': 'electronics.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'electronics.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^electronics\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 4261397539,
        'title': 'Stack Exchange — Électronique, Batteries & Solaire (EN)',
        'description': 'Batteries 12 V/LiFePO4, panneaux solaires, chargeurs, régulateurs et dépannage.',
        'source': 'Kiwix / Stack Exchange (electronics.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-mechanics',
        'kind': 'zim',
        'profiles': ('complet',),
        'filename': 'mechanics.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'mechanics.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^mechanics\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 341672133,
        'title': 'Stack Exchange — Mécanique auto & Moteurs (Mechanics, EN)',
        'description': 'Entretien véhicule, batterie auto, pannes courantes et moteurs thermiques.',
        'source': 'Kiwix / Stack Exchange (mechanics.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-medicalsciences',
        'kind': 'zim',
        'profiles': ('complet',),
        'filename': 'medicalsciences.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'medicalsciences.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^medicalsciences\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 60659941,
        'title': 'Stack Exchange — Sciences médicales (EN)',
        'description': (
            'Questions-réponses sourcées en sciences médicales '
            '(information générale uniquement, ne remplace jamais un médecin ni le 15).'
        ),
        'source': 'Kiwix / Stack Exchange (medicalsciences.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    {
        'id': 'se-sustainability',
        'kind': 'zim',
        'profiles': ('complet',),
        'filename': 'sustainability.stackexchange.com_en_all_2026-10.zim',
        'url': KIWIX_STACKEXCHANGE + 'sustainability.stackexchange.com_en_all_2026-10.zim',
        'index_url': KIWIX_STACKEXCHANGE,
        'pattern': r'^sustainability\.stackexchange\.com_en_all_(\d{4}-\d{2})\.zim$',
        'bytes': 27687333,
        'title': 'Stack Exchange — Autonomie, Eau & Énergie (Sustainability, EN)',
        'description': 'Sobriété énergétique, récupération d’eau, chauffage et résilience locale.',
        'source': 'Kiwix / Stack Exchange (sustainability.stackexchange.com)',
        'licence': 'CC BY-SA 4.0',
    },
    # --- PDF officiels français & guides médicaux MSF ---
    {
        'id': 'pdf-tous-responsables',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'SGDSN_Guide_Tous_responsables.pdf',
        'url': 'https://www.sgdsn.gouv.fr/files/files/Publications/Tous%20responsables%20-%20Web.pdf',
        'index_url': None,
        'pattern': None,
        'bytes': 13994353,
        'title': 'Guide de l’État « Tous responsables » (SGDSN)',
        'description': 'Kit d’urgence 72 h, bons réflexes face aux crises majeures et numéros officiels.',
        'source': 'SGDSN (sgdsn.gouv.fr)',
        'licence': 'Information publique — État français',
    },
    {
        'id': 'pdf-psc-rtn',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'DGSCGC_References_techniques_nationales_PSC.pdf',
        'url': 'https://www.secourisme.net/IMG/pdf/re_fe_rences_techniques_nationales_-_premiers_secours_citoyen.pdf',
        'index_url': None,
        'pattern': None,
        'bytes': 1175262,
        'title': 'Référentiel national Premiers secours citoyen (PSC, juil. 2026)',
        'description': (
            'Références techniques nationales PSC (arrêté du 7 juillet 2026, DGSCGC). '
            'Miroir secourisme.net (le portail securite-civile.interieur.gouv.fr bloque les scripts HTTP).'
        ),
        'source': 'Ministère de l’Intérieur / DGSCGC (miroir secourisme.net)',
        'licence': 'Document public officiel DGSCGC',
    },
    {
        'id': 'pdf-psc-logigrammes',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'DGSCGC_Logigrammes_PSC.pdf',
        'url': 'https://www.secourisme.net/IMG/pdf/logigrammes_psc.pdf',
        'index_url': None,
        'pattern': None,
        'bytes': 1210545,
        'title': 'Logigrammes Premiers secours citoyen (PSC)',
        'description': 'Arbres de décision visuels rapides pour les gestes de premiers secours (DGSCGC).',
        'source': 'Ministère de l’Intérieur / DGSCGC (miroir secourisme.net)',
        'licence': 'Document public officiel DGSCGC',
    },
    {
        'id': 'pdf-asnr-iode',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'ASNR_Fiche_iode_stable_accident_nucleaire.pdf',
        'url': 'https://recherche-expertise.asnr.fr/sites/default/files/2024-09/fiche-iode-stable_092024.pdf',
        'index_url': None,
        'pattern': None,
        'bytes': 505723,
        'title': 'Risque nucléaire — Prise d’iode stable (ASNR, sept. 2024)',
        'description': 'Fiche officielle ASNR : posologie, rôle et règle stricte de prise sur ordre du préfet.',
        'source': 'ASNR (recherche-expertise.asnr.fr)',
        'licence': 'Document public officiel ASNR',
    },
    {
        'id': 'pdf-ppi-rouen',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'Prefecture76_Consignes_PPI_ZIP_Rouen_2025.pdf',
        'url': 'https://www.seine-maritime.gouv.fr/contenu/telechargement/21216/157320/file/Affiche%20Consignes%20de%20s%C3%A9curit%C3%A9%20-%20PPI%20ZIP%20de%20Rouen%202025.pdf',
        'index_url': None,
        'pattern': None,
        'bytes': 165593,
        'title': 'Consignes de sécurité PPI Vallée de la Seine / Rouen 2025',
        'description': 'Affiche officielle Préfecture de la Seine-Maritime : réflexes Seveso / alerte industrielle.',
        'source': 'Préfecture de la Seine-Maritime (seine-maritime.gouv.fr)',
        'licence': 'Information publique — État français',
    },
    {
        'id': 'pdf-asnr-medical-nucleaire',
        'kind': 'pdf',
        'profiles': ('complet',),
        'filename': 'ASNR_Guide_intervention_medicale_urgence_nucleaire_2023.pdf',
        'url': (
            'https://reglementation-controle.asnr.fr/content/download/190279/file/'
            'Guide%20national%20d%27intervention%20m%C3%A9dicale%20en%20situation%20d%27urgence'
            '%20nucl%C3%A9aire%20ou%20radiologique%20-%20juin%202023.pdf'
        ),
        'index_url': None,
        'pattern': None,
        'bytes': 8175885,
        'title': 'Guide national d’intervention médicale — Urgence nucléaire (ASNR, 2023)',
        'description': 'Référentiel complet ASNR/ASN sur la prise en charge d’urgence radiologique et nucléaire.',
        'source': 'ASNR (reglementation-controle.asnr.fr)',
        'licence': 'Document public officiel ASNR',
    },
    {
        'id': 'pdf-msf-clinique',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'MSF_Guide_clinique_et_therapeutique_FR.pdf',
        'url': 'https://medicalguidelines.msf.org/sites/default/files/2026-05/guideline-170-fr%20%281%29.pdf',
        'index_url': MSF_FR_INDEX,
        'pattern': r'https://medicalguidelines\.msf\.org/sites/default/files/[^"\']*guideline-170-fr[^"\']*\.pdf',
        'bytes': 6890401,
        'title': 'MSF — Guide clinique et thérapeutique (FR)',
        'description': (
            'Manuel clinique de terrain Médecins Sans Frontières en français '
            '(référence informative, ne remplace pas un médecin).'
        ),
        'source': 'Médecins Sans Frontières (medicalguidelines.msf.org)',
        'licence': 'MSF — Usage non commercial / libre consultation',
    },
    {
        'id': 'pdf-msf-medicaments',
        'kind': 'pdf',
        'profiles': ('essentiel', 'complet', 'iphone'),
        'filename': 'MSF_Medicaments_essentiels_FR.pdf',
        'url': 'https://medicalguidelines.msf.org/sites/default/files/pdf/guideline-339-fr.pdf',
        'index_url': MSF_FR_INDEX,
        'pattern': r'https://medicalguidelines\.msf\.org/sites/default/files/[^"\']*guideline-339-fr[^"\']*\.pdf',
        'bytes': 2946935,
        'title': 'MSF — Médicaments essentiels (FR)',
        'description': (
            'Guide pratique des médicaments essentiels MSF en français '
            '(référence informative, ne remplace pas un médecin).'
        ),
        'source': 'Médecins Sans Frontières (medicalguidelines.msf.org)',
        'licence': 'MSF — Usage non commercial / libre consultation',
    },
)

CATALOG_BY_ID = {item['id']: item for item in CATALOG}


def format_size(num_bytes):
    """Formatte une taille en unités décimales lisibles en français (Ko / Mo / Go)."""
    if num_bytes >= 1_000_000_000:
        return f'{num_bytes / 1_000_000_000:.2f} Go'
    if num_bytes >= 1_000_000:
        return f'{num_bytes / 1_000_000:.1f} Mo'
    if num_bytes >= 1_000:
        return f'{num_bytes / 1_000:.0f} Ko'
    return f'{num_bytes} o'


def log(*args):
    print(datetime.datetime.now().strftime('%H:%M:%S'), *args, flush=True)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def verify_magic(path, kind):
    """Vérifie l’en-tête binaire attendu (%PDF- pour les PDF, ZIM\\x04 pour les ZIM)."""
    expected = MAGIC_BYTES.get(kind)
    if not expected:
        raise ValueError(f'Type de fichier inconnu : {kind}')
    with open(path, 'rb') as handle:
        head = handle.read(len(expected))
    if head != expected:
        raise ValueError(
            f'{path.name} : en-tête invalide ({head!r}), attendu {expected!r} pour un fichier {kind.upper()}.'
        )
    return True


def select_items(profile=None, only=None, with_wikipedia_mini=False):
    """Sélectionne les éléments du catalogue selon le profil ou la liste --only."""
    if only:
        ids = [part.strip() for part in only.split(',') if part.strip()]
        unknown = [item_id for item_id in ids if item_id not in CATALOG_BY_ID]
        if unknown:
            raise SystemExit(
                f"Identifiant(s) inconnu(s) : {', '.join(unknown)}. "
                f"Lancez 'python3 tools/fetch_fr_kit.py list' pour voir les identifiants."
            )
        selected = [CATALOG_BY_ID[item_id] for item_id in ids]
    else:
        if profile not in PROFILES:
            raise SystemExit(f"Profil inconnu : {profile}. Choisir parmi : {', '.join(PROFILES)}.")
        selected = [item for item in CATALOG if profile in item['profiles']]

    if with_wikipedia_mini and all(item['id'] != 'wikipedia-fr-mini' for item in selected):
        selected.append(CATALOG_BY_ID['wikipedia-fr-mini'])
    return selected


def parse_kiwix_index(html_text, pattern):
    """Retourne le nom de fichier le plus récent correspondant au motif dans un index HTML Kiwix."""
    regex = re.compile(pattern)
    hrefs = re.findall(r'href=["\']([^"\']+\.zim)["\']', html_text, re.I)
    matches = []
    for href in hrefs:
        name = href.rsplit('/', 1)[-1]
        found = regex.match(name)
        if found:
            sort_key = (found.group(1) if found.lastindex else '', name)
            matches.append((sort_key, name))
    if not matches:
        return None
    matches.sort(key=lambda entry: entry[0])
    return matches[-1][1]


def parse_msf_index(html_text, pattern):
    """Extrait l’URL PDF française correspondante depuis la page medicalguidelines.msf.org/fr."""
    found = re.findall(pattern, html_text, re.I)
    if not found:
        return None
    return sorted(set(found))[-1]


def resolve_latest(item, index_cache=None):
    """Résout la dernière édition disponible sur l’index distant, avec repli sur l’URL vérifiée."""
    index_url = item.get('index_url')
    pattern = item.get('pattern')
    fallback = (item['url'], item['filename'])
    if not index_url or not pattern:
        return fallback

    cache = index_cache if index_cache is not None else {}
    try:
        if index_url not in cache:
            req = urllib.request.Request(index_url, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as response:
                cache[index_url] = response.read().decode('utf-8', 'replace')
        html_text = cache[index_url]
        if item['kind'] == 'zim':
            latest_name = parse_kiwix_index(html_text, pattern)
            if latest_name:
                return urllib.parse.urljoin(index_url, latest_name), latest_name
        else:
            latest_url = parse_msf_index(html_text, pattern)
            if latest_url:
                return latest_url, item['filename']
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log(f"avertissement : résolution dynamique impossible pour {item['id']} ({exc}), utilisation de l’URL vérifiée")
    return fallback


def download_resumable(url, dest, kind, timeout=300):
    """Télécharge vers un fichier .part (avec reprise HTTP Range), vérifie l’en-tête puis renomme atomiquement."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')

    def fetch_once(offset):
        headers = {'User-Agent': USER_AGENT}
        if offset > 0:
            headers['Range'] = f'bytes={offset}-'
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            status = getattr(response, 'status', 200)
            if offset > 0 and status == 206:
                mode = 'ab'
            else:
                mode = 'wb'
            with open(part, mode) as handle:
                shutil.copyfileobj(response, handle, 1 << 20)
            return response.url, response.headers.get('Last-Modified', '')

    offset = part.stat().st_size if part.exists() else 0
    try:
        final_url, last_modified = fetch_once(offset)
    except urllib.error.HTTPError as err:
        if err.code == 416 and offset > 0:
            part.unlink(missing_ok=True)
            final_url, last_modified = fetch_once(0)
        else:
            raise

    try:
        verify_magic(part, kind)
    except ValueError:
        part.unlink(missing_ok=True)
        raise

    part.replace(dest)
    return final_url, last_modified


def read_receipt(folder):
    path = Path(folder) / RECEIPT_NAME
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def write_receipt(folder, receipt):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / RECEIPT_NAME
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def cmd_list(args):
    if args.profile:
        items = select_items(profile=args.profile, with_wikipedia_mini=args.with_wikipedia_mini)
    else:
        items = list(CATALOG)

    if args.json:
        summary = {
            'profiles': {
                name: {
                    'count': len(select_items(profile=name)),
                    'bytes': sum(it['bytes'] for it in select_items(profile=name)),
                }
                for name in PROFILES
            },
            'items': items,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    print('Catalogue du kit de survie français + Stack Exchange (Lastbook Normandie)\n')
    for item in items:
        profs = ', '.join(item['profiles']) if item['profiles'] else 'optionnel (--with-wikipedia-mini)'
        print(f"- {item['id']} [{item['kind'].upper()}] ({format_size(item['bytes'])}) — profils : {profs}")
        print(f"    {item['title']}")
        print(f"    {item['description']}")
        print(f"    URL : {item['url']}")

    print('\nTotaux estimés par profil :')
    for name in PROFILES:
        prof_items = select_items(profile=name)
        total = sum(it['bytes'] for it in prof_items)
        print(f"  - {name:<10} : {len(prof_items):2d} fichiers — {format_size(total)} ({total} octets)")
    complet_wiki = select_items(profile='complet', with_wikipedia_mini=True)
    total_wiki = sum(it['bytes'] for it in complet_wiki)
    print(f"  - complet+wp : {len(complet_wiki):2d} fichiers — {format_size(total_wiki)} ({total_wiki} octets)")
    return 0


def cmd_fetch(args):
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    items = select_items(
        profile=args.profile,
        only=args.only,
        with_wikipedia_mini=args.with_wikipedia_mini,
    )
    receipt = read_receipt(out_dir)
    entries = dict(receipt.get('items', {}))
    index_cache = {}
    now_iso = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()

    for item in items:
        if args.no_resolve:
            url, filename = item['url'], item['filename']
        else:
            url, filename = resolve_latest(item, index_cache=index_cache)
        subdir = 'zim' if item['kind'] == 'zim' else 'pdf'
        dest = out_dir / subdir / filename

        if dest.exists():
            try:
                verify_magic(dest, item['kind'])
                log(f"conservé : {dest.name} ({format_size(dest.stat().st_size)})")
                existing = entries.get(item['id'], {})
                final_url = existing.get('url', url)
                last_modified = existing.get('last_modified', '')
                fetched_at = existing.get('fetched_at', now_iso)
            except ValueError:
                log(f"fichier existant invalide, re-téléchargement : {dest.name}")
                dest.unlink()
                final_url, last_modified = download_resumable(url, dest, item['kind'])
                fetched_at = now_iso
        else:
            log(f"téléchargement : {filename} ({format_size(item['bytes'])} estimés)")
            final_url, last_modified = download_resumable(url, dest, item['kind'])
            fetched_at = now_iso

        size = dest.stat().st_size
        digest = sha256_file(dest)
        entries[item['id']] = {
            'id': item['id'],
            'kind': item['kind'],
            'filename': dest.name,
            'relpath': f'{subdir}/{dest.name}',
            'url': final_url,
            'bytes': size,
            'sha256': digest,
            'last_modified': last_modified,
            'fetched_at': fetched_at,
            'title': item['title'],
            'source': item['source'],
            'licence': item['licence'],
        }
        write_receipt(out_dir, {
            'version': 1,
            'profile': args.profile if not args.only else 'custom',
            'updated_at': now_iso,
            'items': entries,
        })

    total_bytes = sum(entries[it['id']]['bytes'] for it in items if it['id'] in entries)
    log(f"terminé : {len(items)} élément(s), {format_size(total_bytes)} dans {out_dir}")
    log(f"reçu écrit : {out_dir / RECEIPT_NAME}")
    return 0


def _collect_files(src_dir, kind):
    """Trouve les fichiers .zim ou .pdf dans <src>/<kind>/ (ou à la racine de <src>)."""
    ext = '.zim' if kind == 'zim' else '.pdf'
    sub = Path(src_dir) / kind
    candidates = []
    if sub.is_dir():
        candidates.extend(sorted(p for p in sub.iterdir() if p.is_file() and p.suffix.lower() == ext))
    if not candidates and Path(src_dir).is_dir():
        candidates.extend(sorted(p for p in Path(src_dir).iterdir() if p.is_file() and p.suffix.lower() == ext))
    return candidates


def _atomic_copy(src, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + '.tmp')
    shutil.copy2(src, tmp)
    tmp.replace(dst)


def cmd_install(args):
    src_dir = Path(args.source).expanduser().resolve()
    target = Path(args.into).expanduser().resolve()
    if not target.exists():
        raise SystemExit(f"Dossier LastbookData introuvable : {target}")
    if not src_dir.exists():
        raise SystemExit(f"Dossier source du kit introuvable : {src_dir}. Lancez d'abord `fetch`.")

    zims = _collect_files(src_dir, 'zim')
    pdfs = _collect_files(src_dir, 'pdf')
    if not zims and not pdfs:
        raise SystemExit(f"Aucun fichier .zim ni .pdf trouvé dans {src_dir}.")

    collections_dir = target / 'library-data' / 'collections'
    survie_dir = target / 'Survie-FR'
    collections_dir.mkdir(parents=True, exist_ok=True)
    survie_dir.mkdir(parents=True, exist_ok=True)

    has_wikimed_maxi = any(p.name.startswith('wikipedia_fr_medicine_maxi_') for p in zims)
    copied_zims = []
    for zpath in zims:
        if has_wikimed_maxi and zpath.name.startswith('wikipedia_fr_medicine_nopic_'):
            log(f"ZIM ignoré sur Mac (version maxi déjà présente) : {zpath.name}")
            continue
        verify_magic(zpath, 'zim')
        _atomic_copy(zpath, collections_dir / zpath.name)
        copied_zims.append(zpath.name)
        log(f"ZIM installé : {collections_dir / zpath.name}")

    copied_pdfs = []
    for ppath in pdfs:
        verify_magic(ppath, 'pdf')
        _atomic_copy(ppath, survie_dir / ppath.name)
        copied_pdfs.append(ppath.name)
        log(f"PDF installé : {survie_dir / ppath.name}")

    if FICHE_FAMILLE_SRC.is_file():
        _atomic_copy(FICHE_FAMILLE_SRC, survie_dir / FICHE_FAMILLE_SRC.name)
        log(f"Fiche familiale copiée : {survie_dir / FICHE_FAMILLE_SRC.name}")

    receipt_path = src_dir / RECEIPT_NAME
    if receipt_path.is_file():
        _atomic_copy(receipt_path, survie_dir / RECEIPT_NAME)

    log(
        f"installation terminée : {len(copied_zims)} ZIM dans library-data/collections/, "
        f"{len(copied_pdfs)} PDF dans Survie-FR/ (catalog.json, derived/geo/ et ZIM existants intacts)."
    )
    return 0


def build_iphone_readme(zim_name, pdf_names):
    lines = [
        'KIT D’URGENCE HORS-LIGNE — NORMANDIE (iPhone)',
        '=============================================',
        '',
        '1. COPIER HORS ICLOUD',
        '   Transférer tout ce dossier « URGENCE-iPhone » par AirDrop ou câble USB',
        '   dans l’app Fichiers -> « Sur mon iPhone » (JAMAIS dans iCloud Drive,',
        '   car iOS peut décharger les fichiers iCloud quand le réseau disparaît).',
        '',
        '2. OUVRIR L’ENCYCLOPÉDIE MÉDICALE DANS KIWIX iOS',
        '   - Installer l’application gratuite et open-source « Kiwix » (App Store).',
        '   - Dans Fichiers -> « Sur mon iPhone » -> URGENCE-iPhone, toucher :',
        f"     {zim_name or '(aucun fichier WikiMed FR inclus — relancer fetch --profile iphone)'}",
        '     puis Partager -> Ouvrir dans Kiwix (ou importer depuis Kiwix).',
        '   - Rappel : ces contenus médicaux ne remplacent jamais un médecin ni le 15 / 112.',
        '',
        '3. COMPLÉTER LES 2 AUTRES APPS HORS-LIGNE SUR IPHONE',
        '   - Cartes & GPS hors-ligne : Organic Maps -> télécharger « France - Normandie ».',
        '   - Traduction hors-ligne : Apple Traduire -> télécharger Français et Anglais.',
        '',
        '4. DOCUMENTS PDF ET FICHE FAMILLE INCLUS',
        '   - FICHE-FAMILLE-NORMANDIE.md (à compléter puis imprimer/plastifier en 2 pages A4)',
    ]
    for name in pdf_names:
        lines.append(f'   - {name}')
    lines.extend([
        '',
        '5. TEST MODE AVION (< 30 SECONDES)',
        '   Activer le mode avion (Wi-Fi + cellulaire coupés) et vérifier :',
        '   [ ] Kiwix ouvre WikiMed FR et répond à une recherche (« brûlure » ou « déshydratation »)',
        '   [ ] Fichiers ouvre le PDF « Tous responsables » et les logigrammes PSC sans réseau',
        '   [ ] Organic Maps affiche votre commune en Normandie avec calcul d’itinéraire',
        '',
    ])
    return '\n'.join(lines)


def _pick_iphone_zim(zims):
    """Préfère WikiMed FR nopic (léger), sinon WikiMed FR maxi."""
    nopic = [p for p in zims if p.name.startswith('wikipedia_fr_medicine_nopic_')]
    if nopic:
        return nopic[-1]
    maxi = [p for p in zims if p.name.startswith('wikipedia_fr_medicine_maxi_')]
    if maxi:
        return maxi[-1]
    return None


def cmd_export_iphone(args):
    src_dir = Path(args.source).expanduser().resolve()
    to_dir = Path(args.to).expanduser().resolve()
    if not src_dir.exists():
        raise SystemExit(f"Dossier source du kit introuvable : {src_dir}. Lancez d'abord `fetch --profile iphone`.")

    bundle = to_dir if to_dir.name == 'URGENCE-iPhone' else to_dir / 'URGENCE-iPhone'
    bundle.mkdir(parents=True, exist_ok=True)

    zims = _collect_files(src_dir, 'zim')
    pdfs = _collect_files(src_dir, 'pdf')
    wikimed = _pick_iphone_zim(zims)

    if wikimed is not None:
        verify_magic(wikimed, 'zim')
        _atomic_copy(wikimed, bundle / wikimed.name)
        log(f"WikiMed FR copié : {bundle / wikimed.name}")
    else:
        log("avertissement : aucun fichier WikiMed FR trouvé (lancez `fetch --profile iphone`).")

    copied_pdfs = []
    for ppath in pdfs:
        verify_magic(ppath, 'pdf')
        _atomic_copy(ppath, bundle / ppath.name)
        copied_pdfs.append(ppath.name)
        log(f"PDF copié : {bundle / ppath.name}")

    if FICHE_FAMILLE_SRC.is_file():
        _atomic_copy(FICHE_FAMILLE_SRC, bundle / FICHE_FAMILLE_SRC.name)
        log(f"Fiche familiale copiée : {bundle / FICHE_FAMILLE_SRC.name}")

    readme_path = bundle / 'LISEZMOI-IPHONE.txt'
    readme_text = build_iphone_readme(wikimed.name if wikimed else None, copied_pdfs)
    tmp_readme = readme_path.with_suffix('.tmp')
    tmp_readme.write_text(readme_text, encoding='utf-8')
    tmp_readme.replace(readme_path)
    log(f"export iPhone prêt : {bundle}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description='Gère le kit de survie français + Stack Exchange pour Lastbook (Mac & iPhone).'
    )
    sub = parser.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', help='Affiche le catalogue et les tailles estimées par profil.')
    p_list.add_argument('--profile', choices=PROFILES, help='Filtre l’affichage sur un profil précis.')
    p_list.add_argument('--with-wikipedia-mini', action='store_true',
                        help='Inclut Wikipédia FR Mini dans le filtre.')
    p_list.add_argument('--json', action='store_true', help='Sortie au format JSON.')
    p_list.set_defaults(func=cmd_list)

    p_fetch = sub.add_parser('fetch', help='Télécharge les ZIM et PDF avec reprise et vérification.')
    p_fetch.add_argument('--profile', choices=PROFILES, default='essentiel',
                         help='Profil à télécharger (défaut : essentiel).')
    p_fetch.add_argument('--only', help='Liste d’identifiants séparés par des virgules (ex. wikimed-fr-nopic,pdf-asnr-iode).')
    p_fetch.add_argument('--with-wikipedia-mini', action='store_true',
                         help='Ajoute Wikipédia FR Mini (~5,67 Go).')
    p_fetch.add_argument('--out', default=str(DEFAULT_OUT),
                         help=f'Dossier de téléchargement (défaut : {DEFAULT_OUT}).')
    p_fetch.add_argument('--no-resolve', action='store_true',
                         help='Utilise directement les URLs datées vérifiées sans interroger les index.')
    p_fetch.set_defaults(func=cmd_fetch)

    p_install = sub.add_parser('install', help='Installe les ZIM et PDF dans un dossier LastbookData.')
    p_install.add_argument('--into', required=True, help='Chemin vers LastbookData.')
    p_install.add_argument('--from', dest='source', default=str(DEFAULT_OUT),
                           help=f'Dossier source téléchargé par fetch (défaut : {DEFAULT_OUT}).')
    p_install.set_defaults(func=cmd_install)

    p_iphone = sub.add_parser('export-iphone', help='Assemble le dossier URGENCE-iPhone prêt pour AirDrop / USB.')
    p_iphone.add_argument('--to', required=True, help='Dossier de destination où créer URGENCE-iPhone/.')
    p_iphone.add_argument('--from', dest='source', default=str(DEFAULT_OUT),
                          help=f'Dossier source téléchargé par fetch (défaut : {DEFAULT_OUT}).')
    p_iphone.set_defaults(func=cmd_export_iphone)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
