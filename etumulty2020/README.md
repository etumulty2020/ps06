# IC Food App

The IC Food App is a local website for checking packaged-food ingredients and recording personal reactions. Python 3.10+ is required. Semantic related-food matching, a core app feature, requires Ollama and the `snowflake-arctic-embed:22m` model; no API key is needed. Exact-name and approved-alias checks still work without Ollama, but semantic suggestions will be unavailable. Barcode product records come from Open Food Facts. Ingredient and barcode photos are read locally on the Mac.

## Repository files for review

The following files make up the app's source code, interface, and shared data. The shared SQLite files contain reference data or model vectors; personal diary databases are kept separately in `database/private/` and are not uploaded.

### Project and interface

| File | Purpose and why it is included |
| --- | --- |
| `README.md` | Describes the app, setup, behavior, limitations, and data sources. |
| `.gitignore` | Excludes private diary databases and local environment files from Git. |
| `ui-preview/index.html` | Provides the browser interface for ingredient checks and reaction logging. |

### Application code

| File | Purpose and why it is included |
| --- | --- |
| `scripts/serve_ui.py` | Runs the local web server and connects the interface to the app's backend. |
| `scripts/assess_product.py` | Combines product and ingredient evidence into an assessment. |
| `scripts/fetch_product.py` | Retrieves product records from Open Food Facts. |
| `scripts/scan_barcode_photos.py` | Coordinates barcode reading from uploaded photos. |
| `scripts/read_barcode_photos.swift` | Implements local macOS barcode recognition. |
| `scripts/read_ingredient_label.py` | Runs local text recognition on ingredient-label photos. |
| `scripts/read_ingredient_label.swift` | Implements local macOS ingredient-label text recognition. |
| `scripts/parse_ingredients.py` | Extracts ingredient names from product-label text. |
| `scripts/check_ingredients.py` | Matches ingredients against the shared IC references. |
| `scripts/ingredient_identity.py` | Normalizes ingredient names for consistent matching. |
| `scripts/ingredient_dictionary.py` | Reads shared ingredient identities, aliases, and label bindings. |
| `scripts/food_diary.py` | Reads and saves reaction entries in the selected local diary. |
| `scripts/profiles.py` | Creates and selects separate local diary profiles. |
| `scripts/suggest_ingredients.py` | Finds related-food candidates for an ingredient check. |
| `scripts/ollama_model.py` | Uses Ollama embeddings for semantic retrieval of related foods. |
| `scripts/relationship_classifier.py` | Classifies retrieved query-and-candidate pairs as related or unrelated. |
| `scripts/build_ic_database.py` | Builds the shared IC reference database and ingredient dictionary from source data. |
| `scripts/build_ingredient_dictionary.py` | Builds the shared ingredient dictionary. |
| `scripts/build_ic_embeddings.py` | Creates the vectors used for semantic retrieval. |
| `scripts/build_semantic_match_examples.py` | Prepares labeled examples for classifier training. |
| `scripts/calibrate_semantic_cutoff.py` | Calculates the semantic retrieval cutoff from labeled examples. |
| `scripts/build_relationship_classifier.py` | Trains and saves the relationship classifier. |

### Shared data and database schemas

| File | Purpose and why it is included |
| --- | --- |
| `database/README.md` | Documents the IC data sources, matching rules, and database update process. |
| `database/schema.sql` | Defines the IC reference database structure and constraints. |
| `database/food_diary_schema.sql` | Defines the schema used when local diary databases are created. |
| `database/ingredient_dictionary_schema.sql` | Defines the shared ingredient dictionary structure. |
| `database/ic_seed.json` | Editable source data for IC references, ratings, and matching terms. |
| `database/ingredient_catalog.json` | Provides ingredient names, aliases, definitions, and source links. |
| `database/ingredient_dictionary_seed.json` | Provides reviewed alias groups and label-to-reference bindings. |
| `database/semantic_match_examples.jsonl` | Supplies labeled examples for building the relationship classifier. |
| `database/semantic_match_threshold.json` | Stores the cutoff used when retrieving semantic matches. |
| `database/semantic_relationship_classifier.json` | Stores the built classifier used to check related-food candidates. |
| `database/ic_reference.sqlite3` | Built shared IC reference database used by the app at runtime. |
| `database/ingredient_dictionary.sqlite3` | Built shared dictionary used for ingredient identity and alias matching. |
| `database/ic_embeddings.sqlite3` | Precomputed shared vectors used for related-food retrieval. |



