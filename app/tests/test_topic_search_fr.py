"""The French guides in content/topics-fr: same references as the English ones, safe for France, and found by search.

Every reading must point at a document, page or article the English guides already use, because those are the ones
checked against the library. The searches run the app's own web/words.js in Node, with today's stop words and with
common French words added, and with the guides in both orders, so no result depends on a tie.
"""
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EN = ROOT / 'content' / 'topics'
FR = ROOT / 'content' / 'topics-fr'
WORDS = ROOT / 'web' / 'words.js'
NODE = shutil.which('node')

IDS = ['comms', 'disaster', 'energy', 'food', 'grow', 'health', 'hurt', 'land', 'power', 'preserve', 'repair',
       'sanitation', 'shelter', 'water']
# Choices that exist only in French. Their readings still come from the English guides.
ADDED = {
    'hurt': {'numeros-urgence'},
    'disaster': {'alerte-sirene', 'nucleaire-centrale', 'seveso', 'submersion'},
    'comms': {'mer-cotes'},
}
SHOWN = {'label', 'note', 'text'}
REF = {'doc', 'page', 'zim', 'title'}
CHOICE = {'id', 'label', 'hint', 'read', 'goto', 'urgent'}

# Common French words the app could ignore, as it ignores "the" and "my". Written without accents, as words.js folds.
FRENCH_STOP = (
    'mon ma mes ton ta tes son sa ses notre nos votre vos leur leurs le la les un une des du de au aux et ou mais donc '
    'que qui quoi quel quelle quels quelles ce cet cette ces je tu il elle on nous vous ils elles me te se est sont '
    'suis ai as avons avez ont ete etre avoir fait faire faut comment pourquoi quand pas plus sans avec pour dans sur '
    'sous par chez vers tres trop peu bien').split()

