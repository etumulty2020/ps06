from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from assess_product import assess_label, assess_product
from food_diary import record_reaction


class PersonalReviewTests(unittest.TestCase):
    def test_unknown_ingredient_is_not_reported_as_friendly(self):
        with TemporaryDirectory() as folder:
            report = assess_label('creatine', diary_database=Path(folder) / 'empty.sqlite3')
        self.assertEqual(report['assessment']['assessment_status'], 'try_and_report')
        self.assertEqual(report['review_status'], 'Try it and tell us how you feel')
        self.assertEqual(report['assessment']['ingredients'][0]['display_status'], 'IC evidence unavailable')
        self.assertEqual(report['assessment']['ingredients'][0]['ic_evidence_status'], 'unavailable')
        self.assertTrue(report['assessment']['assessment_incomplete'])
        self.assertFalse(report['personal_review']['has_symptom_reports'])

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.diary = Path(self.temp.name) / 'personal.sqlite3'
        for target in ('check_ingredients.find_related_foods', 'food_diary.find_related_foods'):
            patcher = patch(target, return_value=[])
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_missing_diary_is_not_created(self):
        report = assess_label('oats, honey', diary_database=self.diary)
        self.assertFalse(self.diary.exists())
        self.assertFalse(report['personal_review']['has_symptom_reports'])

    def test_personal_symptoms_flag_food_without_changing_reference(self):
        record_reaction('Breakfast', 'symptoms', ingredients=['OATS', 'oats'], database=self.diary)
        report = assess_label('oats, honey', diary_database=self.diary)
        self.assertTrue(report['personal_review']['has_symptom_reports'])
        oats = report['assessment']['ingredients'][0]
        self.assertEqual(oats['personal_history']['symptoms'], 1)
        self.assertEqual(oats['irritation_rating'], 'usually_bladder_friendly')
        self.assertIn('Use caution', report['review_status'])
        with closing(sqlite3.connect(self.diary)) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='ic_references'").fetchone())

    def test_exact_barcode_history_survives_missing_label(self):
        record_reaction('Snack', 'symptoms', barcode='0012345678905', database=self.diary)
        report = assess_product('0012345678905', None, diary_database=self.diary)
        self.assertEqual(report['personal_review']['product']['symptoms'], 1)
        self.assertTrue(report['personal_review']['has_symptom_reports'])
        self.assertEqual(report['assessment']['ingredients'], [])

    def test_tolerance_does_not_override_reference_concern(self):
        record_reaction('Sauce', 'tolerated', ingredients=['tomatoes'], database=self.diary)
        report = assess_product('0012345678905', {'ingredients_text_en': 'tomatoes'}, diary_database=self.diary)
        self.assertEqual(report['review_status'], 'Bladder unfriendly')
        self.assertEqual(report['assessment']['ingredients'][0]['personal_history']['tolerated'], 1)

    def test_history_matches_exact_names_and_keeps_notes_private(self):
        record_reaction('Meal', 'symptoms', ingredients=['oat bran'], notes='PRIVATE NOTE', database=self.diary)
        report = assess_label('oats', diary_database=self.diary)
        self.assertFalse(report['personal_review']['has_symptom_reports'])
        self.assertNotIn('PRIVATE NOTE', str(report))

    def test_manual_food_history_uses_exact_normalized_name(self):
        record_reaction('Breakfast Bowl', 'tolerated', ingredients=['oats'], database=self.diary)
        record_reaction('Breakfast Bowl with fruit', 'symptoms', ingredients=['honey'], database=self.diary)
        report = assess_label('oats, honey, creatine', food=' breakfast   BOWL ', diary_database=self.diary)
        self.assertEqual(report['personal_review']['product'], {'tolerated': 1, 'symptoms': 0, 'unsure': 0})
        self.assertEqual(report['personal_review']['ingredients']['oats']['tolerated'], 1)
        self.assertEqual(report['personal_review']['ingredients']['creatine'], {'tolerated': 0, 'symptoms': 0, 'unsure': 0})


if __name__ == '__main__':
    unittest.main()