## Results

Outputs include the original label, candidate ingredient names, parsing warnings, source attribution, retrieval time, and the IC checker results. Always confirm the product and ingredients against the package: product records may be outdated or incomplete. Missing products and unavailable English labels produce incomplete assessments. Network failures produce an explicit error and unsuccessful exit status, never a reassuring assessment.

The parser splits English labels on top-level commas, semicolons, and newlines. It returns only higher-level ingredient names, excluding all text inside parentheses or square brackets, including nested groups. It does not translate labels, infer missing ingredients, understand every label grammar, or treat unknown ingredients as safe. Amount qualifiers and alternatives may remain unresolved. It excludes trailing “may contain” cross-contact statements from ingredient matching. Full allergen checking is outside this app's scope. Language selection relies on provider metadata: even a field labeled English can contain another language or nutrition text. Verify the original label; unsupported text remains unresolved.

For example, `enriched wheat flour (flour, niacin, iron), sugar` returns only `enriched wheat flour` and `sugar`. The full original label remains available for review. The assessment notes that grouped text was excluded; subingredients and amounts inside those groups are not checked or saved as separate diary ingredients.

The checker uses exact names and aliases first. For unresolved ingredient names, it can show close spelling matches and semantic related-food suggestions. The result shows the matched reference and its evidence so the user can review it.

Ingredient results record disclosed percentages or weights per serving outside grouping parentheses/brackets, label order and percentage limits, or an unknown quantity. The local IC references give qualitative amount guidance; the app presents quantity evidence for the user to review.

The product reads **Bladder unfriendly** if any ingredient is flagged as an irritant. It reads **Try it and tell us how you feel** if no irritants are flagged and the checker finds a database match, an ambiguous ingredient, or a label warning. A usable ingredient list with no applicable ratings also shows **Try it and tell us how you feel**, while individual unknown ingredients retain **IC evidence unavailable**. Missing evidence does not establish bladder friendliness. Personal tolerance can vary.

A local website supports barcode-photo uploads, manual ingredient entry, ingredient-photo text recognition, and reaction logging. Barcode input currently accepts GTIN-8, UPC-A, EAN-13, and GTIN-14 with checksum validation; UPC-E expansion is not supported.

### Ingredient entry and photo fallback

The website has a manual ingredient field and an optional food name. Checking a label reads both the IC reference database and the separate personal diary. If barcode reading or lookup fails, or no usable ingredient list is available, the website prompts for an ingredient-list photo. The “Read ingredient photo” button is also available at any time.

English text is extracted locally using macOS Vision. The ingredient-photo reader keeps only text after the first whole-word Ingredient or Ingredients heading (case insensitive), excluding the heading and any preceding package text. If that heading or the following text is missing, it asks for a clearer photo or manual entry instead of returning the entire image text. Review the extracted text, remove unrelated package text, and correct mistakes before choosing **Check ingredients**. Desktop browsers offer a file picker. The server and Vision reader run on the Mac. Photos are temporary and are not sent to an external text-reading service.

### Shared ingredient dictionary, IC references, and personal diaries

- `database/ingredient_dictionary.sqlite3` contains shared ingredient identities, approved aliases, and label-to-reference bindings. It contains no IC ratings, related-food links, or private reactions.
- `database/ic_reference.sqlite3` contains sourced IC reference guidance and ratings. Ingredient aliases and identities are stored in the separate dictionary.
- `database/private/profiles/erin.sqlite3`, `olivia.sqlite3`, and `megan.sqlite3` are three independent personal diary databases, excluded from Git.

Use the Erin, Olivia, and Megan buttons at the top of the website to switch profiles without logging in. The browser remembers your selection. Every scan, manual check, and saved reaction uses the selected profile; switching clears the previous results and reaction form so they are not mistaken for the new person's history. The IC reference database is shared. Each review includes a separate personal-history table showing exact, approved-alias, and cosine-cutoff related-food suggestions with recorded reaction counts. Unknown ingredients still show Not in history. The personal-history table lists ingredients only; it does not include a food-title row. Saving a reaction updates the visible table immediately. These are local profile selectors, not authentication or access controls.