# What people type -> the first result: "guide/choice". A few searches have two or three right answers.
QUESTIONS = [
    ('saignement', 'hurt/bleeding'),
    ('hémorragie', 'hurt/bleeding'),
    ('saignement abondant', 'hurt/bleeding'),
    ('garrot', 'hurt/bleeding'),
    ('coupure profonde', 'hurt/bleeding'),
    ("mon enfant s'étouffe", 'hurt/breathing'),
    ('mon bébé s’étouffe', 'hurt/breathing'),
    ('étouffement', 'hurt/breathing'),
    ('avale de travers', 'hurt/breathing'),
    ('ne respire plus', 'hurt/breathing'),
    ('mon père ne respire plus', 'hurt/breathing'),
    ('arrêt cardiaque', 'hurt/breathing'),
    ('massage cardiaque', 'hurt/breathing'),
    ('brûlure', 'hurt/burn'),
    ('brûlé', 'hurt/burn'),
    ('brûlure main', 'hurt/burn'),
    ("je me suis brûlé avec de l'huile", 'hurt/burn'),
    ('fracture', 'hurt/bone'),
    ('jambe cassée', 'hurt/bone'),
    ('entorse', 'hurt/bone'),
    ('luxation', 'hurt/bone'),
    ('intoxication', 'hurt/poison'),
    ('empoisonnement', 'hurt/poison'),
    ('produit avalé', 'hurt/poison'),
    ("mon fils a bu de l'eau de javel", 'hurt/poison'),
    ('mon fils a avalé des médicaments', 'hurt/poison'),
    ('intoxication monoxyde de carbone', 'shelter/co'),
    ('monoxyde de carbone', 'shelter/co'),
    ('hypothermie', 'hurt/heatcold'),
    ('coup de chaleur', 'hurt/heatcold'),
    ('froid', 'hurt/heatcold'),
    ('fièvre bébé', 'health/start'),
    ('mon bébé a de la fièvre', 'health/start'),
    ('diarrhée', 'hurt/diarrhea'),
    ('déshydratation', 'hurt/diarrhea'),
    ('vomissements', 'hurt/diarrhea'),
    ('tique', 'hurt/sting'),
    ('morsure', 'hurt/animal-bite hurt/snakebite'),
    ('morsure de vipère', 'hurt/snakebite'),
    ('morsure de chien', 'hurt/animal-bite'),
    ('piqûre', 'hurt/sting'),
    ('piqûre de guêpe', 'hurt/sting'),
    ('avc', 'hurt/sudden'),
    ('crise cardiaque', 'hurt/sudden'),
    ('eau potable', 'water/unsafe water/boil water/filter water/keepclean'),
    ('purifier eau', 'water/boil water/filter'),
    ("purifier l'eau", 'water/boil water/filter'),
    ('faire bouillir eau', 'water/boil'),
    ("faire bouillir l'eau", 'water/boil'),
    ('eau de javel', 'water/bleach'),
    ('javel', 'water/bleach'),
    ('eau marron', 'water/unsafe'),
    ("plus d'eau au robinet", 'water/unsafe'),
    ("coupure d'eau", 'water/unsafe'),
    ('coupure de courant', 'power/first-hours'),
    ('panne électrique', 'power/first-hours'),
    ("panne d'électricité", 'power/first-hours'),
    ("plus d'électricité", 'power/first-hours'),
    ('groupe électrogène', 'power/generator'),
    ('panneau solaire', 'power/batteries-solar energy'),
    ('batterie', 'power/batteries-solar energy'),
    ('odeur de gaz', 'power/gas'),
    ('fuite de gaz', 'power/gas'),
    ('ça sent le gaz', 'power/gas'),
    ('inondation', 'disaster/flood'),
    ('crue', 'disaster/flood'),
    ('submersion', 'disaster/submersion'),
    ('submersion marine', 'disaster/submersion'),
    ('grande marée', 'disaster/submersion'),
    ('tempête', 'disaster/hurricane'),
    ('nucléaire', 'disaster/nucleaire-centrale'),
    ('alerte nucléaire', 'disaster/nucleaire-centrale'),
    ('accident nucléaire', 'disaster/nucleaire-centrale'),
    ('flamanville', 'disaster/nucleaire-centrale'),
    ('la hague', 'disaster/nucleaire-centrale'),
    ('iode', 'disaster/nucleaire-centrale'),
    ("comprimé d'iode", 'disaster/nucleaire-centrale'),
    ("comprimés d'iode", 'disaster/nucleaire-centrale'),
    ('seveso', 'disaster/seveso'),
    ('sirène', 'disaster/alerte-sirene'),
    ('fr-alert', 'disaster/alerte-sirene'),
    ('obus', 'disaster/explosion'),
    ('incendie', 'disaster/home-fire'),
    ('plus de réseau', 'comms/phones-down'),
    ('panne internet', 'comms/phones-down'),
    ('radio', 'comms/alerts-radio'),
    ('fréquence radio', 'comms/alerts-radio'),
    ('pmr446', 'comms/local-radio'),
    ('talkie-walkie', 'comms/local-radio'),
    ('boussole', 'comms/navigate'),
    ('canal 16', 'comms/mer-cotes'),
    ('conserver nourriture', 'food/outage preserve/method'),
    ('conserver la nourriture', 'food/outage preserve/method'),
    ('cuisiner sans électricité', 'food/cook'),
    ('frigo en panne', 'food/outage'),
    ('conserves', 'preserve/lowacid'),
    ('toilettes sans eau', 'sanitation/noflush'),
    ('assainissement', 'sanitation/noflush'),
    ('hygiène', 'sanitation/hands'),
    ('rester au chaud', 'shelter/cold'),
    ('abri', 'shelter/outdoors shelter/inplace'),
    ('chauffage sans électricité', 'shelter/cold'),
    ('canicule', 'shelter/heat hurt/heatcold'),
    ('potager', 'grow/small-space'),
    ('semences', 'grow/save-seed'),
    ('graines', 'grow/save-seed'),
    ('quand planter', 'grow/when-to-plant'),
    ('réparer', 'repair/first-tools'),
    ('outils', 'repair/first-tools'),
    ('bricolage', 'repair/first-tools'),
    ('robinet qui goutte', 'repair/plumbing'),
    ('112', 'hurt/numeros-urgence'),
    ('114', 'hurt/numeros-urgence'),
    ('196', 'hurt/numeros-urgence'),
    ('samu', 'hurt/numeros-urgence'),
    ('pompiers', 'hurt/numeros-urgence'),
    ('appeler le 15', 'hurt/numeros-urgence'),
    ('appeler le 18', 'hurt/numeros-urgence'),
    ('centre antipoison', 'hurt/poison hurt/numeros-urgence'),
    ('femme qui accouche', 'health/pregnant'),
    ('ma femme accouche', 'health/pregnant'),
    ('suicide', 'health/mind'),
    ('champignon', 'land/wild-plants'),
    ('falaise', 'land/coast disaster/landslide'),
    ('diabète', 'hurt/sudden health/chronic'),
    ("plus d'insuline", 'health/chronic'),
    ("fuite d'eau", 'repair/plumbing water/unsafe'),
    ('il fait froid dans la maison', 'shelter/cold'),
    ('tondeuse ne démarre pas', 'repair/engine'),
    ("mon moteur s'étouffe", 'repair/engine'),
    ("la chasse d'eau ne marche plus", 'sanitation/noflush'),
    ("j'ai mal aux dents", 'health/teeth'),
    ('lait pour bébé', 'food/special'),
    ('mon mari a fait un malaise', 'hurt/check'),
    ("ma fille s'est évanouie", 'hurt/breathing'),
    ('mon bébé ne respire plus', 'hurt/breathing'),
    ('il est inconscient', 'hurt/breathing'),
    ("ma mère est tombée dans l'escalier", 'hurt/head hurt/bone hurt/check'),
    ('je saigne beaucoup', 'hurt/bleeding'),
    ("comment faire bouillir l'eau pour la boire", 'water/boil'),
    ("comment purifier l'eau de pluie", 'water/outside water/boil water/filter'),
    ("combien d'eau par personne", 'water/keepclean'),
    ('eau de pluie', 'water/outside'),
    ('pastilles micropur', 'water/filter'),
    ("est-ce que je peux boire l'eau de la seine", 'water/river'),
    ('recharger mon téléphone sans électricité', 'power/batteries-solar'),
    ('comment faire chauffer un repas sans électricité', 'food/cook'),
    ('le congélateur est décongelé que faut-il jeter', 'food/throwout food/outage'),
    ("il n'y a plus de réseau", 'comms/phones-down'),
    ('comment joindre ma famille', 'comms/phones-down'),
    ('la rivière déborde', 'disaster/flood'),
    ('nuage toxique usine', 'disaster/seveso'),
    ('que faire quand la sirène sonne', 'disaster/alerte-sirene'),
    ("faut-il prendre de l'iode", 'disaster/nucleaire-centrale'),
    ("sac d'évacuation", 'disaster/pack'),
    ('le feu dans la cuisine', 'disaster/home-fire'),
    ("fumée dans l'escalier", 'disaster/highrise-fire'),
    ('chauffage coupé', 'shelter/cold'),
    ('poêle à pétrole maux de tête', 'shelter/co'),
    ('bocal gonflé', 'preserve/jarcheck food/throwout'),
    ('faire des conserves de haricots', 'preserve/lowacid'),
    ('pommes de terre', 'grow/calories'),
    ('limaces', 'grow/bugs'),
    ('affûter un couteau', 'repair/dull'),
    ('couper le gaz', 'power/gas'),
    ('ascenseur en panne', 'power/apartment'),
    ('poubelle', 'sanitation/garbage'),
    ('puits', 'water/outside'),
    ('antibiotiques', 'health/medicine'),
    ('paracétamol', 'health/medicine'),
    ('enceinte', 'health/pregnant'),
    ('le chien étouffe', 'hurt/breathing'),
    ('mon grand-père est tombé', 'hurt/head'),
    ("j'ai de la fièvre", 'health/start'),
    ('mal de tête', 'hurt/head shelter/co health/start'),
    ('vent violent', 'disaster/hurricane'),
    ('orage', 'disaster/thunderstorm'),
    ("risque de crue de l'orne", 'disaster/flood'),
    ('évacuer sans voiture', 'disaster/no-car'),
    ('rage de dents', 'health/teeth'),
    ('noyade', 'hurt/breathing'),
    ('serpent', 'hurt/snakebite'),
    ('méduse', 'hurt/sting'),
    ('allergie', 'hurt/allergy'),
    ('épilepsie', 'hurt/sudden'),
    ('convulsions', 'hurt/sudden'),
    ('lampe', 'power/first-hours'),
    ('bougie', 'power/first-hours repair/engine'),
    ('gelure', 'hurt/heatcold'),
]

