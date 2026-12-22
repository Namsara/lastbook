#!/usr/bin/env python3
"""Télécharge, vérifie et installe le kit de survie français + Stack Exchange pour Lastbook.

Dépendances : bibliothèque standard Python uniquement (aucun import de server.py ou engine/).
Voir docs/KIT-SURVIE-FR-NORMANDIE.md pour le guide complet Mac, iPhone et clé USB-C EvaKit.
"""
import argparse
import datetime
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / 'derived' / 'fr-kit'
RECEIPT_NAME = 'fr-kit-receipt.json'
FICHES_FAMILLE = (
    ROOT / 'docs' / 'FICHE-FAMILLE-NORMANDIE.html',  # à imprimer : 2 pages A4 recto-verso
    ROOT / 'docs' / 'FICHE-FAMILLE-NORMANDIE.md',
)
USER_AGENT = 'lastbook-fr-kit/1.0'
# Erreurs attendues (réseau, disque, fichier refusé) : message clair, sans trace Python.
EXPECTED_ERRORS = (OSError, http.client.HTTPException, ValueError)
OPEN_FLAGS = getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)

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
        'sha256': '4d5401cdaafe94aa8cdc521ce54174b39f4c00dabb0d0483096e4e86d0a6076b',
        'title': 'Référentiel national Premiers secours citoyen (PSC, juil. 2026)',
        'description': (
            'Références techniques nationales PSC (arrêté du 7 juillet 2026, DGSCGC). '
            'Miroir non officiel secourisme.net, empreinte SHA-256 vérifiée '
            '(le portail securite-civile.interieur.gouv.fr bloque les scripts HTTP).'
        ),
        'source': 'Ministère de l’Intérieur / DGSCGC (miroir non officiel secourisme.net)',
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
        'sha256': '07c30a32672d1571ddd201479cae6e8920301aa61e913cda1924b382cfda9231',
        'title': 'Logigrammes Premiers secours citoyen (PSC)',
        'description': (
            'Arbres de décision visuels rapides pour les gestes de premiers secours (DGSCGC). '
            'Miroir non officiel secourisme.net, empreinte SHA-256 vérifiée.'
        ),
        'source': 'Ministère de l’Intérieur / DGSCGC (miroir non officiel secourisme.net)',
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


def resolve_root(path):
    """Dossier racine donné par l’utilisateur ; un lien symbolique est refusé au profit du vrai dossier."""
    path = Path(path).expanduser()
    if path.is_symlink():
        raise ValueError(f'{path} est un lien symbolique, refusé. Indiquez le vrai dossier : {path.resolve()}')
    return path.resolve()


def safe_path(root, *parts):
    """Chemin sous <root>, en refusant les liens symboliques et toute sortie de la racine."""
    path = Path(root)
    for part in parts:
        if part in ('', '.', '..') or '/' in part or '\\' in part:
            raise ValueError(f'Nom de fichier refusé : {part!r}')
        path = path / part
        if path.is_symlink():
            raise ValueError(f'Lien symbolique refusé : {path}')
    if not path.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError(f'Chemin hors du dossier attendu : {path}')
    return path


def create_exclusive(path):
    """Crée un fichier neuf ; échoue s’il existe déjà, même sous forme de lien symbolique."""
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | OPEN_FLAGS, 0o666), 'wb')


def temp_path(dst):
    return dst.with_name(f'.{dst.name}.{secrets.token_hex(6)}.tmp')


def write_atomic(dst, text):
    dst = Path(dst)
    tmp = temp_path(dst)
    try:
        with create_exclusive(tmp) as handle:
            handle.write(text.encode('utf-8'))
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)


def verify_sha256(name, found, expected, origin):
    if expected and found != expected:
        raise ValueError(
            f'{name} : empreinte SHA-256 différente de celle du {origin} '
            f'(attendu {expected}, obtenu {found}). Fichier altéré ou remplacé par une autre édition.'
        )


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
    except EXPECTED_ERRORS as exc:
        log(f"avertissement : résolution dynamique impossible pour {item['id']} ({exc}), utilisation de l’URL vérifiée")
    return fallback


