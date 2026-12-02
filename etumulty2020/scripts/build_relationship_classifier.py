"""Build the small local related-food classifier from labeled examples."""
import argparse
from pathlib import Path

from build_ic_database import ROOT
from relationship_classifier import train_classifier


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--examples', type=Path, default=ROOT / 'database/semantic_match_examples.jsonl')
    parser.add_argument('--output', type=Path, default=ROOT / 'database/semantic_relationship_classifier.json')
    args = parser.parse_args()
    model = train_classifier(args.examples, args.output)
    counts = model['example_counts']
    print(f"Built classifier from {sum(counts.values())} labeled pairs "
          f"({counts['related']} related, {counts['unrelated']} unrelated).")
    print(f'Saved model to {args.output}')


if __name__ == '__main__':
    main()