# (search, guide/choice that must not come first): words shared with an emergency must not take over the search.
NOT_FIRST = [
    ("mon moteur s'étouffe", 'hurt/breathing'),
    ('robinet arrêté', 'hurt/breathing'),
    ('coupure de courant', 'hurt/bleeding'),
    ("coupure d'eau", 'hurt/bleeding'),
    ('coup de vent', 'hurt/heatcold'),
    ('nettoyer avec du vinaigre', 'hurt/poison'),
    ('batterie de téléphone', 'hurt/poison'),
    ('chauffage en panne', 'hurt/heatcold'),
    ('eau de javel', 'hurt/poison'),
]


def load(folder):
    return {p.stem: json.loads(p.read_bytes().decode('utf-8')) for p in sorted(folder.glob('*.json'))}


def ref(item):
    return {k: v for k, v in item.items() if k not in SHOWN}


def readings(topic):
    for c in topic['choices']:
        yield from ((f"{topic['id']}/{c['id']}", i) for i in c.get('read', []))
    for k in ('limits', 'prepare', 'learn'):
        yield from ((f"{topic['id']}/{k}", i) for i in topic.get(k, []))
    for r in topic.get('route', []):
        yield from ((f"{topic['id']}/route", i) for i in r['read'])


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)


def shown_text(topic):
    """Everything a person can read in the guide, on one line."""
    skip = {'doc', 'zim', 'title'}
    parts = [topic['title'], topic['short'], topic['intro']]
    parts += [c['label'] + ' ' + c.get('hint', '') for c in topic['choices']]
    parts += [r['title'] + ' ' + r['goal'] for r in topic.get('route', [])]
    parts += [' '.join(v for k, v in i.items() if k not in skip and isinstance(v, str)) for _, i in readings(topic)]
    return ' '.join(parts)


