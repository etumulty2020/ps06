"""Assess a product record or manually entered ingredient label."""
from datetime import datetime, timezone

from check_ingredients import check
from parse_ingredients import parse_label
from food_diary import review_history


def assess_label(label, database=None, *, match_threshold=50, diary_database=None, barcode=None, food=None, dictionary_database=None):
    if dictionary_database is None and database is not None:
        from pathlib import Path
        dictionary_database = Path(database).with_name('ingredient_dictionary.sqlite3')
    parsed = parse_label(label)
    assessment = check(parsed['candidates'], database, label_incomplete=bool(parsed['warnings']),
                       match_threshold=match_threshold, dictionary_database=dictionary_database)
    quantities = parsed.pop('quantities', {})
    for row in assessment['ingredients']:
        quantity = quantities.get(row['ingredient'], {'status': 'unknown'})
        row['quantity_evidence'] = quantity
        if row.get('irritation_rating') == 'context_dependent' and (
            row['ingredient'].casefold() == 'salt'
            or row.get('display_status') == 'Depends on amount'
            or 'amount' in row.get('rating_basis', '').lower()
        ):
            if quantity['status'] == 'disclosed':
                row['quantity_note'] = 'Amount disclosed. The IC reference gives no numeric cutoff.'
            elif 'upper_bound_percent' in quantity:
                row['quantity_note'] = 'The label gives an upper bound. The exact amount is unknown.'
            else:
                row['quantity_note'] = 'The exact amount is unknown.'
    history = review_history([row['ingredient'] for row in assessment['ingredients']],
                             barcode=barcode, food=food, database=diary_database,
                             dictionary_database=dictionary_database)
    for row in assessment['ingredients']:
        row['personal_history'] = history['ingredients'][row['ingredient']]
    personal_concern = history['product']['symptoms'] > 0 or any(
        counts['symptoms'] > 0 for counts in history['ingredients'].values())
    # Only a reviewed example pair can elevate an embedding suggestion into a
    # personal-history warning. Neighbor-voted matches remain possible links.
    related_concern = any(match['counts']['symptoms'] > 0 and match.get('confidence') == 'labeled_pair'
                          for matches in history.get('related_ingredients', {}).values() for match in matches)
    possible_related_history = any(history.get('related_ingredients', {}).values())
    history['has_symptom_reports'] = personal_concern or related_concern
    history['message'] = (
        'You logged symptoms after this product or meals containing these ingredients. '
        'Meal reports cannot identify which ingredient caused symptoms.' if personal_concern else
        'Your past reactions are shown separately from the IC reference guidance. '
        'Previous tolerance does not guarantee the same response next time.' if
        any(sum(c.values()) for c in [history['product'], *history['ingredients'].values()]) else
        'No matching reactions yet in your personal database.')
    if related_concern and not personal_concern:
        history['message'] = 'Symptoms were recorded with a related food. This is not an exact or approved-alias match.'
    elif possible_related_history and not personal_concern:
        history['message'] = ('Possible similar foods appear in your diary, but these matches are not confirmed '
                              'strong enough to count as a personal-history warning.')
    # A matching tolerated product record or positive history for every
    # ingredient personalizes the overall result. Keep the shared IC ratings
    # visible per ingredient; a general rating does not erase lived history.
    ingredients = assessment['ingredients']
    all_personally_tolerated = bool(ingredients) and all(
        history['ingredients'].get(row['ingredient'], {}).get('tolerated', 0) > 0
        and history['ingredients'].get(row['ingredient'], {}).get('symptoms', 0) == 0
        and history['ingredients'].get(row['ingredient'], {}).get('unsure', 0) == 0
        and any(match.get('match_type') in {'exact', 'approved_alias'}
                for match in history.get('matches', {}).get(row['ingredient'], []))
        for row in ingredients
    )
    personally_tolerated_product = (
        history['product'].get('tolerated', 0) > 0
        and history['product'].get('symptoms', 0) == 0
        and history['product'].get('unsure', 0) == 0
    )
    if ((personally_tolerated_product or all_personally_tolerated)
            and not personal_concern and not related_concern):
        assessment.update(
            assessment_status='bladder_friendly',
            display_status='Bladder friendly for this profile',
            message=('Your personal history records this product as tolerated.' if personally_tolerated_product
                     else 'Your personal history records each listed ingredient as tolerated.')
                    + (' The shared IC ratings and possible related-food links remain visible below. '
                       'A prior “felt fine” report is not a guarantee and cannot identify which ingredient mattered.'),
        )
    return {**parsed, 'assessment': assessment, 'personal_review': history,
            'review_status': 'Use caution — symptoms in your history' if personal_concern
            else 'Use caution — related food in your history' if related_concern
            else assessment['display_status']}

def assess_product(barcode, product, database=None, *, match_threshold=50, diary_database=None, dictionary_database=None):
    common = {'barcode': barcode, 'source': 'Open Food Facts',
        'source_url': f'https://world.openfoodfacts.org/product/{barcode}',
        'retrieved_at': datetime.now(timezone.utc).isoformat(),
        'requires_package_confirmation': True}
    if product is None:
        return {**common, 'lookup_status': 'not_found',
                **assess_label('', database, match_threshold=match_threshold,
                               diary_database=diary_database, barcode=barcode, dictionary_database=dictionary_database)}
    label = product.get('ingredients_text_en')
    if not isinstance(label, str) or not label.strip():
        label = product.get('ingredients_text', '') if product.get('lang') == 'en' else ''
    if not isinstance(label, str):
        label = ''
    return {**common, 'lookup_status': 'found', 'product_name': product.get('product_name_en') or product.get('product_name'),
        'brands': product.get('brands'), 'product_last_modified': product.get('last_modified_t'),
        'unprocessed_label': product.get('ingredients_text'),
        **assess_label(label, database, match_threshold=match_threshold,
                       diary_database=diary_database, barcode=barcode, dictionary_database=dictionary_database)}
