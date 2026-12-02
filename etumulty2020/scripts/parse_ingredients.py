"""Conservative English label splitter; preserves raw text and parsing warnings."""
import re
from html import unescape


def _is_water_mineral_profile(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not re.fullmatch(r'(?:eau de source|spring water|mineral water)(?: [\w -]+)?', lines[0], re.I):
        return False
    mineral_row = r'[^,;]+?\s+[<>≤]?\s*\d+(?:[.,]\d+)?\s*mg\s*/\s*l'
    ph_row = r'pH\s+\d+(?:[.,]\d+)?'
    return (
        sum(bool(re.fullmatch(mineral_row, line, re.I)) for line in lines[1:]) >= 2
        and all(re.fullmatch(f'(?:{mineral_row}|{ph_row})', line, re.I) for line in lines[1:])
    )


def parse_label(text):
    if not isinstance(text, str):
        raise ValueError('Ingredient label must be text.')
    raw = text
    text = unescape(text)
    if _is_water_mineral_profile(text):
        return {
            'original_label': raw,
            'candidates': [],
            'warnings': ['The product record contains water mineral measurements. Verify the package for an ingredient list.'],
        }
    text = re.sub(r'^\s*ingredients\s*:\s*', '', text, flags=re.I)
    # Allergen statements are not additional ingredient lists.
    text = re.split(r'\b(?:may contain|contains allergens|allergen information)\b', text, maxsplit=1, flags=re.I)[0]
    warnings = []
    stack = []
    for character in text:
        if character in '([':
            stack.append(character)
        elif character in ')]':
            if not stack or stack.pop() != ( '(' if character == ')' else '['):
                warnings.append('Unbalanced ingredient grouping; verify the original label.')
    if stack:
        warnings.append('Unbalanced ingredient grouping; verify the original label.')
    if re.search(r'\b(?:and/or|or|less than|contains?\s+\d|\d.*%)\b', text, re.I):
        warnings.append('Amounts or alternative ingredients require label review.')
    # Only the outer ingredient names are assessed. Mask complete nested groups
    # before splitting so their commas/newlines cannot become extra ingredients.
    visible = []
    depth = 0
    grouped_text_excluded = False
    for character in text:
        if character in '([':
            if depth == 0:
                visible.append(' ')
            depth += 1
            grouped_text_excluded = True
        elif character in ')]':
            depth = max(0, depth - 1)
        elif depth == 0:
            visible.append(character)
    text = ''.join(visible)
    if grouped_text_excluded:
        warnings.append('Only top-level ingredients were checked; text inside parentheses or brackets was excluded.')
    candidates = []
    quantities = {}
    seen = set()
    upper_bound = None
    position = 0
    for part in re.split(r'[,;\n]', text):
        term = re.sub(r'\s+', ' ', part).strip().strip(' .:').strip()
        if not term or term in (',', ';'):
            continue
        limit = re.match(r'contains?\s+(?:less than\s+)?(\d+(?:\.\d+)?)\s*%(?:\s+or less)?\s+of\b\s*:?', term, re.I)
        if limit and float(limit[1]) <= 100:
            upper_bound = float(limit[1])
            term = term[limit.end():].strip()
        amount = re.fullmatch(r'(.*?)\s*([<≤]?)\s*(\d+(?:\.\d+)?)\s*(%|mg|g)(\s+per serving)?', term, re.I)
        disclosed = None
        if amount and (amount[4] == '%' or (amount[5] and not amount[2])):
            value = float(amount[3])
            if amount[4] != '%' or value <= 100:
                if amount[1]:
                    term = amount[1].strip()
                    disclosed = (
                        {'status': 'label_clue', 'upper_bound_percent': value}
                        if amount[2] and amount[4] == '%'
                        else {'status': 'disclosed', 'value': value, 'unit': amount[4].lower()}
                    )
        if not term:
            continue
        key = term.casefold()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(term)
        position += 1
        quantity = {'status': 'label_clue', 'label_position': position}
        if upper_bound is not None:
            quantity['upper_bound_percent'] = upper_bound
        if disclosed:
            quantity.update(disclosed)
        quantities[term] = quantity
    if not candidates:
        warnings.append('No ingredients available.')
    return {'original_label': raw, 'candidates': candidates, 'warnings': list(dict.fromkeys(warnings)),
            'quantities': quantities}