class FrenchGuides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.en, cls.fr = load(EN), load(FR)

    def test_all_fourteen_guides_with_the_same_id_mode_and_links(self):
        self.assertEqual(sorted(self.fr), IDS)
        self.assertEqual(sorted(self.en), IDS)
        for name, t in self.fr.items():
            with self.subTest(guide=name):
                en = self.en[name]
                self.assertEqual((t['id'], t['mode'], t['related']), (en['id'], en['mode'], en['related']))
                self.assertEqual(set(t), set(en))

    def test_schema(self):
        for name, t in self.fr.items():
            for k in ('title', 'short', 'intro'):
                self.assertTrue(t[k].strip(), (name, k))
            self.assertTrue(all(isinstance(k, str) and k.strip() for k in t['keywords']), name)
            self.assertEqual(len(t['keywords']), len(set(t['keywords'])), name)
            ids = [c['id'] for c in t['choices']]
            self.assertEqual(len(ids), len(set(ids)), name)
            for c in t['choices']:
                with self.subTest(choice=f"{name}/{c['id']}"):
                    self.assertLessEqual(set(c), CHOICE)
                    self.assertTrue(c['label'].strip() and c['hint'].strip())
                    if 'goto' not in c:
                        self.assertTrue(1 <= len(c['read']) <= 4)
            for where, i in readings(t):
                with self.subTest(where=where, item=i.get('label') or i.get('text')):
                    self.assertLessEqual(set(i), SHOWN | REF)
                    if where.endswith('/limits'):
                        self.assertTrue(i['text'].strip())
                    else:
                        self.assertTrue(i['label'].strip() and i['note'].strip())
                        self.assertLessEqual(len(i['note'].split()), 30)
                        self.assertIn('(en anglais)', i['label'])
            for r in t.get('route', []):
                # The app numbers the steps itself and only removes an English "Step 1:".
                self.assertNotRegex(r['title'], r'(?i)^(step|étape)\b')

    def test_every_choice_is_kept_and_new_ones_are_the_french_ones(self):
        for name, t in self.fr.items():
            en, fr = ({c['id'] for c in x['choices']} for x in (self.en[name], t))
            self.assertEqual(fr - en, ADDED.get(name, set()), name)
            self.assertEqual(en - fr, set(), name)
            for c in t['choices']:
                self.assertEqual(c.get('goto'), next((x.get('goto') for x in self.en[name]['choices']
                                                      if x['id'] == c['id']), None))

    def test_references_come_from_the_english_guides(self):
        known = [ref(i) for t in self.en.values() for _, i in readings(t)]
        for t in self.fr.values():
            for where, i in readings(t):
                if where.endswith('/limits') and not ref(i):
                    continue   # A French warning with its source in the text.
                with self.subTest(where=where):
                    self.assertTrue(ref(i))
                    self.assertIn(ref(i), known)

    def test_no_reading_is_lost_or_moved(self):
        """What the English guide lists, the French one lists in the same place and order."""
        for name, t in self.fr.items():
            en, by_id = self.en[name], {c['id']: c for c in t['choices']}
            for c in en['choices']:
                self.assertEqual([ref(i) for i in by_id[c['id']].get('read', [])], [ref(i) for i in c.get('read', [])])
            for k in ('limits', 'prepare', 'learn'):
                self.assertEqual([ref(i) for i in t.get(k, []) if ref(i)], [ref(i) for i in en.get(k, [])], (name, k))
            self.assertEqual([[ref(i) for i in r['read']] for r in t.get('route', [])],
                             [[ref(i) for i in r['read']] for r in en.get('route', [])], name)

    def test_nothing_left_in_english(self):
        for name, t in self.fr.items():
            en = {s for _, i in readings(self.en[name]) for k, s in i.items() if k in SHOWN}
            en |= {s for c in self.en[name]['choices'] for s in (c['label'], c.get('hint'))}
            for _, i in readings(t):
                for k in SHOWN & set(i):
                    self.assertNotIn(i[k], en)
            for c in t['choices']:
                self.assertNotIn(c['label'], en)

    def test_gaps(self):
        en, fr = (json.loads((ROOT / 'content' / f).read_text(encoding='utf-8')) for f in ('gaps.json', 'gaps-fr.json'))
        self.assertEqual(list(fr), list(en))
        for name, g in fr.items():
            self.assertLessEqual(set(g), {'missing', 'disagree'}, name)
            self.assertTrue(g['missing'], name)
            self.assertTrue(all(isinstance(s, str) and s.strip() for v in g.values() for s in v), name)


class FrenchSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fr = load(FR)
        cls.text = {k: shown_text(t) for k, t in cls.fr.items()}

    def first_limits(self, name, n=4):
        """The app shows the first four warnings; the others are behind a button."""
        return ' '.join(i['text'] for i in self.fr[name]['limits'][:n])

    def test_no_foreign_emergency_number(self):
        gaps = json.loads((ROOT / 'content' / 'gaps-fr.json').read_text(encoding='utf-8'))
        for name, x in [*self.fr.items(), ('gaps', gaps)]:
            for s in strings(x):
                self.assertNotRegex(s, r'\b(911|9-1-1|999|1-800)\b', name)

    def test_emergency_numbers(self):
        first = self.first_limits('hurt')
        for n in ('15', '18', '112', '114', '196'):
            self.assertRegex(first, rf'\b{n}\b')
        for n in ('02 41 48 21 21', '0800 59 59 59', '01 40 05 48 48'):
            self.assertIn(n, self.text['hurt'])

    def test_first_aid_follows_the_french_rules(self):
        t = self.text['hurt']
        self.assertRegex(t, r'(?s)si appuyer ne suffit pas ou n\'est pas possible, posez un garrot.*notez l\'heure')
        self.assertIn('Enfant et bébé : 15 appuis puis 2 insufflations', t)
        self.assertIn('ne faites pas vomir', t)

    def test_water_bleach_is_not_the_american_one(self):
        first = self.first_limits('water', 2)
        self.assertIn('2,6 %', first)
        self.assertIn('9,6 %', first)
        self.assertRegex(first, r'bouillons pendant 1 à 3 minutes')
        self.assertIn('Aquatabs', self.text['water'])
        # No home-made dose: no number of drops, spoons or millilitres anywhere.
        for name, t in self.text.items():
            self.assertNotRegex(t, r'(?i)\b\d+([.,]\d+)?\s*(gouttes?|cuill\w+|ml|millilitres?)\b', name)

    def test_nuclear_and_industrial_alerts(self):
        first = self.first_limits('disaster')
        self.assertRegex(first, r"l'iode stable UNIQUEMENT sur ordre du préfet")
        for w in ('Flamanville', 'Paluel', 'Penly', 'La Hague', 'Seveso', 'école'):
            self.assertIn(w, first)
        nuclear = next(c for c in self.fr['disaster']['choices'] if c['id'] == 'nucleaire-centrale')
        self.assertIn("seulement sur ordre du préfet", nuclear['hint'])

    def test_radio(self):
        first = self.first_limits('comms')
        for w in ('FR-Alert', 'PMR446', '16 canaux', '0,5 W', 'ici Normandie', 'France Inter', 'canal 16', '196'):
            self.assertIn(w, first)

    def test_power(self):
        first = self.first_limits('power')
        self.assertIn('230 V', first)
        self.assertIn('50 Hz', first)
        self.assertRegex(first, r'JAMAIS un groupe électrogène sur une prise')
        for name in ('energy', 'repair'):
            self.assertIn('230 V', self.first_limits(name))

    def test_wild_food_is_never_identified_on_screen(self):
        self.assertRegex(self.first_limits('land'), r'ne mangez rien identifié seulement avec une photo')


