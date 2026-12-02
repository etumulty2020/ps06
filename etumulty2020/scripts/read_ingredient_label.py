"""Extract English ingredient-label text locally with macOS Vision."""
import json
import re
from pathlib import Path
import subprocess
import tempfile


def ingredient_text_only(text):
    """Return only OCR text after the Ingredient/Ingredients heading."""
    heading = re.search(r'\bingredients?\b\s*[:：–-]?\s*', text, re.I)
    if heading is None:
        raise ValueError('No Ingredient or Ingredients heading was found. Include that heading in the photo or type the list below.')
    ingredients = text[heading.end():].strip()
    if not ingredients:
        raise ValueError('No text was found after the Ingredients heading. Include the full list in the photo or type it below.')
    return ingredients


def read_label_photo(path):
    run = subprocess.run([
        'swift', '-module-cache-path', str(Path(tempfile.gettempdir()) / 'ic-food-swift-cache'),
        str(Path(__file__).with_suffix('.swift')), str(path),
    ], capture_output=True, text=True, check=True, timeout=180)
    payload = json.loads(run.stdout)
    if not isinstance(payload.get('text'), str) or not payload['text'].strip():
        raise ValueError('No text was readable. Take a closer photo of the ingredient list or type it below.')
    payload['text'] = ingredient_text_only(payload['text'])
    payload['needs_review'] = True
    return payload
