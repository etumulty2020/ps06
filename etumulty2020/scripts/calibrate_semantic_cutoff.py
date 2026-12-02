"""Calibrate the local cosine cutoff from labeled semantic match examples."""
from collections import Counter
import json
from pathlib import Path

from build_ic_database import ROOT
from ollama_model import EMBEDDING_MODEL, EMBEDDING_QUERY_PREFIX, _cosine_similarity, _embed_texts

TARGET_RECALL = 0.98


def calibrate(examples_path=None):
    examples_path = Path(examples_path or ROOT / 'database/semantic_match_examples.jsonl')
    rows = [json.loads(line) for line in examples_path.read_text().splitlines() if line.strip()]
    counts = Counter(row['label'] for row in rows)
    if not counts['related'] or not counts['unrelated']:
        raise ValueError('Cutoff calibration needs both related and unrelated examples.')

    query_texts = list(dict.fromkeys(EMBEDDING_QUERY_PREFIX + row['query'] for row in rows))
    candidate_texts = list(dict.fromkeys(row['candidate'] for row in rows))
    texts = list(dict.fromkeys([*query_texts, *candidate_texts]))
    vectors = dict(zip(texts, _embed_texts(texts)))
    for row in rows:
        query_vector = vectors[EMBEDDING_QUERY_PREFIX + row['query']]
        row['score'] = _cosine_similarity(query_vector, vectors[row['candidate']])

    unique_scores = sorted({row['score'] for row in rows})
    thresholds = [(left + right) / 2 for left, right in zip(unique_scores, unique_scores[1:])]
    thresholds = [0.0, *thresholds, 1.0]
    evaluations = []
    for threshold in thresholds:
        tp = sum(row['label'] == 'related' and row['score'] >= threshold for row in rows)
        fn = counts['related'] - tp
        tn = sum(row['label'] == 'unrelated' and row['score'] < threshold for row in rows)
        fp = counts['unrelated'] - tn
        recall = tp / counts['related']
        specificity = tn / counts['unrelated']
        evaluations.append({
            'threshold': threshold,
            'true_related': tp, 'missed_related': fn,
            'true_unrelated': tn, 'false_related': fp,
            'recall': recall, 'specificity': specificity,
            'balanced_accuracy': (recall + specificity) / 2,
        })

    # This cutoff now retrieves a shortlist for a separate classifier. Favor
    # recall so a valid relation such as espresso/coffee reaches that classifier.
    eligible = [item for item in evaluations if item['recall'] >= TARGET_RECALL]
    best = max(eligible, key=lambda item: item['threshold'])
    best['threshold'] = round(best['threshold'], 6)
    best['recall'] = round(best['recall'], 6)
    best['specificity'] = round(best['specificity'], 6)
    best['balanced_accuracy'] = round(best['balanced_accuracy'], 6)
    return {
        'embedding_model': EMBEDDING_MODEL,
        'query_prefix': EMBEDDING_QUERY_PREFIX,
        'threshold': best['threshold'],
        'method': f'Highest shortlist cutoff that retains at least {TARGET_RECALL:.0%} recall on labeled related pairs.',
        'examples_file': str(examples_path.relative_to(ROOT)) if examples_path.is_relative_to(ROOT) else str(examples_path),
        'example_counts': dict(counts),
        'calibration_metrics': best,
        'limitation': 'Provisional high-recall shortlist cutoff. The pair classifier makes the final relationship decision; labeled examples are not a broad food ontology.',
    }


def main():
    output = ROOT / 'database/semantic_match_threshold.json'
    result = calibrate()
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(f"Wrote cutoff {result['threshold']:.6f} to {output}")
    print('Metrics:', json.dumps(result['calibration_metrics'], sort_keys=True))


if __name__ == '__main__':
    main()