@unittest.skipUnless(NODE, 'node not installed')
class FrenchSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        now = re.search(r"const QSTOP = new Set\('([^']*)'\.split", app).group(1).split(' ')
        topics = list(load(FR).values())
        cls.setups = {
            'stop words of today': (now, topics),
            'with French stop words': (now + FRENCH_STOP, topics),
            'guides in reverse order': (now, topics[::-1]),
            'French stop words, reverse order': (now + FRENCH_STOP, topics[::-1]),
        }

    def rank(self, questions, setup):
        stop, topics = self.setups[setup]
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'cases.json'
            p.write_text(json.dumps({'stop': stop, 'topics': topics, 'questions': questions}), encoding='utf-8')
            r = subprocess.run([NODE, str(HERE / 'topic_search_emergency.mjs'), str(WORDS), str(p)],
                               capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [[f'{t}/{c}' if c else t for t, c, _ in got] for got in json.loads(r.stdout)]

    def test_right_guide_and_choice_first(self):
        self.assertGreaterEqual(len(QUESTIONS), 60)
        self.assertEqual(len(QUESTIONS), len({q for q, _ in QUESTIONS}))
        for setup in self.setups:
            for (q, want), got in zip(QUESTIONS, self.rank([q for q, _ in QUESTIONS], setup)):
                with self.subTest(setup=setup, q=q):
                    self.assertTrue(got, 'nothing found')
                    self.assertIn(got[0], want.split())

    def test_expected_choices_exist(self):
        known = {f"{t['id']}/{c['id']}" for t in load(FR).values() for c in t['choices']} | {'energy'}
        for q, want in QUESTIONS + NOT_FIRST:
            self.assertLessEqual(set(want.split()), known, q)

    def test_emergencies_do_not_take_over_other_searches(self):
        for setup in self.setups:
            for (q, wrong), got in zip(NOT_FIRST, self.rank([q for q, _ in NOT_FIRST], setup)):
                with self.subTest(setup=setup, q=q):
                    self.assertNotEqual(got[:1], [wrong])

    def test_two_digit_numbers_alone_find_nothing_yet(self):
        """web/words.js drops words of two letters or digits, so "15" alone finds nothing, whatever the guides say.

        When words.js keeps them, this test fails: move the three numbers to QUESTIONS (hurt/numeros-urgence).
        """
        for setup in self.setups:
            self.assertEqual(self.rank(['15', '17', '18'], setup), [[], [], []])


if __name__ == '__main__':
    unittest.main()
