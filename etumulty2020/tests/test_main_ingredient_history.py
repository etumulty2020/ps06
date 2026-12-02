from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from assess_product import assess_label
from build_ic_database import build
from check_ingredients import check
from food_diary import record_reaction
from ollama_model import ModelError
from ollama_model import shortlist_related_candidates


class RuntimeRelatedFoodTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.diary = Path(self.temp.name) / 'diary.sqlite3'
        self.reference = build(Path(self.temp.name) / 'ic_reference.sqlite3')

    @staticmethod
    def match(query, candidate, reason='A recognized food variety.', confidence='high'):
        return [{'ingredient': query, 'candidate_id': candidate['candidate_id'],
                 'relationship': 'variety_or_preparation', 'reason': reason,
                 'confidence': confidence, 'similarity_score': 0.91}]

    def test_model_relates_new_pickle_variety_to_saved_diary_food(self):
        record_reaction('Dinner', 'symptoms', ingredients=['dill pickle'], database=self.diary)

        def diary_match(ingredients, candidates):
            self.assertEqual(ingredients, ['kosher dill pickle'])
            self.assertTrue(all(set(row) == {'candidate_id', 'name', 'source'} for row in candidates))
            candidate = next(row for row in candidates if row['name'] == 'dill pickle')
            return self.match(ingredients[0], candidate, 'Both are pickle varieties.')

        with patch('check_ingredients.find_related_foods', return_value=[]), \
             patch('food_diary.find_related_foods', side_effect=diary_match):
            report = assess_label('kosher dill pickle', diary_database=self.diary)

        history = report['personal_review']
        match = history['related_ingredients']['kosher dill pickle'][0]
        self.assertEqual(match['ingredient'], 'dill pickle')
        self.assertEqual(match['counts']['symptoms'], 1)
        self.assertEqual(history['ingredients']['kosher dill pickle']['symptoms'], 0)
        self.assertIn('related food', report['review_status'])

    def test_semantic_shortlist_keeps_best_candidate_and_caps_model_input(self):
        candidates = [
            {'candidate_id': f'ic:distractor_{index}', 'name': f'Unrelated food entry {index}',
             'source': 'ic_database'}
            for index in range(30)
        ]
        candidates.append({'candidate_id': 'ic:pickles', 'name': 'Dill and sweet pickles',
                           'source': 'ic_database', 'terms': ['dill pickle', 'sweet pickle']})
        candidates.append({'candidate_id': 'ic:salt', 'name': 'Common salt varieties',
                           'source': 'ic_database', 'terms': ['kosher salt']})
        vectors = {
            'Represent this sentence for searching relevant passages: kosher dill pickle': [1.0, 0.0],
            'Dill and sweet pickles': [0.0, 1.0],
            'dill pickle': [0.99, 0.01],
            'sweet pickle': [0.8, 0.2],
            'Common salt varieties': [0.0, 0.0],
            'kosher salt': [0.0, 0.1],
        }
        for index in range(30):
            vectors[f'Unrelated food entry {index}'] = [0.0, 0.0]
        with patch('ollama_model._load_static_candidate_vectors', return_value={}), \
             patch('ollama_model._embed_texts', side_effect=lambda texts: [vectors[text] for text in texts]):
            shortlist = shortlist_related_candidates('kosher dill pickle', candidates)
        self.assertLessEqual(len(shortlist), 12)
        self.assertEqual(shortlist[0]['candidate_id'], 'ic:pickles')
        self.assertEqual(shortlist[0]['matched_term'], 'dill pickle')
        self.assertIn('retrieval_score', shortlist[0])
        self.assertNotIn('ic:salt', {row['candidate_id'] for row in shortlist})
        self.assertNotIn('terms', shortlist[0])

    def test_embedding_shortlist_finds_semantic_match_without_shared_words(self):
        candidates = [
            {'candidate_id': 'ic:coffee', 'name': 'Coffee', 'source': 'ic_database'},
            {'candidate_id': 'ic:tea', 'name': 'Green tea', 'source': 'ic_database'},
        ]
        vectors = {
            'Represent this sentence for searching relevant passages: espresso': [1.0, 0.0],
            'Coffee': [0.99, 0.01], 'Green tea': [0.0, 1.0],
        }
        with patch('ollama_model._load_static_candidate_vectors', return_value={}), \
             patch('ollama_model._embed_texts', side_effect=lambda texts: [vectors[text] for text in texts]):
            shortlist = shortlist_related_candidates('espresso', candidates)
        self.assertEqual(shortlist[0]['candidate_id'], 'ic:coffee')

    def test_model_can_abstain_on_unrelated_diary_food(self):
        record_reaction('Coffee', 'symptoms', ingredients=['coffee'], database=self.diary)
        with patch('check_ingredients.find_related_foods', return_value=[]), \
             patch('food_diary.find_related_foods', return_value=[]):
            history = assess_label('mystery banana', diary_database=self.diary)['personal_review']
        self.assertEqual(history['related_ingredients']['mystery banana'], [])
        self.assertFalse(history['has_symptom_reports'])

    def test_model_unavailable_does_not_block_assessment(self):
        record_reaction('Dinner', 'symptoms', ingredients=['dill pickle'], database=self.diary)
        with patch('check_ingredients.find_related_foods', return_value=[]), \
             patch('food_diary.find_related_foods', side_effect=ModelError('offline')):
            report = assess_label('kosher dill pickle', diary_database=self.diary)
        self.assertEqual(report['personal_review']['related_lookup_status'], 'unavailable')
        self.assertEqual(report['personal_review']['related_ingredients']['kosher dill pickle'], [])
        self.assertIn('assessment', report)

    def test_model_can_suggest_related_ic_entry_without_transferring_rating(self):
        def ic_match(ingredients, candidates):
            candidate = next(row for row in candidates if row['name'] == 'Dill and sweet pickles')
            return self.match(ingredients[0], candidate, 'Both are pickle varieties.')

        with patch('check_ingredients.find_related_foods', side_effect=ic_match):
            row = check(['kosher dill pickle'], self.reference, match_threshold=100)['ingredients'][0]
        self.assertEqual(row['related_ic_matches'][0]['name'], 'Dill and sweet pickles')
        self.assertEqual(row['ic_evidence_status'], 'unavailable')
        self.assertNotIn('irritation_rating', row)


if __name__ == '__main__':
    unittest.main()
