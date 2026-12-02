"""Read barcodes from uploaded photos on macOS using Vision."""
import json
from pathlib import Path
import subprocess
import tempfile



def read_photos(photos):
    """Return detected barcode payloads for each photo using macOS Vision."""
    helper = Path(__file__).with_name('read_barcode_photos.swift')
    command = ['swift', '-module-cache-path', str(Path(tempfile.gettempdir()) / 'ic-food-swift-cache'),
               str(helper), *map(str, photos)]
    run = subprocess.run(command, text=True, capture_output=True, check=True, timeout=180)
    return [json.loads(line) for line in run.stdout.splitlines() if line.strip()]
