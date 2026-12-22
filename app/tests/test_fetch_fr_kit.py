#!/usr/bin/env python3
"""Tests 100 % hors-ligne pour tools/fetch_fr_kit.py.

  python3 -B -m unittest app.tests.test_fetch_fr_kit
"""
import ast
import contextlib
import io
import json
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
    def __init__(self, body, status=200, url='https://example.invalid/file', headers=None):
        self._buf = io.BytesIO(body)
        self.status = status
        self.url = url
        self.headers = headers or {}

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
                    headers={'Last-Modified': 'Thu, 15 Oct 2026 01:59:57 GMT'},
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
        dest = tmp / 'doc.pdf'
        part = tmp / 'doc.pdf.part'
        part.write_bytes(b'stale-longer-part')

        calls = []

        def fake_open(req, timeout=300):
            calls.append(req.get_header('Range'))
            if len(calls) == 1:
                raise HTTPError(req.full_url, 416, 'Range Not Satisfiable', {}, None)
            return _FakeResponse(b'%PDF-1.4\nfresh', status=200, url=req.full_url)

        with patch.object(kit.urllib.request, 'urlopen', side_effect=fake_open):
            kit.download_resumable('https://example.invalid/doc.pdf', dest, 'pdf')
        self.assertEqual(calls, [f'bytes={len(b"stale-longer-part")}-', None])
        self.assertEqual(dest.read_bytes(), b'%PDF-1.4\nfresh')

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


if __name__ == '__main__':
    unittest.main()
