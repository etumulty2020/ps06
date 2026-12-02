"""Build a labeled starter set for calibrating semantic food-match decisions."""
import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from build_ic_database import ROOT, normalize


# These examples express the app's intended meaning of "related": a clear
# food family or preparation, not merely a shared broad category or ingredient.
CURATED_EXAMPLES = [
    {'query': 'espresso', 'candidate': 'Coffee', 'label': 'related',
     'relationship': 'preparation', 'source': 'project_example',
     'note': 'Espresso is a preparation of coffee.'},
    {'query': 'kosher dill pickle', 'candidate': 'Dill and sweet pickles', 'label': 'related',
     'relationship': 'food_family', 'source': 'project_example',
     'note': 'A kosher dill pickle is a pickle variety.'},
    {'query': 'dry roasted peanuts', 'candidate': 'Plain peanuts', 'label': 'related',
     'relationship': 'food_family', 'source': 'project_example',
     'note': 'Dry-roasted peanuts are a preparation of plain peanuts.'},
    {'query': 'peanut butter', 'candidate': 'peanuts', 'label': 'related',
     'relationship': 'ingredient_family', 'source': 'project_example',
     'note': 'Peanut butter is made primarily from peanuts.'},
    {'query': 'cold brew coffee', 'candidate': 'Coffee', 'label': 'related',
     'relationship': 'preparation', 'source': 'project_example',
     'note': 'Cold brew is a preparation of coffee.'},
    {'query': 'decaf coffee', 'candidate': 'Coffee', 'label': 'related',
     'relationship': 'variant', 'source': 'project_example',
     'note': 'Decaffeinated coffee remains a coffee product.'},
    {'query': 'almond butter', 'candidate': 'almonds', 'label': 'related',
     'relationship': 'ingredient_family', 'source': 'project_example',
     'note': 'Almond butter is made primarily from almonds.'},
    {'query': 'olive oil', 'candidate': 'olives', 'label': 'related',
     'relationship': 'ingredient_family', 'source': 'project_example',
     'note': 'Olive oil is produced from olives.'},
    {'query': 'apple juice', 'candidate': 'apples', 'label': 'related',
     'relationship': 'ingredient_family', 'source': 'project_example',
     'note': 'Apple juice is made from apples.'},
    {'query': 'gherkin pickle', 'candidate': 'pickles', 'label': 'related',
     'relationship': 'food_family', 'source': 'project_example',
     'note': 'A gherkin is a variety of pickle.'},
    {'query': 'peanuts', 'candidate': 'yeast', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'A peanut and yeast are different foods; embedding proximity alone is not a food relationship.'},
    {'query': 'dry roasted peanuts', 'candidate': 'yeast', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Roasting peanuts does not make them related to yeast.'},
    {'query': 'peanut butter', 'candidate': 'yeast', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanut butter and yeast are different foods.'},
    {'query': 'peanuts', 'candidate': 'sulfites', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanuts and sulfites are different foods; co-occurrence in a profile is not a relationship.'},
    {'query': 'peanuts', 'candidate': 'aspartame', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanuts and aspartame are different foods.'},
    {'query': 'peanuts', 'candidate': 'coffee', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanuts and coffee are different food families.'},
    {'query': 'peanut butter', 'candidate': 'carbonated water', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanut butter and carbonated water are different foods.'},
    {'query': 'sugar', 'candidate': 'yeast', 'label': 'unrelated',
     'relationship': 'cooccurrence_only', 'source': 'reviewed_hard_negative',
     'note': 'Sugar can occur alongside or feed yeast in recipes, but that alone does not make them related foods.'},
    {'query': 'salt', 'candidate': 'sulfites', 'label': 'unrelated',
     'relationship': 'cooccurrence_only', 'source': 'reviewed_hard_negative',
     'note': 'Both may occur in processed foods, but shared product occurrence is not a food relationship.'},
    {'query': 'salt', 'candidate': 'grapes', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Salt and grapes are different foods.'},
    {'query': 'salt', 'candidate': 'carbonated water', 'label': 'unrelated',
     'relationship': 'cooccurrence_only', 'source': 'reviewed_hard_negative',
     'note': 'Salt and carbonated water can appear in the same product but are not related foods.'},
    {'query': 'espresso', 'candidate': 'yeast', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Espresso and yeast are different foods.'},
    {'query': 'espresso', 'candidate': 'peanuts', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Espresso and peanuts are different food families.'},
    {'query': 'espresso', 'candidate': 'sulfites', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Espresso and sulfites are different foods.'},
    {'query': 'coffee', 'candidate': 'wild caught atlantic salmon', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Coffee and salmon are different food families.'},
    {'query': 'peanut butter', 'candidate': 'cabernet sauvignon', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Peanut butter and wine are different foods.'},
    {'query': 'sugar', 'candidate': 'citric acid', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Sugar and citric acid are distinct ingredients; embedding proximity is not a personal-history link.'},
    {'query': 'sugar', 'candidate': 'caramel color', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Sugar and caramel color are distinct ingredients.'},
    {'query': 'palm oil', 'candidate': 'coffee', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and coffee are different foods.'},
    {'query': 'palm oil', 'candidate': 'phosphoric acid', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and phosphoric acid are distinct ingredients.'},
    {'query': 'palm oil', 'candidate': 'potassium benzoate', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and potassium benzoate are distinct ingredients.'},
    {'query': 'palm oil', 'candidate': 'caffine', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and caffeine are distinct ingredients.'},
    {'query': 'palm oil', 'candidate': 'citric acid', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and citric acid are distinct ingredients.'},
    {'query': 'palm oil', 'candidate': 'natural flavors', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Palm oil and natural flavors are distinct ingredients.'},
    {'query': 'salt', 'candidate': 'potassium benzoate', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'profile_false_positive_hard_negative',
     'note': 'Salt and potassium benzoate are distinct ingredients.'},
    {'query': 'espresso', 'candidate': 'Soda', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Both are drinks, but a shared broad category is not enough.'},
    {'query': 'espresso', 'candidate': 'Quinoa', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Different food families.'},
    {'query': 'espresso', 'candidate': 'Liquid miso', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Different food families.'},
    {'query': 'espresso', 'candidate': 'Lard', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Different food families.'},
    {'query': 'espresso', 'candidate': 'Vanilla', 'label': 'unrelated',
     'relationship': 'different_food_family', 'source': 'reviewed_hard_negative',
     'note': 'Vanilla may flavor a coffee drink, but it is not a coffee preparation.'},
    {'query': 'espresso', 'candidate': 'to protect taste', 'label': 'unrelated',
     'relationship': 'non_food_text', 'source': 'reviewed_hard_negative',
     'note': 'A phrase accidentally saved as a diary ingredient; it is not a food.'},
]

# User-reviewed grocery foods that are intentionally not related. Keep these
# as negative examples even when their names or embedding vectors are similar.
GROCERY_HARD_NEGATIVE_PAIRS = [
    ('Granny Smith apple', 'canned sardines'),
    ('Banana', 'Dijon mustard'),
    ('Blueberries', 'ground beef'),
    ('Strawberries', 'dry lentils'),
    ('Raspberries', 'frozen hash browns'),
    ('Blackberries', 'cottage cheese'),
    ('Green grapes', 'canned green chiles'),
    ('Watermelon', 'turkey bacon'),
    ('Cantaloupe', 'horseradish'),
    ('Honeydew', 'canned black beans'),
    ('Pineapple', 'shredded wheat cereal'),
    ('Mango', 'sauerkraut'),
    ('Kiwi', 'elbow macaroni'),
    ('Pear', 'frozen chicken nuggets'),
    ('Peach', 'canned artichoke hearts'),
    ('Plum', 'barbecue sauce'),
    ('Nectarine', 'feta cheese'),
    ('Clementine', 'flank steak'),
    ('Grapefruit', 'instant mashed potatoes'),
    ('Lemon', 'pumpernickel bread'),
    ('Lime', 'cream of mushroom soup'),
    ('Cherries', 'Italian sausage'),
    ('Pomegranate', 'fish sticks'),
    ('Papaya', 'corned beef'),
    ('Dried apricots', 'mozzarella sticks'),
    ('Raisins', 'canned clams'),
    ('Prunes', 'ranch dressing'),
    ('Dates', 'tater tots'),
    ('Unsweetened applesauce', 'frozen edamame'),
    ('Cranberries', 'basmati rice'),
    ('Broccoli', 'English muffins'),
    ('Cauliflower', 'canned peaches'),
    ('Brussels sprouts', 'chunky peanut butter'),
    ('Green cabbage', 'canned crabmeat'),
    ('Red cabbage', 'pancake mix'),
    ('Kale', 'hot dog buns'),
    ('Baby spinach', 'yellow cornmeal'),
    ('Romaine lettuce', 'rolled oats'),
    ('Iceberg lettuce', 'sweetened condensed milk'),
    ('Arugula', 'frozen potstickers'),
    ('Collard greens', 'marinara sauce'),
    ('Swiss chard', 'canned chicken breast'),
    ('Celery', 'shredded coconut'),
    ('Radishes', 'mozzarella cheese'),
    ('Carrots', 'rye crispbread'),
    ('Parsnips', 'turkey pepperoni'),
    ('Turnips', 'guacamole'),
    ('Beets', 'oyster crackers'),
    ('Sweet potatoes', 'canned bamboo shoots'),
    ('Russet potatoes', 'smoked almonds'),
    ('Red bell pepper', 'instant grits'),
    ('Poblano pepper', 'ricotta cheese'),
    ('Jalapeños', 'farfalle'),
    ('Cucumbers', 'breakfast sausage'),
    ('Zucchini', 'canned mackerel'),
    ('Yellow squash', 'bagels'),
    ('Butternut squash', 'deli roast beef'),
    ('Acorn squash', 'chili crisp'),
    ('Eggplant', 'Swiss cheese'),
    ('Grape tomatoes', 'pumpkin seeds'),
    ('Tomatillos', 'brown rice'),
    ('Avocado', 'canned corned beef hash'),
    ('Green beans', 'whole-wheat pita'),
    ('Snap peas', 'sour cream'),
    ('Asparagus', 'corn flakes'),
    ('Fresh okra', 'sliced provolone'),
    ('Leeks', 'flour tortillas'),
    ('Yellow onion', 'shelled pistachios'),
    ('Garlic', 'frozen blueberries'),
    ('Ginger root', 'canned lima beans'),
    ('Fresh dill', 'black-eyed peas'),
    ('Fresh rosemary', 'mung bean sprouts'),
    ('Cilantro', 'canned water chestnuts'),
    ('Button mushrooms', 'kefir'),
    ('Frozen peas', 'egg roll wrappers'),
    ('Frozen corn', 'plain Greek yogurt'),
    ('Ground turkey', 'dried figs'),
    ('Pork chops', 'plain rice cakes'),
    ('Chicken thighs', 'wheat germ'),
    ('Lamb chops', 'dill pickles'),
    ('Beef stew meat', 'sunflower butter'),
    ('Bone-in ham', 'silken tofu'),
    ('Bologna', 'frozen spinach'),
    ('Salami', 'canned pumpkin'),
    ('Pastrami', 'oat bran'),
    ('Hot dogs', 'dried split peas'),
    ('Salmon fillets', 'panko breadcrumbs'),
    ('Tilapia fillets', 'cottage fries'),
    ('Raw shrimp', 'rye flour'),
    ('Smoked trout', 'canned hominy'),
    ('Canned tuna', 'dried porcini mushrooms'),
    ('Anchovies', 'whole-grain waffles'),
    ('Eggs', 'canned jackfruit'),
    ('Cheddar cheese', 'pickled beets'),
    ('Cream cheese', 'frozen lima beans'),
    ('Parmesan cheese', 'roasted seaweed'),
    ('Hummus', 'canned pears'),
    ('Refried beans', 'sesame bagel chips'),
    ('Red kidney beans', 'evaporated milk'),
    ('Quinoa', 'cocktail onions'),
]


def build_examples(dictionary_path=None, reference_path=None):
    dictionary_path = Path(dictionary_path or ROOT / 'database/ingredient_dictionary.sqlite3')
    reference_path = Path(reference_path or ROOT / 'database/ic_reference.sqlite3')
    with closing(sqlite3.connect(dictionary_path)) as db:
        db.row_factory = sqlite3.Row
        ingredients = {row['id']: dict(row) for row in db.execute('SELECT * FROM ingredients')}
        aliases = defaultdict(list)
        for row in db.execute('SELECT term, ingredient_id FROM aliases ORDER BY term'):
            aliases[row['ingredient_id']].append(row['term'])
        reference_terms = list(db.execute('SELECT term, reference_id FROM reference_terms ORDER BY term'))

    with closing(sqlite3.connect(reference_path)) as db:
        db.row_factory = sqlite3.Row
        references = {row['id']: dict(row) for row in db.execute('SELECT id, name FROM ic_references')}

    by_identity_references = defaultdict(set)
    direct_terms_by_reference = defaultdict(set)
    for row in reference_terms:
        term, reference_id = row['term'], row['reference_id']
        direct_terms_by_reference[reference_id].add(term)
        identity = next((identity for identity, terms in aliases.items() if term in terms), None)
        if identity:
            by_identity_references[identity].add(reference_id)

    examples = {}

    def add(query, candidate, label, relationship, source, note):
        query, candidate = str(query).strip(), str(candidate).strip()
        if not query or not candidate or normalize(query) == normalize(candidate):
            return
        key = tuple(sorted((normalize(query), normalize(candidate))))
        row = {
            'query': query, 'candidate': candidate, 'label': label,
            'relationship': relationship, 'source': source, 'note': note,
        }
        if key in examples and examples[key]['label'] != label:
            raise ValueError(f'Conflicting labels for {query!r} and {candidate!r}.')
        examples.setdefault(key, row)

    # Approved aliases are reliable same-ingredient positives.
    for identity, terms in aliases.items():
        ingredient = ingredients[identity]
        canonical = ingredient['name']
        note = f"Terms share approved ingredient identity {identity}."
        for term in terms:
            add(term, canonical, 'related', 'alias_equivalent', 'shared_alias_group', note)

    # Link every exact label term and unambiguous alias to its named IC entry.
    for reference_id, reference in references.items():
        terms = set(direct_terms_by_reference.get(reference_id, ()))
        for identity, linked_ids in by_identity_references.items():
            if linked_ids == {reference_id}:
                terms.update(aliases[identity])
        for term in sorted(terms):
            add(term, reference['name'], 'related', 'same_ic_entry', 'shared_reference_link',
                f"Term is explicitly linked to IC reference {reference_id}.")

    for example in CURATED_EXAMPLES:
        add(**example)

    for query, candidate in GROCERY_HARD_NEGATIVE_PAIRS:
        add(query, candidate, 'unrelated', 'different_food_family',
            'user_reviewed_grocery_hard_negative',
            'User-labeled grocery foods from different food families; not a related-food pair.')

    return sorted(examples.values(), key=lambda row: (row['label'], normalize(row['query']), normalize(row['candidate'])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'database/semantic_match_examples.jsonl')
    args = parser.parse_args()
    examples = build_examples()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in examples))
    counts = defaultdict(int)
    for row in examples:
        counts[row['label']] += 1
    print(f'Wrote {len(examples)} examples ({counts["related"]} related, {counts["unrelated"]} unrelated) to {args.output}')


if __name__ == '__main__':
    main()
