#!/usr/bin/env python3
"""Tests 100 % hors-ligne pour tools/fetch_fr_kit.py.

  python3 -B -m unittest app.tests.test_fetch_fr_kit
"""
import ast
import contextlib
import hashlib
import http.client
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tools'))

import fetch_fr_kit as kit  # noqa: E402

FORBIDDEN_IMPORTS = {'server', 'engine', 'assistant', 'retrieval', 'bridge', 'llm_local'}
STDLIB_NAMES = getattr(sys, 'stdlib_module_names', set())


class _FakeResponse:
    """Réponse HTTP simulée ; annonce la vraie taille du corps sauf si `headers` dit autre chose."""

    def __init__(self, body, status=200, url='https://example.invalid/file', headers=None):
        self._buf = io.BytesIO(body)
        self.status = status
        self.url = url
        self.headers = {'Content-Length': str(len(body)), **(headers or {})}
        self.headers = {key: value for key, value in self.headers.items() if value is not None}

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class IsolationAndCatalogTests(unittest.TestCase):
    def test_no_server_engine_or_third_party_imports(self):
        source = (ROOT / 'tools' / 'fetch_fr_kit.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split('.')[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split('.')[0])
        self.assertTrue(imported.isdisjoint(FORBIDDEN_IMPORTS), f'Imports interdits : {imported & FORBIDDEN_IMPORTS}')
        if STDLIB_NAMES:
            non_stdlib = imported - STDLIB_NAMES
            self.assertEqual(non_stdlib, set(), f'Dépendances hors stdlib : {non_stdlib}')

    def test_catalog_consistency_and_profiles(self):
        ids = [item['id'] for item in kit.CATALOG]
        self.assertEqual(len(ids), len(set(ids)), 'Doublons d’identifiants dans CATALOG')
        for item in kit.CATALOG:
            self.assertIn(item['kind'], ('zim', 'pdf'))
            self.assertTrue(item['url'].startswith('https://'), item['url'])
            self.assertGreater(item['bytes'], 0)
            self.assertTrue(item['title'])
            self.assertTrue(item['description'])
            for prof in item['profiles']:
                self.assertIn(prof, kit.PROFILES)

        essentiel = {it['id'] for it in kit.select_items(profile='essentiel')}
        complet = {it['id'] for it in kit.select_items(profile='complet')}
        iphone = {it['id'] for it in kit.select_items(profile='iphone')}

        self.assertTrue(essentiel.issubset(complet))
        self.assertIn('wikimed-fr-maxi', essentiel)
        self.assertIn('ifixit-fr', essentiel)
        self.assertIn('se-diy', essentiel)
        self.assertIn('se-outdoors', essentiel)
        self.assertIn('se-gardening', essentiel)
        self.assertIn('se-ham', essentiel)
        self.assertIn('pdf-tous-responsables', essentiel)
        self.assertIn('pdf-psc-rtn', essentiel)
        self.assertIn('pdf-asnr-iode', essentiel)
        self.assertIn('pdf-msf-clinique', essentiel)
        self.assertIn('pdf-msf-medicaments', essentiel)

        # Le profil essentiel reste sobre (~5 à 8 Go).
        essentiel_bytes = sum(it['bytes'] for it in kit.select_items(profile='essentiel'))
        self.assertGreater(essentiel_bytes, 5_000_000_000)
        self.assertLess(essentiel_bytes, 8_500_000_000)

        # Le profil complet ajoute les autres Stack Exchange survie.
        for extra in ('se-cooking', 'se-electronics', 'se-mechanics', 'se-medicalsciences', 'se-sustainability'):
            self.assertIn(extra, complet)
            self.assertNotIn(extra, essentiel)

        # Wikipédia Mini est optionnel.
        self.assertNotIn('wikipedia-fr-mini', complet)
        complet_wiki = {it['id'] for it in kit.select_items(profile='complet', with_wikipedia_mini=True)}
        self.assertIn('wikipedia-fr-mini', complet_wiki)

        # Profil iPhone léger avec WikiMed nopic + PDF officiels FR.
        self.assertIn('wikimed-fr-nopic', iphone)
        self.assertNotIn('wikimed-fr-maxi', iphone)
        self.assertIn('pdf-tous-responsables', iphone)
        iphone_bytes = sum(it['bytes'] for it in kit.select_items(profile='iphone'))
        self.assertLess(iphone_bytes, 600_000_000)

    def test_select_only_and_unknown_id(self):
        picked = kit.select_items(only='wikimed-fr-nopic, pdf-asnr-iode')
        self.assertEqual([it['id'] for it in picked], ['wikimed-fr-nopic', 'pdf-asnr-iode'])
        with self.assertRaises(SystemExit):
            kit.select_items(only='inexistant-pack')

    def test_list_cli_text_and_json(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kit.main(['list'])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn('essentiel', out)
        self.assertIn('complet', out)
        self.assertIn('iphone', out)
        self.assertIn('wikimed-fr-maxi', out)

        buf_json = io.StringIO()
        with contextlib.redirect_stdout(buf_json):
            rc_json = kit.main(['list', '--json'])
        self.assertEqual(rc_json, 0)
        payload = json.loads(buf_json.getvalue())
        self.assertEqual(set(payload['profiles'].keys()), set(kit.PROFILES))
        self.assertEqual(len(payload['items']), len(kit.CATALOG))


class IndexResolutionAndMagicTests(unittest.TestCase):
    def test_parse_kiwix_index_picks_latest_edition(self):
        sample_html = """
        <html><body><pre>
        <a href="wikipedia_fr_medicine_maxi_2025-11.zim">old</a>
        <a href="wikipedia_fr_medicine_maxi_2026-10.zim">mid</a>
        <a href="wikipedia_fr_medicine_maxi_2027-02.zim">newest</a>
        <a href="wikipedia_fr_medicine_nopic_2027-03.zim">other-variant</a>
        </pre></body></html>
        """
        item = kit.CATALOG_BY_ID['wikimed-fr-maxi']
        latest = kit.parse_kiwix_index(sample_html, item['pattern'])
        self.assertEqual(latest, 'wikipedia_fr_medicine_maxi_2027-02.zim')

        cache = {}
        with patch.object(kit.urllib.request, 'urlopen', return_value=_FakeResponse(sample_html.encode('utf-8'))):
            url, name = kit.resolve_latest(item, index_cache=cache)
        self.assertEqual(name, 'wikipedia_fr_medicine_maxi_2027-02.zim')
        self.assertEqual(url, kit.KIWIX_WIKIPEDIA + 'wikipedia_fr_medicine_maxi_2027-02.zim')
        self.assertIn(kit.KIWIX_WIKIPEDIA, cache)

    def test_resolve_latest_falls_back_on_network_error(self):
        item = kit.CATALOG_BY_ID['se-outdoors']
        with patch.object(kit.urllib.request, 'urlopen', side_effect=URLError('offline')), \
                contextlib.redirect_stdout(io.StringIO()):
            url, name = kit.resolve_latest(item, index_cache={})
        self.assertEqual(url, item['url'])
        self.assertEqual(name, item['filename'])

    def test_parse_msf_index_finds_french_pdf(self):
        html = (
            '<a href="https://medicalguidelines.msf.org/sites/default/files/2026-09/guideline-170-fr.pdf">'
            'Télécharger PDF</a>'
        )
        item = kit.CATALOG_BY_ID['pdf-msf-clinique']
        with patch.object(kit.urllib.request, 'urlopen', return_value=_FakeResponse(html.encode('utf-8'))):
            url, name = kit.resolve_latest(item, index_cache={})
        self.assertEqual(url, 'https://medicalguidelines.msf.org/sites/default/files/2026-09/guideline-170-fr.pdf')
        self.assertEqual(name, item['filename'])

    def test_verify_magic_accepts_and_rejects(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pdf_ok = tmp / 'ok.pdf'
        pdf_ok.write_bytes(b'%PDF-1.7\nbody')
        zim_ok = tmp / 'ok.zim'
        zim_ok.write_bytes(b'ZIM\x04\x05\x00\x00\x00')
        bad = tmp / 'bad.bin'
        bad.write_bytes(b'<html>404</html>')

        self.assertTrue(kit.verify_magic(pdf_ok, 'pdf'))
        self.assertTrue(kit.verify_magic(zim_ok, 'zim'))
        with self.assertRaises(ValueError):
            kit.verify_magic(bad, 'pdf')
        with self.assertRaises(ValueError):
            kit.verify_magic(bad, 'zim')


class FetchInstallAndIphoneTests(unittest.TestCase):
    def test_resumable_download_and_receipt(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = tmp / 'fr-kit'
        zim_dir = out / 'zim'
        zim_dir.mkdir(parents=True)

        # Simule un téléchargement interrompu (.part avec les 4 premiers octets ZIM\x04).
        zim_item = kit.CATALOG_BY_ID['wikimed-fr-nopic']
        part = zim_dir / (zim_item['filename'] + '.part')
        part.write_bytes(b'ZIM\x04')

        seen_ranges = []

        def fake_urlopen(req, timeout=300):
            rng = req.get_header('Range')
            seen_ranges.append((req.full_url, rng))
            if req.full_url.endswith('.zim'):
                self.assertEqual(rng, 'bytes=4-')
                return _FakeResponse(
                    b'PAYLOAD_ZIM',
                    status=206,
                    url=req.full_url,
                    headers={'Last-Modified': 'Thu, 15 Oct 2026 01:59:57 GMT', 'Content-Range': 'bytes 4-14/15'},
                )
            return _FakeResponse(
                b'%PDF-1.7\nFAKE_IODE',
                status=200,
                url=req.full_url,
                headers={'Last-Modified': 'Wed, 25 Sep 2024 07:52:53 GMT'},
            )

        with patch.object(kit.urllib.request, 'urlopen', side_effect=fake_urlopen), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = kit.main([
                'fetch',
                '--only', 'wikimed-fr-nopic,pdf-asnr-iode',
                '--out', str(out),
                '--no-resolve',
            ])
        self.assertEqual(rc, 0)
        self.assertFalse(part.exists())

        zim_final = out / 'zim' / zim_item['filename']
        pdf_final = out / 'pdf' / kit.CATALOG_BY_ID['pdf-asnr-iode']['filename']
        self.assertEqual(zim_final.read_bytes(), b'ZIM\x04PAYLOAD_ZIM')
        self.assertEqual(pdf_final.read_bytes(), b'%PDF-1.7\nFAKE_IODE')

        receipt = json.loads((out / kit.RECEIPT_NAME).read_text(encoding='utf-8'))
        self.assertIn('wikimed-fr-nopic', receipt['items'])
        self.assertIn('pdf-asnr-iode', receipt['items'])
        self.assertEqual(
            receipt['items']['wikimed-fr-nopic']['sha256'],
            kit.sha256_file(zim_final),
        )
        self.assertEqual(receipt['items']['pdf-asnr-iode']['bytes'], len(b'%PDF-1.7\nFAKE_IODE'))

        # Un second fetch conserve les fichiers déjà valides sans aucun appel réseau.
        with patch.object(kit.urllib.request, 'urlopen', side_effect=AssertionError('réseau inattendu')), \
                contextlib.redirect_stdout(io.StringIO()):
            rc2 = kit.main([
                'fetch',
                '--only', 'wikimed-fr-nopic,pdf-asnr-iode',
                '--out', str(out),
                '--no-resolve',
            ])
        self.assertEqual(rc2, 0)

    def test_download_rejects_corrupt_magic_and_cleans_part(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dest = tmp / 'broken.pdf'
        with patch.object(
            kit.urllib.request,
            'urlopen',
            return_value=_FakeResponse(b'<html>Not a PDF</html>', status=200),
        ):
            with self.assertRaises(ValueError):
                kit.download_resumable('https://example.invalid/broken.pdf', dest, 'pdf')
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_name('broken.pdf.part').exists())

    def test_download_recovers_from_http_416(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dest = tmp / 'doc.zim'
        part = tmp / 'doc.zim.part'
        part.write_bytes(b'stale-longer-part')

        calls = []

        def fake_open(req, timeout=300):
            calls.append(req.get_header('Range'))
            if len(calls) == 1:
                raise HTTPError(req.full_url, 416, 'Range Not Satisfiable', {}, None)
            return _FakeResponse(b'ZIM\x04fresh', status=200, url=req.full_url)

        with patch.object(kit.urllib.request, 'urlopen', side_effect=fake_open):
            kit.download_resumable('https://example.invalid/doc.zim', dest, 'zim')
        self.assertEqual(calls, [f'bytes={len(b"stale-longer-part")}-', None])
        self.assertEqual(dest.read_bytes(), b'ZIM\x04fresh')

    def test_install_preserves_small_zims_catalog_and_geo(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        src = tmp / 'kit-src'
        (src / 'zim').mkdir(parents=True)
        (src / 'pdf').mkdir(parents=True)
        (src / 'zim' / 'wikipedia_fr_medicine_maxi_2026-10.zim').write_bytes(b'ZIM\x04FRMED')
        (src / 'zim' / 'wikipedia_fr_medicine_nopic_2026-10.zim').write_bytes(b'ZIM\x04FRNOPIC')
        (src / 'zim' / 'outdoors.stackexchange.com_en_all_2026-10.zim').write_bytes(b'ZIM\x04OUTDOORS')
        (src / 'pdf' / 'SGDSN_Guide_Tous_responsables.pdf').write_bytes(b'%PDF-1.4\nSGDSN')
        (src / kit.RECEIPT_NAME).write_text('{"version": 1}\n', encoding='utf-8')

        lastbook_data = tmp / 'LastbookData'
        collections = lastbook_data / 'library-data' / 'collections'
        geo = lastbook_data / 'derived' / 'geo'
        collections.mkdir(parents=True)
        geo.mkdir(parents=True)

        existing_mdwiki = collections / 'mdwiki_en_all_maxi_2025-11.zim'
        existing_mdwiki.write_bytes(b'ZIM\x04SMALL_MDWIKI')
        existing_appropedia = collections / 'appropedia_en_all_maxi_2025-11.zim'
        existing_appropedia.write_bytes(b'ZIM\x04SMALL_APPRO')
        catalog_json = lastbook_data / 'library-data' / 'catalog.json'
        catalog_content = '{"library": "small", "keep": true}\n'
        catalog_json.write_text(catalog_content, encoding='utf-8')
        map_sqlite = geo / 'map.sqlite'
        map_sqlite.write_bytes(b'SQLITE_MAP_FR_NOR')

        with contextlib.redirect_stdout(io.StringIO()):
            rc = kit.main(['install', '--into', str(lastbook_data), '--from', str(src)])
        self.assertEqual(rc, 0)

        # Les ZIM existants de Small sont intacts.
        self.assertEqual(existing_mdwiki.read_bytes(), b'ZIM\x04SMALL_MDWIKI')
        self.assertEqual(existing_appropedia.read_bytes(), b'ZIM\x04SMALL_APPRO')
        # Les nouveaux ZIM sont installés (et nopic est ignoré car maxi est déjà présent).
        self.assertEqual((collections / 'wikipedia_fr_medicine_maxi_2026-10.zim').read_bytes(), b'ZIM\x04FRMED')
        self.assertFalse((collections / 'wikipedia_fr_medicine_nopic_2026-10.zim').exists())
        self.assertEqual((collections / 'outdoors.stackexchange.com_en_all_2026-10.zim').read_bytes(), b'ZIM\x04OUTDOORS')
        # catalog.json et derived/geo/ ne sont jamais modifiés.
        self.assertEqual(catalog_json.read_text(encoding='utf-8'), catalog_content)
        self.assertEqual(map_sqlite.read_bytes(), b'SQLITE_MAP_FR_NOR')
        # Survie-FR/ contient les PDF, la fiche familiale et le reçu.
        survie = lastbook_data / 'Survie-FR'
        self.assertEqual((survie / 'SGDSN_Guide_Tous_responsables.pdf').read_bytes(), b'%PDF-1.4\nSGDSN')
        self.assertTrue((survie / 'FICHE-FAMILLE-NORMANDIE.md').is_file())
        self.assertTrue((survie / 'FICHE-FAMILLE-NORMANDIE.html').is_file())
        self.assertTrue((survie / kit.RECEIPT_NAME).is_file())

    def test_export_iphone_creates_clean_bundle(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        src = tmp / 'kit-src'
        (src / 'zim').mkdir(parents=True)
        (src / 'pdf').mkdir(parents=True)
        (src / 'zim' / 'wikipedia_fr_medicine_nopic_2026-10.zim').write_bytes(b'ZIM\x04NOPIC')
        (src / 'zim' / 'wikipedia_fr_medicine_maxi_2026-10.zim').write_bytes(b'ZIM\x04MAXI')
        (src / 'zim' / 'diy.stackexchange.com_en_all_2026-10.zim').write_bytes(b'ZIM\x04DIY')
        (src / 'pdf' / 'SGDSN_Guide_Tous_responsables.pdf').write_bytes(b'%PDF-1.4\nSGDSN')
        (src / 'pdf' / 'ASNR_Fiche_iode_stable_accident_nucleaire.pdf').write_bytes(b'%PDF-1.7\nIODE')

        export_parent = tmp / 'Desktop'
        with contextlib.redirect_stdout(io.StringIO()):
            rc = kit.main(['export-iphone', '--to', str(export_parent), '--from', str(src)])
        self.assertEqual(rc, 0)

        bundle = export_parent / 'URGENCE-iPhone'
        self.assertTrue(bundle.is_dir())
        # Préfère WikiMed nopic, n'embarque pas les gros ZIM Stack Exchange ni maxi.
        self.assertEqual((bundle / 'wikipedia_fr_medicine_nopic_2026-10.zim').read_bytes(), b'ZIM\x04NOPIC')
        self.assertFalse((bundle / 'wikipedia_fr_medicine_maxi_2026-10.zim').exists())
        self.assertFalse((bundle / 'diy.stackexchange.com_en_all_2026-10.zim').exists())
        # PDF officiels, fiche famille et LISEZMOI présents.
        self.assertTrue((bundle / 'SGDSN_Guide_Tous_responsables.pdf').is_file())
        self.assertTrue((bundle / 'ASNR_Fiche_iode_stable_accident_nucleaire.pdf').is_file())
        self.assertTrue((bundle / 'FICHE-FAMILLE-NORMANDIE.md').is_file())
        self.assertTrue((bundle / 'FICHE-FAMILLE-NORMANDIE.html').is_file())
        readme = (bundle / 'LISEZMOI-IPHONE.txt').read_text(encoding='utf-8')
        self.assertIn('Sur mon iPhone', readme)
        self.assertIn('Kiwix', readme)
        self.assertIn('Organic Maps', readme)
        self.assertIn('wikipedia_fr_medicine_nopic_2026-10.zim', readme)

    def test_export_iphone_falls_back_to_maxi_when_nopic_absent(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        src = tmp / 'kit-src'
        (src / 'zim').mkdir(parents=True)
        (src / 'pdf').mkdir(parents=True)
        (src / 'zim' / 'wikipedia_fr_medicine_maxi_2026-10.zim').write_bytes(b'ZIM\x04MAXI')
        (src / 'pdf' / 'SGDSN_Guide_Tous_responsables.pdf').write_bytes(b'%PDF-1.4\nSGDSN')

        bundle = tmp / 'URGENCE-iPhone'
        with contextlib.redirect_stdout(io.StringIO()):
            rc = kit.main(['export-iphone', '--to', str(bundle), '--from', str(src)])
        self.assertEqual(rc, 0)
        self.assertEqual((bundle / 'wikipedia_fr_medicine_maxi_2026-10.zim').read_bytes(), b'ZIM\x04MAXI')
        self.assertTrue((bundle / 'LISEZMOI-IPHONE.txt').is_file())


class _KitCase(unittest.TestCase):
    """Dossier temporaire et lancement de la CLI avec réseau simulé."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.tmp / 'fr-kit'

    def run_cli(self, argv, urlopen=AssertionError('réseau inattendu')):
        """Retourne (code de sortie, tout le texte affiché)."""
        text = io.StringIO()
        options = {'return_value': urlopen} if isinstance(urlopen, _FakeResponse) else {'side_effect': urlopen}
        with patch.object(kit.urllib.request, 'urlopen', **options), \
                contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            code = kit.main([str(arg) for arg in argv])
        return code, text.getvalue()

    def fetch(self, item_id, urlopen=AssertionError('réseau inattendu')):
        return self.run_cli(['fetch', '--only', item_id, '--out', self.out, '--no-resolve'], urlopen)

    def path_of(self, item_id):
        item = kit.CATALOG_BY_ID[item_id]
        return self.out / item['kind'] / item['filename']

    def make_kit(self, **files):
        """Kit source minimal : make_kit(zim={'a.zim': b'...'}, pdf={...})."""
        src = self.tmp / 'kit-src'
        for kind, entries in files.items():
            (src / kind).mkdir(parents=True, exist_ok=True)
            for name, body in entries.items():
                (src / kind / name).write_bytes(body)
        return src

    def make_library(self):
        data = self.tmp / 'LastbookData'
        (data / 'library-data' / 'collections').mkdir(parents=True)
        (data / 'library-data' / 'catalog.json').write_text('{}', encoding='utf-8')
        return data

    def tree(self, folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


class DownloadValidationTests(_KitCase):
    ZIM = 'wikimed-fr-nopic'
    PDF = 'pdf-asnr-iode'
    PINNED = 'pdf-psc-logigrammes'

    def download(self, response, name='doc.zim', kind='zim', **kwargs):
        with patch.object(kit.urllib.request, 'urlopen', return_value=response):
            return kit.download_resumable('https://example.invalid/' + name, self.tmp / name, kind, **kwargs)

    def test_truncated_download_is_refused_and_kept_for_resume(self):
        body = b'ZIM\x04' + b'x' * 5000
        self.assertEqual(len(body), 5004)
        with self.assertRaisesRegex(ValueError, '5004 octets reçus sur 1000000'):
            self.download(_FakeResponse(body, headers={'Content-Length': '1000000'}))
        self.assertFalse((self.tmp / 'doc.zim').exists())
        self.assertEqual((self.tmp / 'doc.zim.part').read_bytes(), body)

    def test_truncated_resume_is_refused(self):
        (self.tmp / 'doc.zim.part').write_bytes(b'ZIM\x04')
        with self.assertRaisesRegex(ValueError, 'incomplet'):
            self.download(_FakeResponse(b'abc', 206, headers={'Content-Range': 'bytes 4-99/100', 'Content-Length': '96'}))
        self.assertFalse((self.tmp / 'doc.zim').exists())
        self.assertEqual((self.tmp / 'doc.zim.part').read_bytes(), b'ZIM\x04abc')

    def test_more_bytes_than_promised_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'plus que'):
            self.download(_FakeResponse(b'ZIM\x04' + b'x' * 50, headers={'Content-Length': '10'}))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_resume_with_unusable_range_is_refused(self):
        part = self.tmp / 'doc.zim.part'
        for content_range, length in (
            ('bytes 3-13/14', '11'),    # commence avant la fin du .part
            ('bytes 5-15/16', '11'),    # laisse un trou
            ('bytes 4-10/15', '7'),     # ne va pas jusqu'au bout
            ('bytes 4-14/15', '9'),     # Content-Length contradictoire
            ('bytes 4-14/*', '11'),     # taille totale inconnue
            (None, '11'),
        ):
            with self.subTest(content_range=content_range, length=length):
                part.write_bytes(b'ZIM\x04')
                headers = {'Content-Range': content_range, 'Content-Length': length}
                with self.assertRaisesRegex(ValueError, 'Reprise refusée'):
                    self.download(_FakeResponse(b'PAYLOAD_ZIM', 206, headers=headers))
                self.assertEqual(part.read_bytes(), b'ZIM\x04')
                self.assertFalse((self.tmp / 'doc.zim').exists())

    def test_server_ignoring_range_restarts_from_zero(self):
        (self.tmp / 'doc.zim.part').write_bytes(b'ZIM\x04old-bytes-longer-than-new')
        self.download(_FakeResponse(b'ZIM\x04new'))
        self.assertEqual((self.tmp / 'doc.zim').read_bytes(), b'ZIM\x04new')

    def test_pdf_never_resumes_a_possibly_older_edition(self):
        (self.tmp / 'doc.pdf.part').write_bytes(b'%PDF-old')
        with patch.object(kit.urllib.request, 'urlopen', return_value=_FakeResponse(b'%PDF-new')) as opened:
            kit.download_resumable('https://example.invalid/doc.pdf', self.tmp / 'doc.pdf', 'pdf')
        self.assertIsNone(opened.call_args.args[0].get_header('Range'))
        self.assertEqual((self.tmp / 'doc.pdf').read_bytes(), b'%PDF-new')

    def test_without_announced_size(self):
        unknown = {'Content-Length': None}
        with self.assertRaisesRegex(ValueError, 'taille'):
            self.download(_FakeResponse(b'ZIM\x04abc', headers=unknown))
        with self.assertRaisesRegex(ValueError, 'PDF incomplet'):
            self.download(_FakeResponse(b'%PDF-1.7 cut', headers=unknown), 'doc.pdf', 'pdf')
        self.download(_FakeResponse(b'%PDF-1.7 body\n%%EOF\n', headers=unknown), 'doc.pdf', 'pdf')
        self.assertTrue((self.tmp / 'doc.pdf').is_file())

    def test_pinned_sha256_is_enforced(self):
        body = b'%PDF-1.7 official'
        digest = hashlib.sha256(body).hexdigest()
        self.download(_FakeResponse(body), 'doc.pdf', 'pdf', expected_sha256=digest)
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.download(_FakeResponse(b'%PDF-1.7 tampered'), 'doc.pdf', 'pdf', expected_sha256=digest)
        self.assertEqual(self.tree(self.tmp), {'doc.pdf': body})

        for item_id in ('pdf-psc-rtn', 'pdf-psc-logigrammes'):
            item = kit.CATALOG_BY_ID[item_id]
            self.assertRegex(item['sha256'], r'^[0-9a-f]{64}$')
            self.assertIn('miroir non officiel', item['source'])
        # Le catalogue réel impose bien son empreinte dans `fetch`.
        code, text = self.fetch(self.PINNED, _FakeResponse(b'%PDF-1.7 tampered'))
        self.assertEqual(code, 1)
        self.assertIn('SHA-256', text)
        self.assertFalse(self.path_of(self.PINNED).exists())

    def test_corrupt_file_is_detected_from_receipt_and_replaced(self):
        good = b'ZIM\x04GOOD-CONTENT'
        self.assertEqual(self.fetch(self.ZIM, _FakeResponse(good))[0], 0)
        dest = self.path_of(self.ZIM)
        for damaged in (b'ZIM\x04GOOD-C0NTENT', b'ZIM\x04GOOD'):    # même taille, puis tronqué
            with self.subTest(damaged=damaged):
                dest.write_bytes(damaged)
                code, text = self.fetch(self.ZIM, _FakeResponse(good))
                self.assertEqual(code, 0)
                self.assertNotIn('conservé', text)
                self.assertEqual(dest.read_bytes(), good)
        self.assertIn('conservé', self.fetch(self.ZIM)[1])

    def test_file_absent_from_receipt_is_not_trusted(self):
        dest = self.path_of(self.ZIM)
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b'ZIM\x04UNKNOWN')
        code, text = self.fetch(self.ZIM, _FakeResponse(b'ZIM\x04GOOD'))
        self.assertEqual(code, 0)
        self.assertIn('absent du reçu', text)
        self.assertEqual(dest.read_bytes(), b'ZIM\x04GOOD')

    def test_existing_file_and_receipt_survive_failures(self):
        self.assertEqual(self.fetch(self.PDF, _FakeResponse(b'%PDF-1.7 first'))[0], 0)
        receipt = self.out / kit.RECEIPT_NAME
        saved = json.loads(receipt.read_text(encoding='utf-8'))
        saved['items'][self.PDF]['sha256'] = '0' * 64    # force un nouveau téléchargement
        receipt.write_text(json.dumps(saved), encoding='utf-8')
        before = self.tree(self.out)
        for failure in (URLError('hors ligne'), http.client.IncompleteRead(b'%PDF-'), TimeoutError('trop long'),
                        _FakeResponse(b'%PDF-', headers={'Content-Length': '99'}), _FakeResponse(b'<html>')):
            with self.subTest(failure=failure):
                code, text = self.fetch(self.PDF, failure)
                self.assertEqual(code, 1)
                self.assertIn('INCOMPLET', text)
                after = self.tree(self.out)
                after.pop(f"pdf/{self.path_of(self.PDF).name}.part", None)
                self.assertEqual(after, before)

    def test_one_failure_does_not_block_the_other_items(self):
        def urlopen(req, timeout=300):
            if 'asnr' in req.full_url:
                raise http.client.IncompleteRead(b'')
            return _FakeResponse(b'%PDF-1.7 ppi')

        code, text = self.fetch('pdf-asnr-iode,pdf-ppi-rouen', urlopen)
        self.assertEqual(code, 1)
        self.assertIn('ÉCHEC pdf-asnr-iode', text)
        self.assertTrue(self.path_of('pdf-ppi-rouen').is_file())

    def test_index_falls_back_on_http_exception(self):
        item = kit.CATALOG_BY_ID[self.ZIM]
        with patch.object(kit.urllib.request, 'urlopen', side_effect=http.client.IncompleteRead(b'')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(kit.resolve_latest(item, {}), (item['url'], item['filename']))

    def test_unreadable_receipt_is_a_clean_error(self):
        self.out.mkdir()
        for content in ('{oops', '[]', '{"items": {"a": 1}}'):
            (self.out / kit.RECEIPT_NAME).write_text(content, encoding='utf-8')
            code, text = self.fetch(self.ZIM)
            self.assertEqual(code, 1)
            self.assertIn('Erreur : Reçu illisible', text)


class SymlinkTests(_KitCase):
    """Aucune commande ne lit ni n’écrit à travers un lien symbolique placé dans ses dossiers."""

    ZIM = 'wikimed-fr-nopic'

    def setUp(self):
        super().setUp()
        self.outside = self.tmp / 'outside'
        self.outside.mkdir()
        self.victim = self.outside / 'victim'
        self.victim.write_bytes(b'ZIM\x04DO NOT TOUCH')

    def assert_refused(self, argv, urlopen=AssertionError('réseau inattendu')):
        code, text = self.run_cli(argv, urlopen)
        self.assertEqual(code, 1, text)
        self.assertRegex(text, '(?i)lien symbolique')
        self.assertEqual(self.tree(self.outside), {'victim': b'ZIM\x04DO NOT TOUCH'})

    def test_fetch_refuses_symlinks(self):
        dest = self.path_of(self.ZIM)
        argv = ['fetch', '--only', self.ZIM, '--out', self.out, '--no-resolve']
        for link, target in (
            (dest, self.victim),
            (dest.with_name(dest.name + '.part'), self.victim),
            (self.out / 'zim', self.outside),
            (self.out / kit.RECEIPT_NAME, self.victim),
            (self.out, self.outside),
        ):
            with self.subTest(link=link.name):
                link.parent.mkdir(parents=True, exist_ok=True)
                if link.is_dir():
                    link.rmdir()
                link.symlink_to(target)
                self.assert_refused(argv, _FakeResponse(b'ZIM\x04NEW'))
                link.unlink()
                for leftover in (self.out / 'zim', self.out):
                    if leftover.is_dir() and not any(leftover.iterdir()):
                        leftover.rmdir()

    def test_part_swapped_for_a_symlink_is_not_followed(self):
        part = self.tmp / 'doc.zim.part'
        part.symlink_to(self.victim)
        with self.assertRaises(OSError):
            kit.open_part(part, self.victim.stat().st_size)
        with self.assertRaises(FileExistsError):
            kit.create_exclusive(part)
        self.assertEqual(self.victim.read_bytes(), b'ZIM\x04DO NOT TOUCH')

    def test_install_refuses_symlinks(self):
        src = self.make_kit(zim={'a.zim': b'ZIM\x04A'}, pdf={'a.pdf': b'%PDF-A'})
        data = self.make_library()
        argv = ['install', '--into', data, '--from', src]
        for link, target in (
            (src / 'zim' / 'b.zim', self.victim),
            (data / 'library-data' / 'collections' / 'a.zim', self.victim),
            (data / 'Survie-FR', self.outside),
        ):
            with self.subTest(link=link.name):
                link.symlink_to(target)
                self.assert_refused(argv)
                self.assertFalse((data / 'library-data' / 'collections' / 'a.zim').is_file() and not link.is_symlink())
                link.unlink()
        (data / 'library-data' / 'collections').rmdir()
        (data / 'library-data' / 'collections').symlink_to(self.outside)
        self.assert_refused(argv)

    def test_export_refuses_symlinks(self):
        src = self.make_kit(pdf={'a.pdf': b'%PDF-A'})
        desktop = self.tmp / 'Desktop'
        desktop.mkdir()
        bundle = desktop / 'URGENCE-iPhone'
        bundle.symlink_to(self.outside)
        self.assert_refused(['export-iphone', '--to', desktop, '--from', src])
        self.assert_refused(['export-iphone', '--to', bundle, '--from', src])
        bundle.unlink()
        bundle.mkdir()
        (bundle / 'a.pdf').symlink_to(self.victim)
        self.assert_refused(['export-iphone', '--to', desktop, '--from', src])

    def test_names_leaving_the_root_are_refused(self):
        for name in ('..', '../x.zim', '/etc/passwd', 'a\\b.zim', ''):
            with self.subTest(name=name), self.assertRaises(ValueError):
                kit.safe_path(self.tmp, 'zim', name)


class InstallSafetyTests(_KitCase):
    def test_install_requires_a_real_library(self):
        src = self.make_kit(zim={'a.zim': b'ZIM\x04A'})
        wrong = self.tmp / 'Lastbook'
        wrong.mkdir()
        with self.assertRaises(SystemExit) as refused:
            self.run_cli(['install', '--into', wrong, '--from', src])
        self.assertIn('library-data/catalog.json', str(refused.exception))
        self.assertIn('LastbookData', str(refused.exception))
        self.assertEqual(list(wrong.iterdir()), [])

    def test_same_name_zim_identical_is_skipped_different_is_refused(self):
        src = self.make_kit(zim={'a.zim': b'ZIM\x04NEW', 'z.zim': b'ZIM\x04SAME'}, pdf={'a.pdf': b'%PDF-A'})
        data = self.make_library()
        collections = data / 'library-data' / 'collections'
        same = collections / 'z.zim'
        same.write_bytes(b'ZIM\x04SAME')
        os.utime(same, (1, 1))
        code, text = self.run_cli(['install', '--into', data, '--from', src])
        self.assertEqual(code, 0)
        self.assertIn('identique : z.zim', text)
        self.assertEqual(same.stat().st_mtime, 1)

        same.write_bytes(b'ZIM\x04MINE')
        (collections / 'a.zim').unlink()
        before = self.tree(data)
        code, text = self.run_cli(['install', '--into', data, '--from', src])
        self.assertEqual(code, 1)
        self.assertIn('contenu différent', text)
        self.assertEqual(self.tree(data), before)    # rien de copié, même pas a.zim

    def test_source_damaged_since_fetch_is_not_copied(self):
        src = self.make_kit(zim={'a.zim': b'ZIM\x04DAMAGED'})
        receipt = {'items': {'a': {'filename': 'a.zim', 'sha256': hashlib.sha256(b'ZIM\x04GOOD').hexdigest()}}}
        (src / kit.RECEIPT_NAME).write_text(json.dumps(receipt), encoding='utf-8')
        data = self.make_library()
        code, text = self.run_cli(['install', '--into', data, '--from', src])
        self.assertEqual(code, 1)
        self.assertIn('SHA-256', text)
        self.assertEqual(list((data / 'library-data' / 'collections').iterdir()), [])

    def test_filled_family_sheet_is_kept_aside(self):
        src = self.make_kit(pdf={'a.pdf': b'%PDF-A'})
        data = self.make_library()
        argv = ['install', '--into', data, '--from', src]
        self.assertEqual(self.run_cli(argv)[0], 0)
        self.assertEqual(self.run_cli(argv)[0], 0)
        survie = data / 'Survie-FR'
        self.assertEqual(list(survie.glob('*-sauvegarde-*')), [])
        (survie / 'FICHE-FAMILLE-NORMANDIE.md').write_text('Mamie : 02 00 00 00 00', encoding='utf-8')
        self.assertEqual(self.run_cli(argv)[0], 0)
        [backup] = survie.glob('*-sauvegarde-*')
        self.assertEqual(backup.read_text(encoding='utf-8'), 'Mamie : 02 00 00 00 00')
        self.assertEqual((survie / 'FICHE-FAMILLE-NORMANDIE.md').read_bytes(), kit.FICHES_FAMILLE[1].read_bytes())


if __name__ == '__main__':
    unittest.main()
