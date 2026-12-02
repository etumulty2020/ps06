from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_ic_database import ROOT, build
from ingredient_dictionary import load_dictionary, ingredient_key
from food_diary import record_reaction, summarize_reactions
from assess_product import assess_label
from check_ingredients import check


class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.reference = build(Path(self.temp.name) / 'ic_reference.sqlite3')
        self.dictionary = self.reference.with_name('ingredient_dictionary.sqlite3')
        self.diary = Path(self.temp.name) / 'personal.sqlite3'
        patcher = patch('check_ingredients.find_related_foods', return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_physical_separation_and_all_reference_bindings_preserved(self):
        with closing(sqlite3.connect(self.reference)) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn('match_terms', tables)
            self.assertNotIn('ingredient_identities', tables)
            self.assertIn('ic_references', tables)
        with closing(sqlite3.connect(self.dictionary)) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn('ic_references', tables)
            self.assertNotIn('food_entries', tables)
            self.assertNotIn('related_ingredients', tables)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
        seed = json.loads((ROOT / 'database/ic_seed.json').read_text())
        for reference in seed['references']:
            for term in reference['match_terms']:
                row = check([term], self.reference, match_threshold=100)['ingredients'][0]
                self.assertEqual(row['name'], reference['name'], term)
                self.assertEqual(row['irritation_rating'], reference['irritation_rating'], term)

    def test_aliases_match_existing_history_without_double_counting_meal(self):
        record_reaction('Meal', 'symptoms', ingredients=['MSG', 'monosodium glutamate'], database=self.diary)
        report = assess_label('monosodium glutamate', self.reference, diary_database=self.diary)
        self.assertEqual(report['personal_review']['ingredients']['monosodium glutamate']['symptoms'], 1)
        self.assertEqual({r['match_type'] for r in report['personal_review']['matches']['monosodium glutamate']},
                         {'exact', 'approved_alias'})
        self.assertEqual(summarize_reactions('MSG', database=self.diary, dictionary_database=self.dictionary)['symptoms'], 1)
        with closing(sqlite3.connect(self.diary)) as db:
            self.assertEqual(db.execute('SELECT ingredient FROM food_entry_ingredients ORDER BY ingredient').fetchall(),
                             [('MSG',), ('monosodium glutamate',)])

    def test_catalog_alias_resolves_reference_without_new_rating(self):
        rows = check(['gum arabic', 'acacia fiber', 'Reb M'], self.reference, match_threshold=100)['ingredients']
        self.assertEqual(rows[0]['name'], rows[1]['name'])
        self.assertEqual(rows[0]['irritation_rating'], rows[1]['irritation_rating'])
        self.assertEqual(rows[2]['ic_evidence_status'], 'unavailable')

    def test_model_related_salmon_stays_separate_from_alias_and_rating(self):
        record_reaction('Dinner', 'symptoms', ingredients=['wild caught atlantic salmon'], database=self.diary)
        def diary_match(ingredients, candidates):
            candidate = next(row for row in candidates if row['name'] == 'wild caught atlantic salmon')
            return [{'ingredient': ingredients[0], 'candidate_id': candidate['candidate_id'],
                     'relationship': 'same_food_family', 'reason': 'Both are salmon varieties.',
                     'confidence': 'high', 'similarity_score': 0.91}]
        with patch('check_ingredients.find_related_foods', return_value=[]), \
             patch('food_diary.find_related_foods', side_effect=diary_match):
            report = assess_label('pacific salmon', self.reference, diary_database=self.diary)
        history = report['personal_review']
        self.assertEqual(history['ingredients']['pacific salmon']['symptoms'], 0)
        self.assertEqual(history['related_ingredients']['pacific salmon'][0]['ingredient'], 'wild caught atlantic salmon')
        self.assertEqual(history['related_ingredients']['pacific salmon'][0]['confidence'], 'high')
        self.assertIn('related food', report['review_status'])
        self.assertEqual(report['assessment']['ingredients'][0]['ic_evidence_status'], 'unavailable')
        dictionary = load_dictionary(self.dictionary)
        self.assertNotEqual(ingredient_key('smoked salmon', dictionary), ingredient_key('fresh salmon', dictionary))
        self.assertNotEqual(ingredient_key('frozen salmon', dictionary), ingredient_key('fresh salmon', dictionary))

    def test_rebuild_preserves_private_data_and_unknowns_stay_unknown(self):
        record_reaction('Lunch', 'symptoms', ingredients=['creatine monohydrate'], database=self.diary)
        before = self.diary.read_bytes()
        build(self.reference)
        self.assertEqual(self.diary.read_bytes(), before)
        with patch('food_diary.find_related_foods', return_value=[]):
            report = assess_label('creatine', self.reference, diary_database=self.diary)
        self.assertFalse(report['personal_review']['has_symptom_reports'])
        self.assertEqual(report['assessment']['ingredients'][0]['display_status'], 'IC evidence unavailable')

    def test_arabica_finds_coffee_reaction_as_related_not_identical(self):
        record_reaction('Coffee', 'symptoms', ingredients=['coffee'], database=self.diary)
        def diary_match(ingredients, candidates):
            candidate = next(row for row in candidates if row['name'] == 'coffee')
            return [{'ingredient': ingredients[0], 'candidate_id': candidate['candidate_id'],
                     'relationship': 'variety_or_preparation', 'reason': 'Arabica is a coffee variety.',
                     'confidence': 'medium', 'similarity_score': 0.91}]
        for term in ('arabica', 'Arabica coffee'):
            with patch('check_ingredients.find_related_foods', return_value=[]), \
                 patch('food_diary.find_related_foods', side_effect=diary_match):
                report = assess_label(term, self.reference, diary_database=self.diary)
            self.assertIn('related food', report['review_status'])
            history = report['personal_review']
            self.assertEqual(history['ingredients'][term]['symptoms'], 0)
            self.assertEqual(history['related_ingredients'][term][0]['ingredient'], 'coffee')
            self.assertEqual(history['related_ingredients'][term][0]['counts']['symptoms'], 1)
            self.assertEqual(report['assessment']['ingredients'][0]['ic_evidence_status'], 'unavailable')
        with patch('check_ingredients.find_related_foods', return_value=[]), \
             patch('food_diary.find_related_foods', return_value=[]):
            report = assess_label('coffee ice cream', self.reference, diary_database=self.diary)
        self.assertFalse(report['personal_review']['has_symptom_reports'])


if __name__ == '__main__':
    unittest.main()
