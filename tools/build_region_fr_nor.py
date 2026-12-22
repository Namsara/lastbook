#!/usr/bin/env python3
"""Build a local Normandie map and French address index. See docs/MAP-FR-NOR.md.

Only fetch uses the network. All work stays under derived/regions/FR-NOR until
install --into PATH replaces the active map, keeping the previous one as a backup.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from array import array
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_region_fr_bn as bn  # noqa: E402
import build_region_fr_pac as pac  # noqa: E402
from build_addresses_ban import FR_NORM, normalize_fr  # noqa: E402
from build_region_fr_pac import ODBL, LO, GEOFABRIK, BAN, ROE, ROE_FILTER, ign, log, one, sha256, tool  # noqa: E402

REGION = INDEX = 'FR-NOR'
TITLE = 'Normandie (Calvados, Eure, Manche, Orne, Seine-Maritime)'
DEPARTMENTS = ('14', '27', '50', '61', '76')
DEPARTMENT_NAMES = dict(zip(DEPARTMENTS, ('Calvados', 'Eure', 'Manche', 'Orne', 'Seine-Maritime')))
BOUNDS = (-2.11, 48.02, 1.96, 50.23)
EXTRACTS = ('basse-normandie', 'haute-normandie')
# OSM runs east to west here, land on the left. Enter from the north off Le Tréport,
# exit to the west beyond the Channel Islands, then follow the box clockwise.
SEA_BOX = '-3.4,48.0,1.96,50.3'
# The Haute-Normandie PBF also contains disconnected Picardie coastline fragments
# north of 50.18. They stop inside the box. Only close the continuous mainland.
SEA_START_VIA = '1.5,50.3;1.52,50.23'
SEA_END_VIA = bn.SEA_END_VIA

BASE = ROOT / 'derived' / 'regions' / REGION
SOURCE = BASE / 'source'
UNPACKED = BASE / 'unpacked'
DATA = BASE / 'data'
DEMO = BASE / 'demo'
BUILD_JSON = BASE / 'build.json'
ADDRESS = f'addresses/{INDEX}.sqlite'
LAYERS = ('national.sqlite', 'map.sqlite', 'places.sqlite', 'water.sqlite', 'terrain.sqlite', 'buildings.sqlite',
          'crops.sqlite', ADDRESS)
FILES = tuple('derived/geo/' + name for name in (*LAYERS, 'national-status.json', 'socal-cells.json')) + ('map-set.json',)


def sources():
    out = []
    for region in (*EXTRACTS, 'guernsey-jersey'):
        prefix = 'france/' if region in EXTRACTS else ''
        for suffix in (('latest.osm.pbf', 'latest-free.gpkg.zip') if prefix else ('latest.osm.pbf',)):
            name = f'{region}-{suffix}'
            out.append({'file': name, 'url': f'{GEOFABRIK}/{prefix}{region}/{name}',
                        'licence': ODBL, 'attribution': '© OpenStreetMap contributors'})
    # The trial's seven dated IGN archives include RPG for the entire region (R28).
    out.extend(s for s in bn.sources() if s['file'].endswith('.7z'))
    out.extend([
        ign('BDTOPO', 'BDTOPO_3-5_TOUSTHEMES_GPKG_LAMB93_D027_2026-09-15',
            '16ec6e13f90b0d54501c561382fc06a4e2348282e79aada90569842d0e9ad6c6'),
        ign('BDTOPO', 'BDTOPO_3-5_TOUSTHEMES_GPKG_LAMB93_D076_2026-09-15',
            '874a531f523d988563129906dfeff82b24aff31ffea44325876482be7ff4e570'),
        ign('BDALTI', 'BDALTIV2_2-0_25M_ASC_LAMB93-IGN69_D027_2022-12-21',
            'a56c76a2b868c8d08788504624404ec8b532d4d4ee0d36e02ff6f95eea63ed87'),
        ign('BDALTI', 'BDALTIV2_2-0_25M_ASC_LAMB93-IGN69_D076_2020-10-20',
            '5059a8fa6d2ded6ed7cb01d119c75a7da3c59f0744c65f7f566d6f29b21a9114'),
    ])
    for code in DEPARTMENTS:
        name = f'adresses-{code}.csv.gz'
        out.append({'file': name, 'url': f'{BAN}/{name}', 'licence': LO, 'attribution': 'Base Adresse Nationale'})
        query = urllib.parse.urlencode({
            'SERVICE': 'WFS', 'VERSION': '2.0.0', 'REQUEST': 'GetFeature', 'typename': 'ObstEcoul_FXX',
            'SRSNAME': 'EPSG:4326', 'OUTPUTFORMAT': 'GEOJSON', 'FILTER': ROE_FILTER.format(code)})
        out.append({'file': f'roe-{code}.json', 'url': f'{ROE}?{query}', 'licence': LO, 'attribution': 'Sandre, OFB'})
    return out


def gpkg_url(url):
    """Some Geofabrik caches redirect latest-free to an expired weekly file.
    Try the daily edition named by the corresponding PBF redirect in that case."""
    def head(candidate):
        req = urllib.request.Request(candidate, method='HEAD', headers={'User-Agent': 'lastbook-region-builder'})
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.url

    try:
        head(url)
        return url
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        pbf = head(url.replace('-free.gpkg.zip', '.osm.pbf'))
        edition = re.search(r'-(\d{6})\.osm\.pbf$', pbf)
        if not edition:
            raise
        dated = url.replace('-latest-', f'-{edition[1]}-')
        head(dated)
        log('using', dated)
        return dated


def read_build():
    return json.loads(BUILD_JSON.read_text(encoding='utf-8')) if BUILD_JSON.exists() else {}


def write_build(receipt):
    temporary = BUILD_JSON.with_suffix('.tmp')
    temporary.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    temporary.replace(BUILD_JSON)


def fetch():
    SOURCE.mkdir(parents=True, exist_ok=True)
    receipt = read_build()
    entries = receipt.setdefault('sources', {})
    for source in sources():
        name, url = source['file'], source['url']
        path = SOURCE / name
        entry = entries.get(name, {})
        if not path.exists():
            if name.endswith('.gpkg.zip'):
                url = gpkg_url(url)
            log('fetching', name)
            entry = {'modified': pac.download(url, path), 'fetched': datetime.date.today().isoformat(), 'url': url}
        found = sha256(path)
        if source.get('sha256', found) != found:
            raise SystemExit(f'{path}: wrong SHA-256. Move it aside and run fetch again.')
        entries[name] = {**source, **entry, 'bytes': path.stat().st_size, 'sha256': found,
                         'sha256_expected': 'sha256' in source}
        write_build({**receipt, 'region': REGION, 'title': TITLE})
    log('sources ready:', len(entries), 'files')


def companions(data=None):
    pac.companions(data or DATA, index=INDEX, country='FR', title=TITLE, bounds=BOUNDS)


def layers(geo, archives):
    pbfs = [SOURCE / f'{name}-latest.osm.pbf' for name in EXTRACTS]
    packages = [one(archives[f'{name}-latest-free.gpkg.zip'], '*.gpkg') for name in EXTRACTS]
    as_of = min(pac.data_as_of(p) for p in pbfs)
    box = ','.join(map(str, BOUNDS))
    departments = ','.join(DEPARTMENTS)
    tool('build_map.py', packages[0], geo / 'national.sqlite', '--also', packages[1],
         '--water-osm', pbfs[0], '--water-osm', pbfs[1],
         '--source', f'OpenStreetMap contributors, via Geofabrik {", ".join(EXTRACTS)} ({ODBL})',
         '--data-as-of', as_of, '--bounds=' + box, '--region', TITLE, '--no-buildings', '--no-waterways')
    tool('build_coast.py', pbfs[0], geo / 'national.sqlite', '--also', pbfs[1],
         '--also', SOURCE / 'guernsey-jersey-latest.osm.pbf',
         '--mainland-only', '--box=' + SEA_BOX, '--end-via=' + SEA_END_VIA, '--start-via=' + SEA_START_VIA)
    tool('build_addresses_ban.py', '--region', INDEX, '--departments', departments, '--title', TITLE,
         '--box=' + box, '--out', geo / ADDRESS,
         *[SOURCE / f'adresses-{code}.csv.gz' for code in DEPARTMENTS])
    topo = [archives[name] for name in sorted(archives) if name.startswith('BDTOPO')]
    tool('build_buildings_bdtopo.py', '--out', geo / 'buildings.sqlite', '--departments', departments,
         '--osm', pbfs[0], '--osm', pbfs[1], *topo)
    tool('build_places_bdtopo.py', '--out', geo / 'places.sqlite', '--departments', departments,
         '--postcodes', geo / ADDRESS, '--region-name', TITLE, *topo)
    roe = [arg for code in DEPARTMENTS for arg in ('--roe', SOURCE / f'roe-{code}.json')]
    tool('build_water_bdtopo.py', '--out', geo / 'water.sqlite', '--departments', departments, *roe, *topo)
    alti = [archives[name] for name in sorted(archives) if name.startswith('BDALTI')]
    tool('build_terrain_bdalti.py', '--src', *alti, '--out', geo / 'terrain.sqlite', '--workers', min(4, os.cpu_count() or 1))
    rpg = one(next(folder for name, folder in archives.items() if name.startswith('RPG')), 'RPG_Parcelles.gpkg')
    tool('build_crops_rpg.py', '--rpg', rpg, '--mask', packages[0], '--also-mask', packages[1],
         '--mask-names', ','.join(DEPARTMENT_NAMES.values()), '--out', geo / 'crops.sqlite')
    return as_of


def outputs(data):
    return {rel: {'bytes': (data / rel).stat().st_size, 'sha256': sha256(data / rel)} for rel in FILES}


def build():
    receipt = read_build()
    archives = {}
    for source in sources():
        name = source['file']
        path = SOURCE / name
        recorded = receipt.get('sources', {}).get(name, {}).get('sha256')
        if not recorded or not path.is_file() or sha256(path) != recorded:
            raise SystemExit(f'Missing or changed source {name}. Run fetch first.')
        if name.endswith(('.zip', '.7z')):
            archives[name] = pac.unpack_archive(path, UNPACKED, source.get('sha256'), recorded)
    staging = BASE / 'data.next'
    previous = BASE / 'data.previous'
    if previous.exists() and not DATA.exists():
        previous.replace(DATA)
    shutil.rmtree(staging, ignore_errors=True)
    geo = staging / 'derived/geo'
    (geo / 'addresses').mkdir(parents=True)
    as_of = layers(geo, archives)
    companions(staging)
    if check(staging):
        raise SystemExit(f'Build failed checks. See {staging}.')
    receipt.update(outputs=outputs(staging), bounds=BOUNDS, data_as_of=as_of,
                   built=datetime.datetime.now().isoformat(timespec='seconds'))
    if previous.exists():
        shutil.rmtree(previous)
    if DATA.exists():
        DATA.replace(previous)
    try:
        staging.replace(DATA)
        write_build(receipt)
    except BaseException:
        if DATA.exists():
            DATA.replace(staging)
        if previous.exists():
            previous.replace(DATA)
        raise
    shutil.rmtree(previous, ignore_errors=True)
    log('built', DATA)


# Public addresses in the BAN, including Cherbourg's delegated commune.
ADDRESSES = [
    ('3', 'Rue Arthur le Duc', '14000', 'Caen', 49.1776, -0.3592),
    ('2', 'Boulevard Georges Chauvin', '27000', 'Évreux', 49.0240, 1.1439),
    ('10', 'Place Napoléon', '50100', 'Cherbourg-en-Cotentin (Cherbourg-Octeville)', 49.6424, -1.6242),
    ('39', 'Rue Saint-Blaise', '61000', 'Alençon', 48.4325, 0.0915),
    ('2', 'Place du Général de Gaulle', '76000', 'Rouen', 49.4433, 1.0998),
    ('1517', "Place de l'Hôtel de Ville", '76600', 'Le Havre', 49.4943, 0.1068),
]
POSTCODES = [('14000', 'Caen'), ('27000', 'Évreux'), ('50100', 'Cherbourg'), ('61000', 'Alençon'),
             ('76000', 'Rouen'), ('76600', 'Le Havre')]
PLACES = [(city.split(' (')[0], lat, lon) for _, _, _, city, lat, lon in ADDRESSES]
COUNTS = [
    ('national.sqlite', 'SELECT count(*) FROM feat', 500000),
    ('national.sqlite', "SELECT count(*) FROM poi WHERE cls='hospital'", 60),
    (ADDRESS, 'SELECT count(*) FROM addr', 1200000),
    ('buildings.sqlite', "SELECT CAST(value AS INTEGER) FROM meta WHERE key='buildings'", 1800000),
    ('places.sqlite', "SELECT count(*) FROM place WHERE kind='postcode'", 280),
    ('water.sqlite', "SELECT count(*) FROM resource WHERE kind='dam'", 150),
    ('terrain.sqlite', 'SELECT count(*) FROM tile', 900),
    ('crops.sqlite', 'SELECT count(*) FROM resource', 1500),
]


def in_ring(blob, lon, lat):
    """Test a sample against one delta-encoded ocean ring from build_coast.pack."""
    points = array('i', blob)
    if points[0] != 1 or len(points) != 2 + points[1] * 2:
        raise ValueError('bad coastline geometry')
    x = y = 0
    px, py = lon * 1e6, lat * 1e6
    inside = False
    for i in range(2, len(points), 2):
        nx, ny = x + points[i], y + points[i + 1]
        if i > 2 and (ny > py) != (y > py) and px < (nx - x) * (py - y) / (ny - y) + x:
            inside = not inside
        x, y = nx, ny
    return inside


def check(data=None):
    if data is None:
        data = DATA
        recorded = read_build().get('outputs', {})
        if set(recorded) != set(FILES) or not pac.as_built(data, recorded):
            log('FAIL: missing or changed files. Run build first.')
            return 1
    geo = data / 'derived/geo'
    failures = []

    def expect(ok, label):
        if not ok:
            failures.append(label)
            log('FAIL', label)

    def database(name):
        return closing(sqlite3.connect((geo / name).as_uri() + '?mode=ro&immutable=1', uri=True))

    receipt = json.loads((data / 'map-set.json').read_text(encoding='utf-8'))
    listed = {rel: (data / rel).stat().st_size for rel in FILES if rel.startswith('derived/geo/') and rel != 'derived/geo/' + ADDRESS}
    expect(receipt.get('name') == REGION and receipt.get('country') == 'FR' and receipt.get('title') == TITLE
           and receipt.get('bounds') == list(BOUNDS) and receipt.get('files') == listed, 'map-set.json')
    for name in LAYERS:
        with database(name) as db:
            expect(db.execute('PRAGMA quick_check').fetchone() == ('ok',), name)
    for name, sql, minimum in COUNTS:
        with database(name) as db:
            row = db.execute(sql).fetchone()
            expect(row and row[0] >= minimum, f'{name} {sql} >= {minimum}, got {row}')
    with database('national.sqlite') as db:
        meta = dict(db.execute('SELECT key,value FROM meta'))
        expect(meta.get('region') == TITLE and meta.get('bounds') == ','.join(map(str, BOUNDS)), 'street metadata')
        rings = [r[0] for r in db.execute("SELECT geom FROM feat WHERE layer='ocean'")]
        for lon, lat in [(-1.85, 49.25), (-0.4, 49.6), (0.25, 49.9), (1.2, 50.12)]:
            expect(any(in_ring(r, lon, lat) for r in rings), f'sea at {lon}, {lat}')
        for name, lat, lon in PLACES:
            expect(not any(in_ring(r, lon, lat) for r in rings), f'{name} on land')
    with database(ADDRESS) as db:
        meta = dict(db.execute('SELECT key,value FROM meta'))
        expect(meta.get('norm') == FR_NORM and meta.get('region') == REGION, 'address index metadata')
        for num, street, cp, city, lat, lon in ADDRESSES:
            rows = db.execute('SELECT city,lat,lon FROM addr WHERE norm=? AND num=? AND zip=?',
                              (normalize_fr(street), num, cp)).fetchall()
            expect(len(rows) == 1 and normalize_fr(rows[0][0]) == normalize_fr(city)
                   and abs(lat - rows[0][1]) < .003 and abs(lon - rows[0][2]) < .003, f'{num} {street}, {cp} {city}')
    with database('places.sqlite') as db:
        def find(name):
            return db.execute('SELECT p.name,p.detail,p.lat,p.lon FROM place_fts f JOIN place p ON p.id=f.rowid '
                              'WHERE place_fts MATCH ? AND p.name=?', (f'"{name}"', name))
        for cp, city in POSTCODES:
            expect(any(city in row[1] for row in find(cp)), f'{cp} {city}')
        for name, lat, lon in PLACES:
            expect(any(abs(row[2] - lat) < .05 and abs(row[3] - lon) < .05 for row in find(name)), name)
    log(len(failures), 'failed checks')
    return int(bool(failures))


def install(into):
    """Stage verified copies, then swap only derived/geo and the receipt while Lastbook is closed."""
    root = Path(into).expanduser().resolve()
    derived = root / 'derived'
    geo = derived / 'geo'
    receipt = root / 'map-set.json'
    if (any(part.casefold() == 'library-data' for part in root.parts) or root == DATA
            or derived.is_symlink() or geo.is_symlink() or receipt.is_symlink()):
        raise SystemExit('Choose the Lastbook data folder itself, with no symlinks for map paths.')
    if (geo.exists() and not geo.is_dir()) or (receipt.exists() and not receipt.is_file()):
        raise SystemExit('Unexpected map paths. No files replaced.')
    expected = read_build().get('outputs', {})
    if set(expected) != set(FILES):
        raise SystemExit('Run build first. Missing or incomplete output list.')
    derived.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix='.FR-NOR-') as tmp:
        stage = Path(tmp)
        for rel in FILES:
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DATA / rel, target)
        if not pac.as_built(stage, expected):
            raise SystemExit('Copy differs from build.json. No files replaced.')
        backup = None
        if geo.exists() or receipt.exists():
            backup = Path(tempfile.mkdtemp(dir=root, prefix='map-backup-'))
            (backup / 'derived').mkdir()
            log('Saving previous map in', backup)
        staged_geo = stage / 'derived/geo'
        try:
            if geo.exists():
                geo.replace(backup / 'derived/geo')
            if receipt.exists():
                receipt.replace(backup / 'map-set.json')
            staged_geo.replace(geo)
            (stage / 'map-set.json').replace(receipt)
        except BaseException:
            if not staged_geo.exists() and geo.exists():
                geo.replace(staged_geo)
            if backup and (backup / 'derived/geo').exists():
                (backup / 'derived/geo').replace(geo)
            if backup and (backup / 'map-set.json').exists():
                (backup / 'map-set.json').replace(receipt)
            raise
    log('Installed', TITLE, 'in', root)


def demo():
    pac.make_demo(DATA, DEMO, TITLE, INDEX)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest='step', required=True)
    for action in (fetch, build, check, demo):
        steps.add_parser(action.__name__).set_defaults(run=action)
    steps.add_parser('install', help='close Lastbook first').add_argument('--into', type=Path, required=True)
    args = parser.parse_args()
    return install(args.into) if args.step == 'install' else args.run()


if __name__ == '__main__':
    sys.exit(main())
