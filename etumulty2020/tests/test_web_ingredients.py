import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from functools import partial

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from serve_ui import Handler
from read_ingredient_label import read_label_photo, ingredient_text_only
from profiles import initialize_profiles, profile_database


class WebIngredientTests(unittest.TestCase):
    def request(self, path, body, content_type, profile='erin'):
        handler = object.__new__(Handler)
        handler.path = path
        handler.headers = {'Content-Type': content_type, 'Content-Length': str(len(body)),
                           'X-IC-Profile': profile}
        handler.rfile = io.BytesIO(body)
        handler.connection = unittest.mock.Mock()
        handler.send_json = unittest.mock.Mock()
        handler.do_POST()
        return handler.send_json.call_args.args

    def test_manual_label_returns_combined_review(self):
        with patch('assess_product.review_history', return_value={
                'product': {'tolerated': 0, 'symptoms': 0, 'unsure': 0},
                'ingredients': {'honey': {'tolerated': 1, 'symptoms': 0, 'unsure': 0}}}):
            status, report = self.request('/api/ingredients',
                b'{"label":"honey","product_name":"My snack"}', 'application/json')
        self.assertEqual(status, 200)
        self.assertEqual(report['product_name'], 'My snack')
        self.assertEqual(report['assessment']['ingredients'][0]['personal_history']['tolerated'], 1)

    def test_manual_label_rejects_empty_and_invalid_payloads(self):
        for body in (b'{}', b'[]', b'{"label":2}', b'not json'):
            with self.subTest(body=body):
                self.assertEqual(self.request('/api/ingredients', body, 'application/json')[0], 400)

    def test_photo_returns_text_without_assessing_it(self):
        with patch('serve_ui.read_label_photo', return_value={'text': 'OATS, HONEY', 'needs_review': True}), \
             patch('serve_ui.assess_label') as assess:
            status, report = self.request('/api/read-label', b'test photo', 'image/png')
        self.assertEqual(status, 200)
        self.assertTrue(report['needs_review'])
        assess.assert_not_called()

    def test_photo_rejects_unsupported_type(self):
        self.assertEqual(self.request('/api/read-label', b'pdf', 'application/pdf')[0], 415)

    def test_empty_ocr_has_manual_fallback_message(self):
        with patch('read_ingredient_label.subprocess.run', return_value=unittest.mock.Mock(stdout='{"text":""}')):
            with self.assertRaisesRegex(ValueError, 'type it below'):
                read_label_photo('/unused.png')

    def test_photo_filter_keeps_only_text_after_heading(self):
        for heading in ('INGREDIENTS:', 'Ingredient:', 'ingredients\n', 'Ingredients：'):
            with self.subTest(heading=heading):
                text = 'Nutrition Facts\nCalories 100\n' + heading + ' oats, honey (sugar, water), salt'
                self.assertEqual(ingredient_text_only(text), 'oats, honey (sugar, water), salt')

    def test_photo_filter_does_not_guess_when_heading_or_list_missing(self):
        for text in ('OATS, HONEY', 'No ingredientlike word', 'Ingredients:   '):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    ingredient_text_only(text)

    def test_ocr_applies_filter_before_returning_to_website(self):
        payload = json.dumps({'text': 'My snack\nNutrition Facts\nINGREDIENTS: oats, honey', 'needs_review': True})
        with patch('read_ingredient_label.subprocess.run', return_value=unittest.mock.Mock(stdout=payload)):
            result = read_label_photo('/unused.png')
        self.assertEqual(result['text'], 'oats, honey')
        self.assertTrue(result['needs_review'])

    def test_profiles_save_and_review_independently(self):
        with TemporaryDirectory() as directory:
            initialize_profiles(directory=directory)
            with patch('serve_ui.profile_database', side_effect=partial(profile_database, directory=directory)):
                for profile, outcome in [('erin', 'symptoms'), ('olivia', 'tolerated')]:
                    status, saved = self.request('/api/reactions', json.dumps({
                        'food': 'Breakfast', 'outcome': outcome, 'ingredients': ['oats'],
                        'barcode': '0012345678905',
                    }).encode(), 'application/json', profile)
                    self.assertEqual(status, 201)
                    self.assertEqual(saved['profile'], profile)
                for profile, symptom_count, tolerated_count in [('erin', 1, 0), ('olivia', 0, 1), ('megan', 0, 0)]:
                    status, report = self.request('/api/ingredients', b'{"label":"oats"}', 'application/json', profile)
                    self.assertEqual(status, 200)
                    counts = report['personal_review']['ingredients']['oats']
                    self.assertEqual(counts['symptoms'], symptom_count)
                    self.assertEqual(counts['tolerated'], tolerated_count)
                    with patch('serve_ui.read_photos', return_value=[{'barcodes': ['0012345678905']}]), \
                         patch('serve_ui.fetch_product', return_value={'ingredients_text_en': 'oats'}):
                        status, barcode_report = self.request('/api/scan', b'image', 'image/png', profile)
                    self.assertEqual(status, 200)
                    self.assertEqual(barcode_report['personal_review']['product']['symptoms'], symptom_count)
                    self.assertEqual(barcode_report['personal_review']['product']['tolerated'], tolerated_count)
            # Initialization is repeatable and does not erase saved entries.
            initialize_profiles(directory=directory)
            self.assertEqual(len(list(Path(directory).glob('*.sqlite3'))), 3)
            from food_diary import summarize_reactions
            self.assertEqual(summarize_reactions('oats', database=profile_database('erin', directory=directory))['symptoms'], 1)

    def test_unknown_profiles_cannot_select_database_paths(self):
        for profile in ('../erin', 'Erin', 'someone', ''):
            with self.subTest(profile=profile):
                status, _ = self.request('/api/ingredients', b'{"label":"honey"}', 'application/json', profile)
                self.assertEqual(status, 400)


if __name__ == '__main__':
    unittest.main()
