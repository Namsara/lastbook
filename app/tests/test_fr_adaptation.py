"""French desktop, with temporary guides and tiny local map and library fixtures."""
import importlib.util
import io
import json
import shutil
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from app.tests import test_map_wording, test_setup
from engine import encyclopedias

ROOT = Path(__file__).resolve().parents[2]


class FrenchAPI(test_map_wording.MapHTTP):
    def api(self, path, **headers):
        with urlopen(Request(self.origin + '/api/' + path, headers=headers), timeout=5) as response:
            return json.load(response)

    def test_chat_uses_the_active_guide_and_french_safety_rules(self):
        assistant = self.server.assistant
        self.server.LIB.mkdir()
        (self.server.LIB / 'catalog.json').write_text('[]')
        self.enterContext(patch.object(self.server, '_cat', {'mtime': 0}))
        self.enterContext(patch.multiple(assistant, S=self.server, LOCAL=None, _status={'at': 0}))
        for lang, chosen in [('fr', False), ('fr', True), ('en', False)]:
            with self.subTest(lang=lang, text_only=chosen), patch.object(assistant, 'CHOSEN', chosen):
                reply = io.BytesIO(b'data: {"choices":[{"delta":{"content":"OK"}}]}\n')
                models = io.BytesIO(json.dumps({'data': [{'id': assistant.MODEL}]}).encode())
                body = dict(lang=lang, about='topic:hurt', messages=[dict(role='user', content='?')])
                req = Request(self.origin + '/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
                assistant._status['at'] = 0
                with patch.object(assistant, 'model_open', side_effect=[models, reply]) as model, urlopen(req, timeout=5) as response:
                    self.assertIn(b'"done"', response.read())
                messages = json.loads(model.call_args.args[0].data)['messages']
                prompt, guide = (m['content'] for m in messages[:2])
                if lang == 'fr':
                    self.assertIn("Quelqu'un est blessé ou malade", guide)
                    for rule in ('français simple', 'Javel', '911', '15/18/112', '3 min', 'pastilles',
                                 'iode uniquement sur ordre du préfet', '230 V / 50 Hz'):
                        self.assertIn(rule, prompt)
                else:
                    self.assertNotIn('Javel', prompt)
                    self.assertIn(json.loads((ROOT / 'content/topics/hurt.json').read_bytes())['title'], guide)

    def test_trust_labels_follow_language_without_changing_ranking(self):
        manual = dict(id='clinical-fe3d008bfe1dd1a2', path='manual.pdf', title='Manual', kind='pdf', publisher='CDC')
        self.server.LIB.mkdir()
        (self.server.LIB / 'catalog.json').write_text(json.dumps([manual]))
        self.enterContext(patch.object(self.server, '_cat', {'mtime': 0}))
        self.assertEqual(self.server.trust(manual), ('Government guidance', 1.4))
        for lang, label in [('fr', 'Recommandations gouvernementales'), ('en', 'Government guidance')]:
            self.assertEqual(self.server.trust(manual, lang=lang), (label, 1.4))
            self.assertEqual(self.api('doc/' + manual['id'] + '?lang=' + lang)['trust'], label)
            guides = self.api('topics?lang=' + lang)
            sources = [item['src'] for t in guides for c in t['choices'] for item in c.get('read', []) if 'src' in item]
            self.assertIn(label, [s['trust'] for s in sources])

    def test_emergency(self):
        for suffix in ('', '?country=FR'):
            info = self.api('emergency' + suffix)
            self.assertEqual(info['code'], 'FR')
            self.assertEqual([s['number'] for s in info['services'][:6]], ['112', '15', '18', '17', '114', '196'])
        for country in ('', 'fr', 'FR%0A', '..%2Fgaps', 'FR&country=US', 'FRA'):
            with self.subTest(country=country), self.assertRaises(HTTPError) as error:
                self.api('emergency?country=' + country)
            self.assertEqual(error.exception.code, 400)

    def test_guides_and_gaps_follow_language_and_fallback_together(self):
        root = self.geo.parent.parent
        self.enterContext(patch.object(self.server, 'APP', root))
        content = root / 'content'
        for suffix, title in [('', 'Water'), ('-fr', 'Eau')]:
            folder = content / ('topics' + suffix)
            folder.mkdir(parents=True)
            (folder / 'water.json').write_text(json.dumps(dict(id='water', title=title)))
            (content / ('gaps' + suffix + '.json')).write_text(json.dumps({'water': {'title': title}}))
            self.assertEqual(self.api('topics?lang=fr')[0]['title'], title)
            self.assertEqual(self.api('gaps?lang=fr')['water']['title'], title)
        self.assertEqual(self.api('topics?lang=en')[0]['gaps']['title'], 'Water')
        self.assertEqual(self.api('topics', **{'Accept-Language': 'fr-FR,fr;q=0.9'})[0]['title'], 'Eau')

    def test_springs_from_both_sources_and_well(self):
        self.layer('national', region='Normandie')
        self.resource('water', 'spring', 'Source IGN', 'IGN')
        with closing(sqlite3.connect(self.geo / 'national.sqlite')) as db, db:
            db.executescript("""INSERT INTO poi VALUES('spring','Source OSM',0.001,49);
                              INSERT INTO poi VALUES('water_well','Puits',0.002,49);""")
        kinds = 'spring,water_well'
        box = 'west=-0.01&east=0.01&south=48.99&north=49.01&lat=49&lon=0&kinds=' + kinds
        for items in (self.get('near?lat=49&lon=0&cls=' + kinds),
                      self.get('members?' + box)['items'], self.get('pins?zoom=17&' + box)['points']):
            self.assertCountEqual([p['name'] for p in items], ['Source IGN', 'Source OSM', 'Puits'])
        self.assertEqual(self.get('near?lat=49&lon=0&cls=spring&limit=1')[0]['name'], 'Source IGN')

    @unittest.skipUnless(importlib.util.find_spec('osmium'), 'optional map builder dependency')
    def test_osm_nodes(self):
        from tools import build_map
        self.layer('national', region='Normandie')
        nodes = self.geo / 'water.osm'
        nodes.write_text("""<osm version="0.6">
          <node id="1" lat="49" lon="0"><tag k="man_made" v="water_well"/></node>
          <node id="2" lat="49" lon="0.01"><tag k="pump" v="manual"/></node>
          <node id="3" lat="49" lon="0.02"><tag k="amenity" v="drinking_water"/></node>
          <node id="4" lat="49" lon="0.03"><tag k="amenity" v="drinking_water"/><tag k="drinking_water" v="no"/></node>
        </osm>""")
        with closing(sqlite3.connect(self.geo / 'national.sqlite')) as db, db:
            db.execute("INSERT INTO poi VALUES('drinking_water','',0.02,49)")
            db.execute("INSERT INTO poi VALUES('drinking_water','',0.03,49)")
            build_map.add_water_nodes(db, [nodes, nodes])
        items = self.get('near?lat=49&lon=0&cls=water_well,drinking_water')
        self.assertEqual([p['cls'] for p in items], ['water_well', 'water_well', 'drinking_water'])

    @unittest.skipUnless(importlib.util.find_spec('libzim'), 'optional ZIM writer')
    def test_drop_in_archives_are_searchable_without_a_catalog_entry(self):
        from app.tests.test_libq import write_zim
        lib = self.server.LIB
        names = ['ifixit_fr_all.zim', 'wikipedia_fr_medicine.zim', 'diy.stackexchange.com_en.zim']
        (lib / 'collections').mkdir(parents=True)
        for name in names:
            write_zim(lib / 'collections' / name)
        with patch.object(self.server.library, 'ROOT', lib):
            hits = self.api('collection-search?q=rainwater')
        self.assertCountEqual([row['collection'] for row in hits], [Path(n).stem for n in names])

    def test_collection_labels(self):
        names = {
            'wikipedia_fr_medicine_maxi': 'WikiMed FR — encyclopédie médicale',
            'wikipedia_fr_all_nopic': 'Wikipédia FR',
            'ifixit_fr_all': 'iFixit FR — guides de réparation',
            'diy.stackexchange.com_en_all': 'Stack Exchange — Bricolage (DIY)',
            'outdoors.stackexchange.com': 'Stack Exchange — Plein air & survie',
            'gardening.stackexchange.com': 'Stack Exchange — Potager & jardinage',
            'cooking.stackexchange.com': 'Stack Exchange — Cuisine & conservation',
            'electronics.stackexchange.com': 'Stack Exchange — Électronique & énergie',
            'mechanics.stackexchange.com': 'Stack Exchange — Mécanique auto',
            'ham.stackexchange.com': 'Stack Exchange — Radioamateur',
            'medicalsciences.stackexchange.com': 'Stack Exchange — Sciences médicales',
            'sustainability.stackexchange.com': 'Stack Exchange — Autonomie & sobriété',
            'woodworking.stackexchange.com': 'Stack Exchange — Woodworking',
        }
        lib = self.server.LIB
        (lib / 'collections').mkdir(parents=True)
        for stem in names:
            (lib / 'collections' / (stem + '_2026-01.zim')).touch()
        self.assertCountEqual(encyclopedias.list_files(lib), [s + '_2026-01.zim' for s in names])
        for stem, label in names.items():
            self.assertEqual(encyclopedias.publisher(stem + '_2026-01.zim', 'fr'), label)
        self.assertIn('repair', encyclopedias.publisher('ifixit_fr_all.zim'))
        self.assertIn('Outdoors', encyclopedias.publisher('outdoors.stackexchange.com_en.zim'))


class CopyAddress(test_setup.Base):
    def test_copy_includes_ban(self):
        lib = test_setup.Manage.installed_library(self)
        rel = 'derived/geo/addresses/FR-NOR.sqlite'
        (lib / rel).parent.mkdir(parents=True)
        with closing(sqlite3.connect(lib / rel)) as db:
            db.execute('CREATE TABLE addr(num,street,city,state,zip,lat,lon,norm)')
        (lib / rel).with_suffix('.json').write_text('{}')
        drive = test_setup.Manage.drive(self)
        setup = self.setup('manage', current=lib)
        setup.start(copy_to=str(drive))
        self.assertEqual(self.wait(setup)['state'], 'done')
        index = drive / 'LastbookData' / rel
        self.assertEqual(index.read_bytes(), (lib / rel).read_bytes())
        self.assertFalse(index.with_suffix('.json').exists())


class Search(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_short_numbers_require_the_french_emergency_choice(self):
        script = """require('./web/words.js');
            const fr = require('./content/topics-fr/hurt.json'), en = require('./content/topics/hurt.json');
            const rank = (q, t) => SearchWords.rankTopics(q, [t], new Set()).map(r => r.c?.id);
            console.log(JSON.stringify(['15', '17', '18'].map(q => [
              rank(' ' + q + ' ', fr), rank(q, en), rank(q + ' ans', fr)
            ])));"""
        results = json.loads(subprocess.check_output(['node', '-e', script], cwd=ROOT, text=True))
        for french, english, age in results:
            self.assertEqual(french, ['numeros-urgence'])
            self.assertEqual(english, [])
            self.assertNotIn('numeros-urgence', age)

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_french_filler_and_english_son(self):
        from app.tests.test_topic_search import QSTOP
        script = """require('./web/words.js');
            console.log(JSON.stringify(SearchWords.queryWords(
              'Comment faire pour avoir de l’eau très propre dans les puits my son car',
              new Set(JSON.parse(process.argv[1])))));"""
        words = subprocess.check_output(['node', '-e', script, json.dumps(QSTOP)], cwd=ROOT, text=True)
        self.assertEqual(json.loads(words), ['eau', 'propre', 'puits', 'son', 'car'])