Starting the website creates all three empty diaries if missing and preserves existing entries. Previous entries in the older single-user diary are not automatically assigned to a person.

Every website barcode and manual-label assessment reads the IC references and the selected profile’s diary. Exact barcode history is checked for barcode reviews, and ingredient history uses exact names and approved aliases from the shared dictionary. The local embedding cutoff can suggest related IC entries and diary foods; these are displayed separately, retain the original record, and do not transfer ratings or merge reaction counts. Related diary matches can add a caution when symptoms were reported. Tolerated meals do not override reference concerns. The website initializes all three profile diaries on startup.

## Food diary

Log how you felt after eating in the website with `tolerated`, `symptoms`, or `unsure`. Add the food, ingredients, portion, notes, and date so the entry can contribute to later ingredient checks.

Use the reaction form in the website to save a diary entry to the selected profile.

Diary entries are stored locally in separate profile databases excluded from Git.

Diary matching uses exact normalized names and approved aliases. A meal logged under two synonymous names is counted once. Original diary names remain unchanged. Related-food matches stay separate from equivalent-ingredient counts. Whole-meal reports can suggest patterns, but cannot identify the cause of symptoms or predict your next reaction.

## Data and attribution

| Source or tool | How it is used |
| --- | --- |
| [Open Food Facts API](https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/) and [product database](https://world.openfoodfacts.org) | Provides barcode-based product names and ingredient labels. Database reuse is subject to the [ODbL](https://opendatacommons.org/licenses/odbl/1-0/); individual contents may have separate licensing. No product images are downloaded or cached. The app uses the documented v3.6 product endpoint and follows its API requirements. |
| [NIDDK dietary guidance for IC](https://www.niddk.nih.gov/health-information/urologic-diseases/interstitial-cystitis-bladder-pain-syndrome/eating-diet-nutrition) | Provides general dietary guidance and examples of possible IC triggers used in the reference database. |
| [Interstitial Cystitis Network 2025 IC Food List](https://www.icnetwork.org/wp-content/uploads/2025/01/2025foodlist.pdf) | Provides food-specific categories, preparations, and guidance used in the reference database. Source pages are recorded with the entries. |
| FDA ingredient references: [Types of Food Ingredients](https://www.fda.gov/food/food-additives-and-gras-ingredients-information-consumers/types-food-ingredients), [high-intensity sweeteners](https://www.fda.gov/food/food-additives-petitions/high-intensity-sweeteners), [acacia gum](https://hfpappexternal.fda.gov/scripts/Fdcc/?id=ACACIAGUM&set=FoodSubstances), [coconut oil](https://hfpappexternal.fda.gov/scripts/fdcc/index.cfm?id=COCONUTOIL&set=FoodSubstances), [malic acid](https://hfpappexternal.fda.gov/scripts/fdcc/index.cfm?id=MALICACID&set=FoodSubstances), [maltodextrin](https://hfpappexternal.fda.gov/scripts/fdcc/index.cfm?id=MALTODEXTRIN&set=FoodSubstances), [spirulina GRAS notice](https://hfpappexternal.fda.gov/scripts/fdcc/index.cfm?id=127&set=GRASNotices), [native whey protein GRAS notice](https://www.fda.gov/media/98672/download), and [rebaudioside M GRAS response](https://www.fda.gov/media/131903/download?attachment=) | Supports selected ingredient identity descriptions in `database/ingredient_catalog.json`, including food substances, additives, and sweeteners. |
| [Codex Standard for Aqueous Coconut Products](https://www.fao.org/input/download/standards/10401/CXS_240e.pdf) and [FSSAI fruit and vegetable product standard](https://www.fssai.gov.in/upload/uploadfiles/files/Chapter%202_3_Fruit_Vegetable_products.pdf) | Sources linked to coconut ingredient identity descriptions in `database/ingredient_catalog.json`. |
| [Snowflake Arctic Embed](https://huggingface.co/Snowflake/snowflake-arctic-embed-xs), served through [Ollama's `snowflake-arctic-embed:22m` package](https://ollama.com/library/snowflake-arctic-embed:22m) | Generates local text embeddings for semantic related-food retrieval. |
| [Ollama](https://ollama.com/) and its [embedding documentation](https://github.com/ollama/ollama/blob/main/docs/capabilities/embeddings.mdx) | Runs the embedding model locally for semantic matching. |
| [Apple Vision framework](https://developer.apple.com/documentation/vision), including [text recognition](https://developer.apple.com/documentation/vision/recognizing-text-in-images) and [barcode detection](https://developer.apple.com/documentation/vision/detectbarcodesrequest) | Provides on-device text and barcode recognition for uploaded label and barcode photos on macOS. |
| [OpenAI ChatGPT](https://chatgpt.com/) and [Codex](https://openai.com/codex/) | Used for software development, debugging, documentation, and project-writing assistance. |
| [Google Vids voiceover guidance](https://support.google.com/a/users/answer/14907575) | Google Vids voiceover was used for narration in the final project presentation. |

See the [IC database guide](database/README.md) for source review details, matching rules, and database update instructions.

## Verify

```sh
python3 -m unittest discover -s tests -v
```

Tests use controlled service responses and deterministic fake embeddings, so they do not require internet access or a running Ollama model. Live product coverage, Ollama behavior, and camera behavior require separate trials.

## Local photo upload interface

Start the website from this project folder:

```bash
python3 scripts/serve_ui.py
```

Open http://127.0.0.1:8765. The app reads a barcode photo with macOS Vision, retrieves the live Open Food Facts record, and displays the IC checker’s product status and ingredient results. Image processing stays on the Mac. The detected barcode is sent to Open Food Facts. Uploaded photos are removed after reading. Leave the local server running while using the website.

The sample buttons show example results. Uploaded photos run through the live checker. Leave the Terminal server running while using the website.

## Maintaining the ingredient dictionary

Run `python3 scripts/build_ic_database.py` to rebuild both the IC references and the shared dictionary. Rebuilds never modify personal diaries. To rebuild only the dictionary, use `python3 scripts/build_ingredient_dictionary.py`.

The dictionary combines descriptive aliases in `database/ingredient_catalog.json`, label-to-reference bindings in `database/ic_seed.json`, and approved alias groups in `database/ingredient_dictionary_seed.json`. It does not store related-food groups. Sharing a reference rating does not make two terms aliases: fresh and frozen salmon remain separate identities even though the IC guide gives them the same rating.

Add genuinely interchangeable names to an approved alias group. Conflicting alias assignments cause the build to fail. IC ratings remain sourced to reference entries. The embedding model does not create aliases or modify ratings.

### Related-food lookup

Semantic related-food matching is a core app feature and requires Ollama running locally with the `snowflake-arctic-embed:22m` model available. Download the model with `ollama pull snowflake-arctic-embed:22m`. Exact names and approved aliases are checked first. For other terms, the embedding model retrieves a high-recall shortlist from precomputed IC reference embeddings and the selected profile's saved ingredient names. A separate lightweight, example-based classifier then checks each query/candidate pair before it can count as related or affect the personal-history caution status. The IC vectors are stored in `database/ic_embeddings.sqlite3`; labeled classifier pairs and their vectors are stored in `database/semantic_relationship_classifier.json`.

Related candidates are displayed in descending cosine-similarity order. The UI labels cosine as a retrieval score and shows the separate classifier result; cosine alone does not mean the foods are related.

The labeled set is in `database/semantic_match_examples.jsonl`. It combines approved aliases and IC links as positive examples with curated food-family/preparation examples, 100 user-labeled grocery-food negatives, and profile-specific false-positive examples. The current set has 342 related and 131 unrelated pairs, so the classifier remains an initial safeguard, not a validated general-purpose food ontology. Add reviewed positive and negative pairs when new false positives or missed relationships are found. Rebuild the examples, cutoff, and classifier with `python3 scripts/build_semantic_match_examples.py`, `PYTHONPATH=scripts python3 scripts/calibrate_semantic_cutoff.py`, and `PYTHONPATH=scripts python3 scripts/build_relationship_classifier.py`. Exact-name and approved-alias matching still works if Ollama is unavailable, but semantic related-food matching does not.
