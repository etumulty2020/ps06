"""Check already-separated ingredient names. Does not parse raw label text."""
from contextlib import closing
from pathlib import Path
import sqlite3
from build_ic_database import ROOT, normalize
from ingredient_identity import load_identities
from ingredient_dictionary import load_dictionary, reference_for
from ollama_model import ModelError, find_related_foods
from suggest_ingredients import parse_match_threshold, suggest_matches

RATING_LABELS = {
    'most_bothersome': 'Most bothersome',
    'foods_to_avoid': 'Foods to avoid',
    'worth_trying_cautiously': 'Worth trying cautiously',
    'usually_bladder_friendly': 'Usually bladder friendly',
    'context_dependent': 'Depends on context',
    'unrated_potential_concern': 'Potential concern',
}


IRRITANT_RATINGS = {'most_bothersome', 'foods_to_avoid', 'unrated_potential_concern'}


def check(ingredients, database=None, *, label_incomplete=False, match_threshold=50, dictionary_database=None):
    match_threshold = parse_match_threshold(match_threshold)
    path = Path(database) if database else ROOT / 'database/ic_reference.sqlite3'
    if not path.is_file():
        raise FileNotFoundError('Build the IC database first: python3 scripts/build_ic_database.py')
    dictionary = load_dictionary(dictionary_database or path.with_name('ingredient_dictionary.sqlite3'))
    results = []
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        source_urls = dict(db.execute('SELECT id, url FROM sources'))
        identities = load_identities(dictionary)
        references = {row['id']: row for row in map(dict, db.execute('SELECT * FROM ic_references'))}
        linked_references = set(dictionary['reference_terms'].values())
        missing = linked_references - references.keys()
        if missing:
            raise ValueError('The ingredient dictionary and IC references do not match. Rebuild both databases.')
        contextual = {normalize(row['name']): row for row in references.values()
                      if row['id'] not in linked_references and row.get('irritation_rating') == 'context_dependent'}
        reference_terms = []
        references_by_term = {}
        if match_threshold < 100:
            reference_terms = [(term, ref_id, references[ref_id]['name'], source_urls[references[ref_id]['source_id']])
                               for term, ref_id in dictionary['reference_terms'].items()
                               if references[ref_id]['kind'] == 'ingredient']
            reference_terms.extend((term, row['id'], row['name'], source_urls[row['source_id']])
                                   for term, row in contextual.items())
            references_by_term = {term: references[ref_id] for term, ref_id, _, _ in reference_terms}
        for ingredient in ingredients:
            term = normalize(ingredient)
            result = {'ingredient': ingredient}
            if term in identities:
                result['identity'] = identities[term]
            match = references.get(reference_for(term, dictionary))
            if match is None:
                ambiguous = db.execute('SELECT 1 FROM ambiguous_terms WHERE term=?', (term,)).fetchone()
                status = 'ambiguous' if ambiguous else 'unknown'
                reference = contextual.get(term)
                evidence_status = 'context_only' if reference else 'unavailable'
            else:
                status = match['classification']
                evidence_status = 'reference_match'
                reference = dict(match)
            result.update(status=status, ic_evidence_status=evidence_status)
            results.append(result)
            if reference is None and term == 'salt':
                result.update(
                    display_status='Salt type unspecified',
                    irritation_rating='context_dependent',
                    rating_basis='Generic salt does not identify a specific salt variety.',
                    ic_evidence_status='context_only',
                )
                continue
            if reference is None:
                result['display_status'] = 'Ingredient unclear' if status == 'ambiguous' else 'IC evidence unavailable'
                if status != 'unknown' or not reference_terms or term == 'baking soda':
                    continue
                suggestions = suggest_matches(term, reference_terms, match_threshold, limit=None)
                if not suggestions:
                    continue
                result['possible_matches'] = suggestions[:3]
                # Use an irritant among the candidates even when another variant
                # has a higher spelling similarity.
                selected = next(
                    (candidate for candidate in suggestions
                     if references_by_term[candidate['matched_term']]['irritation_rating'] in IRRITANT_RATINGS),
                    suggestions[0],
                )
                reference = references_by_term[selected['matched_term']]
                result.update(
                    status=reference['classification'],
                    ic_evidence_status='similar_reference_match',
                    applied_match=selected,
                )
            source_id = reference['source_id']
            rating = reference.get('irritation_rating', 'unrated_potential_concern')
            result.update({
                **{key: reference[key] for key in ('name', 'summary', 'review_status', 'reviewed_on')},
                'source_url': source_urls[source_id],
                'irritation_rating': rating,
                'display_status': reference.get('display_status') or RATING_LABELS[rating],
                'rating_source_url': source_urls[reference.get('rating_source_id', source_id)],
                'rating_basis': reference.get('rating_basis', 'This reference has no recorded source rating.'),
            })
        # Related IC entries are suggestions only. They never replace or alter a rating.
        # Run the semantic related-food check for every ingredient. Exact IC
        # evidence still controls its own rating; embeddings only surface
        # additional candidates for the relationship classifier to review.
        related_queries = [row['ingredient'] for row in results]
        if related_queries:
            reference_terms_by_id = {}
            for term, reference_id in dictionary['reference_terms'].items():
                if reference_id in references:
                    reference_terms_by_id.setdefault(reference_id, []).append(term)
            candidates = [
                {'candidate_id': 'ic:' + reference_id, 'name': reference['name'],
                 'source': 'ic_database', 'terms': sorted(set(reference_terms_by_id.get(reference_id, [])))}
                for reference_id, reference in references.items()
            ]
            try:
                related = find_related_foods(related_queries, candidates)
                by_id = {item['candidate_id']: item for item in candidates}
                for match in related:
                    candidate = by_id[match['candidate_id']]
                    reference_id = candidate['candidate_id'][3:]
                    row = next(row for row in results if row['ingredient'] == match['ingredient'])
                    # A direct IC match is already shown as the ingredient's
                    # own evidence, not as a related-food suggestion.
                    if reference_for(normalize(row['ingredient']), dictionary) == reference_id:
                        continue
                    reference = references[reference_id]
                    row.setdefault('related_ic_matches', []).append({
                        'name': reference['name'],
                        'display_status': reference.get('display_status') or RATING_LABELS[reference['irritation_rating']],
                        'irritation_rating': reference['irritation_rating'],
                        'rating_basis': reference['rating_basis'],
                        'source_url': source_urls[reference['rating_source_id']],
                        'relationship': match['relationship'],
                        'reason': match['reason'],
                        'confidence': match['confidence'],
                        'cosine_rank': match['cosine_rank'],
                        'similarity_score': match['similarity_score'],
                        'related_vote_share': match['related_vote_share'],
                        'classifier_neighbor_similarity': match['classifier_neighbor_similarity'],
                        'warning': 'This is a possible related IC entry. Its rating applies only to the named reference food.',
                    })
                    row['related_ic_matches'].sort(key=lambda item: item['similarity_score'], reverse=True)
            except ModelError:
                for row in results:
                    if row['ingredient'] in related_queries:
                        row['related_lookup_status'] = 'unavailable'
            else:
                for row in results:
                    if row['ingredient'] in related_queries:
                        row['related_lookup_status'] = 'checked'
    concerns = any(row.get('irritation_rating') in IRRITANT_RATINGS for row in results)
    incomplete = label_incomplete or not results or any(
        row['ic_evidence_status'] != 'reference_match' for row in results
    )
    if not results:
        assessment_status = 'no_ingredients'
        display_status = 'No ingredients to assess'
        message = 'No ingredients were available to assess. Check the package and enter its ingredient list manually.'
    elif concerns:
        assessment_status = 'bladder_unfriendly'
        display_status = 'Bladder unfriendly'
        message = 'At least one ingredient matched a possible bladder irritant.'
    elif label_incomplete or any('irritation_rating' in row or row['status'] == 'ambiguous' for row in results):
        assessment_status = 'try_and_report'
        display_status = 'Try it and tell us how you feel'
        message = 'No ingredient was flagged as an irritant. Personal tolerance can vary.'
    else:
        assessment_status = 'try_and_report'
        display_status = 'Try it and tell us how you feel'
        message = 'These ingredients have no applicable rating in the local IC database. Their bladder friendliness is unknown.'
    return {
        'assessment_status': assessment_status,
        'display_status': display_status,
        'concerns_found': concerns,
        'assessment_incomplete': incomplete,
        'message': message,
        'ingredients': results,
    }

