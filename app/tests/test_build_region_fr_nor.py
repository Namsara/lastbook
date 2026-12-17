"""Offline checks for both Normandie extracts, map installation and the running server."""
import ast
import contextlib
import io
import json
import runpy
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from app.tests import test_map_wording as maps
from app.tests.test_build_region_fr_bn import LO, META, small_sqlite, write_ban
from tools import build_addresses_ban as ban, build_map, build_region_fr_nor as b


class Sources(unittest.TestCase):
    def test_five_departments_and_pinned_editions(self):
        self.assertEqual(b.DEPARTMENTS, ('14', '27', '50', '61', '76'))
        self.assertEqual(b.BOUNDS, (-2.11, 48.02, 1.96, 50.23))
        sources = {s['file']: s for s in b.sources()}
        self.assertEqual(len(sources), 26)
        for name, src in sources.items():
            self.assertTrue(src['url'].startswith('https://'))
            if name.endswith('.7z'):
                self.assertRegex(src['sha256'], '^[a-f0-9]{64}$')
        self.assertIn('RPG_4-0__GPKG_LAMB93_R28_2025-01-01.7z', sources)
        for region in ('basse-normandie', 'haute-normandie'):
            for ext in ('latest-free.gpkg.zip', 'latest.osm.pbf'):
                name = f'{region}-{ext}'
                self.assertEqual(sources[name]['url'], f'https://download.geofabrik.de/europe/france/{region}/{name}')
        for code in b.DEPARTMENTS:
            self.assertIn(f'adresses-{code}.csv.gz', sources)
            self.assertIn(f'roe-{code}.json', sources)
            self.assertIn(f'BDTOPO_3-5_TOUSTHEMES_GPKG_LAMB93_D0{code}_2026-09-15.7z', sources)
            self.assertEqual(sum(f.startswith(f'BDALTIV2_2-0_25M_ASC_LAMB93-IGN69_D0{code}_') for f in sources), 1)
        for tool in ('places', 'water'):
            tree = ast.parse((b.ROOT / 'tools' / f'build_{tool}_bdtopo.py').read_text(encoding='utf-8'))
            names = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                         and getattr(n.targets[0], 'id', '') == 'DEPT_NAME')
            self.assertEqual({code: names[code] for code in b.DEPARTMENTS}, b.DEPARTMENT_NAMES)

    def test_cached_archives_must_still_match_the_pin(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = base / 'source'
        source.mkdir()
        archive = source / 'ign.7z'
        archive.write_bytes(b'edition')
        entry = b.ign('BDALTI', 'ign', b.sha256(archive))
        with patch.multiple(b, SOURCE=source, BUILD_JSON=base / 'build.json', sources=lambda: [entry]):
            b.fetch()
            self.assertTrue(b.read_build()['sources']['ign.7z']['sha256_expected'])
            archive.write_bytes(b'changed')
            with self.assertRaisesRegex(SystemExit, 'SHA-256'):
                b.fetch()
            with self.assertRaisesRegex(SystemExit, 'changed source'):
                b.build()

    def test_expired_redirect_uses_the_pbf_date(self):
        url = b.sources()[1]['url']
        dated = url.replace('-latest-', '-261216-')
        class Response(contextlib.nullcontext):
            def __init__(self, value):
                super().__init__(self)
                self.url = value
        with patch.object(b.urllib.request, 'urlopen', side_effect=[
                HTTPError(url, 404, 'expired', {}, None),
                Response(dated.replace('-free.gpkg.zip', '.osm.pbf')), Response(dated)]) as head:
            self.assertEqual(b.gpkg_url(url), dated)
            self.assertEqual(head.call_args.args[0].full_url, dated)
            self.assertTrue(all(call.args[0].method == 'HEAD' for call in head.call_args_list))

    def test_both_extracts_feed_the_map_coast_heights_and_mask(self):
        archives = {s['file']: Path(s['file']) for s in b.sources() if s['file'].endswith(('.zip', '.7z'))}
        with patch.object(b, 'one', side_effect=lambda folder, pattern: folder / pattern), \
                patch.object(b.pac, 'data_as_of', return_value='2026-12-16'), patch.object(b, 'tool') as run:
            b.layers(Path('geo'), archives)
        calls = {call.args[0]: list(map(str, call.args[1:])) for call in run.call_args_list}
        for name in ('build_map.py', 'build_coast.py', 'build_buildings_bdtopo.py', 'build_crops_rpg.py'):
            for extract in b.EXTRACTS:
                self.assertIn(extract, ' '.join(calls[name]))
        self.assertIn('--box=-2.11,48.02,1.96,50.23', calls['build_addresses_ban.py'])
        self.assertIn('Calvados,Eure,Manche,Orne,Seine-Maritime', calls['build_crops_rpg.py'])
        self.assertEqual(calls['build_coast.py'].count('--also'), 2)
        self.assertIn('--mainland-only', calls['build_coast.py'])
        self.assertEqual(b.SEA_START_VIA.split(';')[0].split(',')[1], b.SEA_BOX.split(',')[3])
        self.assertEqual(b.SEA_END_VIA.split(';')[-1].split(',')[0], b.SEA_BOX.split(',')[0])

    def test_channel_closure_ignores_open_picardie_fragments_and_keeps_islands(self):
        class Handler:
            def apply_file(self, pbf, **kwargs):
                # The two main chains meet in the Seine estuary. As in the real
                # PBF, the short chain to the north stops inside the sea box.
                if pbf == 'basse':
                    self.ways.append(([1, 2, 3, 4], [(0.31, 49.43), (-1.1, 49.35), (-1.7, 49.8), (-1.68, 48.61)]))
                else:
                    self.ways.extend([([5, 6, 1], [(1.56, 50.21), (0.1, 49.5), (0.31, 49.43)]),
                                      ([7, 8], [(1.64, 50.185), (1.61, 50.19)]),
                                      ([9, 10, 11, 9], [(-2.2, 49.1), (-2.1, 49.1), (-2.1, 49.2), (-2.2, 49.1)])])

        dst = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'map.sqlite'
        small_sqlite(dst, build_map.MAP_SCHEMA, [("INSERT INTO feat(id,layer) VALUES(1,'road')", [()])])
        argv = ['coast', 'basse', str(dst), '--also', 'haute', '--mainland-only', '--box=' + b.SEA_BOX,
                '--start-via=' + b.SEA_START_VIA, '--end-via=' + b.SEA_END_VIA]
        with patch.object(sys, 'argv', argv), patch.dict(sys.modules, osmium=types.SimpleNamespace(SimpleHandler=Handler)), \
                contextlib.redirect_stdout(io.StringIO()):
            result = runpy.run_path(str(b.ROOT / 'tools/build_coast.py'))
            result['db'].close()
        with contextlib.closing(sqlite3.connect(dst)) as db:
            ring, = db.execute("SELECT geom FROM feat WHERE layer='ocean'").fetchall()
            self.assertTrue(b.in_ring(ring[0], -0.3, 49.8))
            self.assertFalse(b.in_ring(ring[0], -0.3, 49.18))
            self.assertFalse(b.in_ring(ring[0], 1.1, 49.44))
            self.assertEqual(db.execute("SELECT count(*) FROM feat WHERE layer='island'").fetchone(), (1,))

    def test_two_geopackages_share_a_road_and_a_hospital(self):
        def database():
            return self.enterContext(contextlib.closing(sqlite3.connect(':memory:')))
        a, c, dst = database(), database(), database()
        for db, city, x in [(a, 'Caen', -0.37), (c, 'Rouen', 1.1)]:
            for table in ('water_a', 'natural_a', 'landuse_a', 'protected_areas_a', 'railways', 'roads',
                          'places', 'pois', 'pois_a', 'natural'):
                db.execute(f'CREATE TABLE gis_osm_{table}_free(geom BLOB, fclass, name, ref, population)')
            for name, lon in ((city, x), ('Shared', 0.3)):
                geom = bytes(8) + struct.pack('<BIdd', 1, 1, lon, 49.4)
                for table, kind in [('roads', 'primary'), ('pois', 'hospital')]:
                    db.execute(f'INSERT INTO gis_osm_{table}_free VALUES(?,?,?,NULL,NULL)', (geom, kind, name))
        with contextlib.redirect_stdout(io.StringIO()):
            build_map.build(a, dst, {}, buildings=False, waterways=False, others=[c])
        for table in ('feat', 'poi'):
            self.assertEqual(dst.execute(f'SELECT name FROM {table} ORDER BY name').fetchall(),
                             [('Caen',), ('Rouen',), ('Shared',)])


class InstalledMap(maps.MapHTTP):
    def setUp(self):
        super().setUp()
        self.root = self.server.HERE
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        base = self.work / 'derived/regions/FR-NOR'
        data = base / 'data'
        self.enterContext(patch.multiple(b, DATA=data, BUILD_JSON=base / 'build.json', COUNTS=[]))
        target = self.geo
        self.geo = data / 'derived/geo'
        self.geo.mkdir(parents=True)
        self.layer('national', region=b.TITLE, bounds=','.join(map(str, b.BOUNDS)), source=maps.OSM)
        with contextlib.closing(sqlite3.connect(self.geo / 'national.sqlite')) as db, db:
            db.execute('CREATE TABLE feat(layer,geom)')
            ocean = build_map.pack([[-3, 50.3, 2, 50.3, 2, 49.55, -1.1, 49.55, -1.1, 49.8, -1.75, 49.8, -1.75, 49, -3, 49, -3, 50.3]])
            db.execute("INSERT INTO feat VALUES ('ocean',?)", (ocean,))
        for layer in ('buildings', 'water', 'terrain'):
            self.layer(layer, source=LO)
        self.layer('crops', attribution='IGN/ASP, RPG 2025', source='IGN/ASP Registre parcellaire graphique 2025')
        self.resource('crops', 'orchard', 'Apples', maps.RPG, crop='Apples', crop_acres=24.7, year=2025)
        rows = [(cp, city, 49, 0) for cp, city in b.POSTCODES] + [(city, '', lat, lon) for city, lat, lon in b.PLACES]
        small_sqlite(self.geo / 'places.sqlite', META + '''
            CREATE TABLE place(id INTEGER PRIMARY KEY, name TEXT, detail TEXT, lat REAL, lon REAL);
            CREATE VIRTUAL TABLE place_fts USING fts5(name,detail,content='place',content_rowid='id');''',
            [('INSERT INTO place(name,detail,lat,lon) VALUES (?,?,?,?)', rows),
             ("INSERT INTO place_fts(place_fts) VALUES ('rebuild')", [()])])
        sources = []
        for code in b.DEPARTMENTS:
            rows = []
            for n, street, cp, city, lat, lon in b.ADDRESSES:
                if cp.startswith(code):
                    current, _, old = city.partition(' (')
                    rows.append((n, '', street, cp, code + '001', current, old.rstrip(')'), lon, lat, ''))
            rows.append(('5', '', 'Rue Exemple', code + '100', code + '002', 'Nouvelle', 'Ancienne', 0, 49, ''))
            sources.append(write_ban(self.work, code, rows))
        ban.build(sources, self.geo / b.ADDRESS, b.REGION, b.DEPARTMENTS, b.TITLE, b.BOUNDS)
        b.companions()
        b.write_build({'outputs': b.outputs(data)})
        self.geo = target
        (target / 'old.sqlite').write_bytes(b'old map')
        (self.root / 'map-set.json').write_text('{"name":"CA","files":{}}')
        self.server.LIB.mkdir()
        (self.server.LIB / 'catalog.json').write_bytes(b'[]')
        (self.root / 'pack.json').write_text('{"map":"CA"}')

    def test_install_cli_and_map_http(self):
        self.assertEqual(b.check(), 0)
        tools = self.work / 'tools'
        tools.mkdir()
        for name in ('build_region_fr_bn', 'build_region_fr_pac', 'build_region_fr_nor', 'build_addresses_ban'):
            shutil.copyfile(b.ROOT / 'tools' / (name + '.py'), tools / (name + '.py'))
        subprocess.run([sys.executable, '-I', str(tools / 'build_region_fr_nor.py'), 'install', '--into', str(self.root)],
                       check=True, stdout=subprocess.PIPE)
        backup, = self.root.glob('map-backup-*')
        self.assertEqual((backup / 'derived/geo/old.sqlite').read_bytes(), b'old map')
        self.assertEqual(json.loads((backup / 'map-set.json').read_text())['name'], 'CA')
        self.assertEqual((self.server.LIB / 'catalog.json').read_bytes(), b'[]')
        self.assertEqual((self.root / 'pack.json').read_text(), '{"map":"CA"}')
        receipt = self.server.install.check_map(self.root)
        self.assertEqual((receipt['name'], receipt['country'], receipt['title']), ('FR-NOR', 'FR', b.TITLE))
        self.assertNotIn('derived/geo/' + b.ADDRESS, receipt['files'])
        info = self.get('info')
        self.assertEqual((info['units'], info['meta']['region'], info['bounds']), ('metric', b.TITLE, list(b.BOUNDS)))
        self.assertIn('IGN/ASP', info['credit'])
        self.assertIn('orchard', info['layers'])
        apple, = self.get('near?lat=49&lon=0&cls=orchard')
        self.assertEqual(apple['crop_declaration'], 'IGN/ASP, RPG 2025')
        self.assertIn('10 ha', apple['detail'])
        for n, street, cp, city, lat, lon in b.ADDRESSES:
            with self.subTest(city=city):
                query = urlencode({'q': f'{n} {street} {cp}'})
                with urlopen(self.origin + '/api/places?' + query, timeout=5) as response:
                    first = json.load(response)[0]
                self.assertEqual((first['kind'], first['lat'], first['lon']), ('Street address', lat, lon))
        with contextlib.closing(sqlite3.connect(self.geo / b.ADDRESS)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM addr WHERE city='Nouvelle (Ancienne)'").fetchone(), (5,))

    def test_bad_copy_and_symlinks_leave_old_map_intact(self):
        (b.DATA / 'derived/geo/national.sqlite').write_bytes(b'bad')
        with self.assertRaisesRegex(SystemExit, 'differs'):
            b.install(self.root)
        self.assertEqual((self.geo / 'old.sqlite').read_bytes(), b'old map')
        with self.assertRaises(SystemExit):
            b.install(self.server.LIB)
        other = self.work / 'unsafe'
        other.mkdir()
        (other / 'derived').symlink_to(self.server.LIB, target_is_directory=True)
        with self.assertRaises(SystemExit):
            b.install(other)
        self.assertFalse((self.server.LIB / 'geo').exists())

    def test_failure_to_switch_receipt_rolls_back_both(self):
        replace = Path.replace
        def fail(path, dest):
            if dest == self.root / 'map-set.json' and path.parent.name.startswith('.FR-NOR-'):
                raise OSError('simulated failure')
            return replace(path, dest)
        with patch.object(Path, 'replace', fail), self.assertRaisesRegex(OSError, 'simulated'):
            b.install(self.root)
        self.assertEqual((self.geo / 'old.sqlite').read_bytes(), b'old map')
        self.assertEqual(self.server.install.map_set(self.root)['name'], 'CA')