def promised_size(response, offset):
    """Retourne (début, taille totale promise ou None) ; refuse une réponse qui ne suit pas la demande."""
    status = getattr(response, 'status', 200)
    length = response.headers.get('Content-Length')
    length = int(length) if length is not None else None
    if status == 200:
        return 0, length  # Le serveur renvoie tout : on repart de zéro.
    if status != 206 or offset == 0:
        raise ValueError(f'Réponse HTTP {status} inattendue.')
    content_range = response.headers.get('Content-Range', '')
    found = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', content_range.strip())
    if not found:
        raise ValueError(f'Reprise refusée : Content-Range absent ou illisible ({content_range!r}).')
    start, end, total = map(int, found.groups())
    if start != offset or end != total - 1 or length not in (None, total - offset):
        raise ValueError(
            f'Reprise refusée : le serveur propose « {content_range} » alors que {offset} octets sont déjà reçus. '
            f'Relancez plus tard, ou supprimez le fichier .part pour repartir de zéro.'
        )
    return start, total


def open_part(part, start):
    """Ouvre le .part sans suivre de lien symbolique : à la suite si start > 0, sinon un fichier neuf."""
    if start == 0:
        part.unlink(missing_ok=True)
        return create_exclusive(part)
    handle = os.fdopen(os.open(part, os.O_WRONLY | os.O_APPEND | OPEN_FLAGS), 'ab')
    info = os.fstat(handle.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_size != start:
        handle.close()
        raise ValueError(f'{part.name} : fichier de reprise modifié pendant le téléchargement.')
    return handle


def download_resumable(url, dest, kind, expected_sha256=None, timeout=300):
    """Télécharge vers un .part, contrôle taille, en-tête et empreinte, puis remplace dest d’un seul coup.

    dest n’est touché qu’une fois le nouveau fichier validé. Un .part incomplet est gardé pour la reprise,
    un .part invalide est supprimé. Seuls les ZIM reprennent : leur nom est daté, alors qu’un PDF peut changer
    sous la même adresse et mélangerait deux éditions. Retourne (url finale, Last-Modified, sha256).
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    for path in (dest, part):
        if path.is_symlink():
            raise ValueError(f'Lien symbolique refusé : {path}')

    def fetch_once(offset):
        headers = {'User-Agent': USER_AGENT}
        if offset > 0:
            headers['Range'] = f'bytes={offset}-'
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            size, total = promised_size(response, offset)
            if total is None and kind == 'zim':
                raise ValueError(f'{dest.name} : le serveur n’annonce pas la taille du fichier, téléchargement refusé.')
            with open_part(part, size) as handle:
                while chunk := response.read(1 << 20):
                    size += len(chunk)
                    if total is not None and size > total:
                        break
                    handle.write(chunk)
            return size, total, response.url, response.headers.get('Last-Modified', '')

    offset = part.stat().st_size if kind == 'zim' and part.exists() else 0
    try:
        size, total, final_url, last_modified = fetch_once(offset)
    except urllib.error.HTTPError as err:
        if err.code != 416 or offset == 0:
            raise
        size, total, final_url, last_modified = fetch_once(0)

    if total is not None and size < total:
        raise ValueError(
            f'{dest.name} : téléchargement incomplet ({size} octets reçus sur {total}). Relancez la même commande.'
        )
    try:
        if total is not None and size > total:
            raise ValueError(f'{dest.name} : le serveur a envoyé plus que les {total} octets annoncés.')
        verify_magic(part, kind)
        if total is None:
            verify_pdf_end(part)
        digest = sha256_file(part)
        verify_sha256(dest.name, digest, expected_sha256, 'catalogue')
    except ValueError:
        part.unlink(missing_ok=True)
        raise

    part.replace(dest)
    return final_url, last_modified, digest


def verify_pdf_end(path):
    """Sans taille annoncée, la marque de fin %%EOF est le seul signe qu’un PDF est complet."""
    with open(path, 'rb') as handle:
        handle.seek(max(0, os.fstat(handle.fileno()).st_size - 2048))
        if b'%%EOF' not in handle.read():
            raise ValueError(f'{path.name} : PDF incomplet (marque de fin absente). Relancez la même commande.')


def check_existing(path, item, entry):
    """Retourne l’empreinte d’un fichier déjà présent s’il est prouvé intact, sinon lève ValueError."""
    verify_magic(path, item['kind'])
    known = entry if entry.get('filename') == path.name and entry.get('sha256') else None
    if not known and not item.get('sha256'):
        raise ValueError(f'{path.name} : absent du reçu, impossible de vérifier son intégrité.')
    if known and path.stat().st_size != known.get('bytes'):
        raise ValueError(f"{path.name} : taille différente de celle du reçu ({known.get('bytes')} octets attendus).")
    digest = sha256_file(path)
    verify_sha256(path.name, digest, item.get('sha256'), 'catalogue')
    if known:
        verify_sha256(path.name, digest, known['sha256'], 'reçu')
    return digest


def read_receipt(folder):
    path = safe_path(folder, RECEIPT_NAME)
    if not path.exists():
        return {}
    try:
        receipt = json.loads(path.read_text(encoding='utf-8'))
        if all(isinstance(entry, dict) for entry in receipt.get('items', {}).values()):
            return receipt
    except (ValueError, AttributeError):
        pass
    raise ValueError(f'Reçu illisible : {path}. Déplacez-le ailleurs puis relancez `fetch`.')


def write_receipt(folder, receipt):
    write_atomic(safe_path(folder, RECEIPT_NAME), json.dumps(receipt, indent=2, ensure_ascii=False) + '\n')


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
        if item.get('sha256'):
            print(f"    SHA-256 imposé : {item['sha256']}")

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
    out_dir = resolve_root(args.out)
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

    failures = []

    for item in items:
        try:
            entries[item['id']] = _fetch_item(item, out_dir, entries.get(item['id'], {}), args.no_resolve,
                                              index_cache, now_iso)
        except EXPECTED_ERRORS as exc:
            # Un document indisponible ne doit pas priver du reste du kit.
            failures.append(item['id'])
            log(f"ÉCHEC {item['id']} : {describe_error(exc)}")
            continue
        write_receipt(out_dir, {
            'version': 1,
            'profile': args.profile if not args.only else 'custom',
            'updated_at': now_iso,
            'items': entries,
        })

    if failures:
        log(f"INCOMPLET : {len(failures)} élément(s) sur {len(items)} en échec ({', '.join(failures)}). "
            f"Relancez la même commande : les fichiers déjà validés sont conservés.")
        return 1
    total_bytes = sum(entries[it['id']]['bytes'] for it in items)
    log(f"terminé : {len(items)} élément(s), {format_size(total_bytes)} dans {out_dir}")
    log(f"reçu écrit : {out_dir / RECEIPT_NAME}")
    return 0


def _fetch_item(item, out_dir, entry, no_resolve, index_cache, now_iso):
    """Conserve le fichier présent s’il est intact, sinon le télécharge ; retourne son entrée de reçu."""
    if no_resolve:
        url, filename = item['url'], item['filename']
    else:
        url, filename = resolve_latest(item, index_cache=index_cache)
    subdir = item['kind']
    dest = safe_path(out_dir, subdir, filename)

    digest = None
    if dest.exists():
        try:
            digest = check_existing(dest, item, entry)
            log(f"conservé : {dest.name} ({format_size(dest.stat().st_size)})")
            final_url = entry.get('url', url)
            last_modified = entry.get('last_modified', '')
            fetched_at = entry.get('fetched_at', now_iso)
        except ValueError as exc:
            log(f"nouveau téléchargement nécessaire : {exc}")
    if digest is None:
        log(f"téléchargement : {filename} ({format_size(item['bytes'])} estimés)")
        final_url, last_modified, digest = download_resumable(url, dest, item['kind'], item.get('sha256'))
        fetched_at = now_iso

    return {
        'id': item['id'],
        'kind': item['kind'],
        'filename': dest.name,
        'relpath': f'{subdir}/{dest.name}',
        'url': final_url,
        'bytes': dest.stat().st_size,
        'sha256': digest,
        'last_modified': last_modified,
        'fetched_at': fetched_at,
        'title': item['title'],
        'source': item['source'],
        'licence': item['licence'],
    }


def _collect_files(src_dir, kind):
    """Trouve les fichiers .zim ou .pdf dans <src>/<kind>/ (ou à la racine de <src>)."""
    for folder in (safe_path(src_dir, kind), src_dir):
        if folder.is_dir():
            names = sorted(p.name for p in folder.iterdir()
                           if p.suffix.lower() == f'.{kind}' and not p.name.startswith('.')
                           and (p.is_symlink() or p.is_file()))
            if names:
                parts = folder.relative_to(src_dir).parts
                return [safe_path(src_dir, *parts, name) for name in names]
    return []


def _expected_hashes(src_dir):
    """Empreintes connues par nom de fichier : celles du reçu, puis celles imposées par le catalogue."""
    known = {entry['filename']: entry['sha256'] for entry in read_receipt(src_dir).get('items', {}).values()
             if entry.get('filename') and entry.get('sha256')}
    known.update({item['filename']: item['sha256'] for item in CATALOG if item.get('sha256')})
    return known


def _atomic_copy(src, dst, expected_sha256=None):
    """Copie vers un fichier temporaire neuf, contrôle l’empreinte si elle est connue, puis remplace dst."""
    tmp = temp_path(dst)
    digest = hashlib.sha256()
    try:
        with open(src, 'rb') as source, create_exclusive(tmp) as target:
            while chunk := source.read(1 << 20):
                digest.update(chunk)
                target.write(chunk)
        verify_sha256(src.name, digest.hexdigest(), expected_sha256, 'reçu ou du catalogue')
        shutil.copystat(src, tmp)
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)


def _copy_fiches(folder):
    """Copie la fiche familiale ; une version déjà présente et différente (remplie ?) est mise de côté."""
    copied = []
    for src in FICHES_FAMILLE:
        if not src.is_file():
            continue
        dst = safe_path(folder, src.name)
        if dst.exists() and sha256_file(dst) != sha256_file(src):
            stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
            backup = safe_path(folder, f'{src.stem}-sauvegarde-{stamp}{src.suffix}')
            if backup.exists():
                raise ValueError(f'Sauvegarde déjà présente : {backup}. Relancez dans une seconde.')
            dst.rename(backup)
            log(f"Votre ancienne fiche est gardée ici : {backup} "
                f"(recopiez vos informations dans la nouvelle : ses consignes sont à jour)")
        _atomic_copy(src, dst)
        copied.append(src.name)
        log(f"Fiche familiale copiée : {dst}")
    return copied


def cmd_install(args):
    src_dir = resolve_root(args.source)
    target = resolve_root(args.into)
    if not target.is_dir():
        raise SystemExit(f"Dossier LastbookData introuvable : {target}")
    if not safe_path(target, 'library-data', 'catalog.json').is_file():
        raise SystemExit(
            f"{target} n’est pas une bibliothèque Lastbook : library-data/catalog.json est absent. Rien n’a été copié.\n"
            f"Indiquez le vrai dossier LastbookData, par exemple :\n"
            f'  --into "$HOME/Library/Application Support/Lastbook/LastbookData"'
        )
    if not src_dir.is_dir():
        raise SystemExit(f"Dossier source du kit introuvable : {src_dir}. Lancez d'abord `fetch`.")

    zims = _collect_files(src_dir, 'zim')
    pdfs = _collect_files(src_dir, 'pdf')
    if not zims and not pdfs:
        raise SystemExit(f"Aucun fichier .zim ni .pdf trouvé dans {src_dir}.")
    hashes = _expected_hashes(src_dir)

    # Tout est contrôlé avant la première copie : un refus laisse LastbookData intact.
    has_wikimed_maxi = any(p.name.startswith('wikipedia_fr_medicine_maxi_') for p in zims)
    zim_copies = []
    for zpath in zims:
        if has_wikimed_maxi and zpath.name.startswith('wikipedia_fr_medicine_nopic_'):
            log(f"ZIM ignoré sur Mac (version maxi déjà présente) : {zpath.name}")
            continue
        verify_magic(zpath, 'zim')
        dst = safe_path(target, 'library-data', 'collections', zpath.name)
        if dst.exists():
            if not dst.is_file() or sha256_file(dst) != sha256_file(zpath):
                raise ValueError(
                    f"{dst} existe déjà avec un contenu différent. Rien n’a été copié et ce fichier n’a pas été modifié. "
                    f"Déplacez-le ailleurs si vous voulez installer la version du kit, puis relancez."
                )
            log(f"ZIM déjà installé, identique : {zpath.name}")
            continue
        zim_copies.append((zpath, dst))
    pdf_copies = []
    for ppath in pdfs:
        verify_magic(ppath, 'pdf')
        pdf_copies.append((ppath, safe_path(target, 'Survie-FR', ppath.name)))
    receipt_dst = safe_path(target, 'Survie-FR', RECEIPT_NAME)

    survie_dir = safe_path(target, 'Survie-FR')
    safe_path(target, 'library-data', 'collections').mkdir(exist_ok=True)
    survie_dir.mkdir(exist_ok=True)
    for label, copies in (('ZIM', zim_copies), ('PDF', pdf_copies)):
        for src, dst in copies:
            _atomic_copy(src, dst, hashes.get(src.name))
            log(f"{label} installé : {dst}")
    _copy_fiches(survie_dir)

    receipt_path = safe_path(src_dir, RECEIPT_NAME)
    if receipt_path.is_file():
        _atomic_copy(receipt_path, receipt_dst)

    log(
        f"installation terminée : {len(zim_copies)} ZIM ajouté(s) dans library-data/collections/, "
        f"{len(pdf_copies)} PDF dans Survie-FR/ (catalog.json, derived/geo/ et ZIM existants intacts)."
    )
    return 0


def build_iphone_readme(zim_name, pdf_names, fiches):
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
    ]
    if fiches:
        lines.append('   Fiche famille (la version .html s’imprime en 2 pages A4 recto-verso) :')
    for name in [*fiches, *pdf_names]:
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
    src_dir = resolve_root(args.source)
    to_dir = resolve_root(args.to)
    if not src_dir.is_dir():
        raise SystemExit(f"Dossier source du kit introuvable : {src_dir}. Lancez d'abord `fetch --profile iphone`.")

    bundle = to_dir if to_dir.name == 'URGENCE-iPhone' else safe_path(to_dir, 'URGENCE-iPhone')
    zims = _collect_files(src_dir, 'zim')
    pdfs = _collect_files(src_dir, 'pdf')
    hashes = _expected_hashes(src_dir)
    bundle.mkdir(parents=True, exist_ok=True)

    wikimed = _pick_iphone_zim(zims)
    if wikimed is not None:
        verify_magic(wikimed, 'zim')
        dst = safe_path(bundle, wikimed.name)
        _atomic_copy(wikimed, dst, hashes.get(wikimed.name))
        log(f"WikiMed FR copié : {dst}")
    else:
        log("avertissement : aucun fichier WikiMed FR trouvé (lancez `fetch --profile iphone`).")

    for ppath in pdfs:
        verify_magic(ppath, 'pdf')
        dst = safe_path(bundle, ppath.name)
        _atomic_copy(ppath, dst, hashes.get(ppath.name))
        log(f"PDF copié : {dst}")

    fiches = _copy_fiches(bundle)
    readme_text = build_iphone_readme(wikimed.name if wikimed else None, [p.name for p in pdfs], fiches)
    write_atomic(safe_path(bundle, 'LISEZMOI-IPHONE.txt'), readme_text)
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


def describe_error(exc):
    """Message lisible pour une erreur attendue (réseau, disque, fichier refusé)."""
    if isinstance(exc, http.client.HTTPException):
        return f'connexion interrompue ou réponse illisible ({type(exc).__name__}). Relancez la même commande.'
    return str(exc) or type(exc).__name__


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except EXPECTED_ERRORS as exc:
        print(f'Erreur : {describe_error(exc)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
