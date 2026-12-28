#!/usr/bin/env python3
# Build receipt.json for the Guardian-01 baseline container run.

import json
import os
import platform
import re
import sys
from pathlib import Path

out = Path(sys.argv[1] if len(sys.argv) > 1 else '/out')
base_image = os.environ.get('BASE_IMAGE', 'see Dockerfile')


def parse(path):
    text = (out / path).read_text(encoding='utf-8')

    def grab(pattern):
        m = re.search(pattern, text, re.M)
        if not m:
            raise SystemExit('could not find ' + pattern + ' in ' + path)
        return int(m.group(1))

    return {
        'evaluated': grab(r'^Total records\s*:\s*(\d+)'),
        'passed': grab(r'^Passed\s*:\s*(\d+)'),
        'vetoed': grab(r'^Failed\s*:\s*(\d+)'),
    }


try:
    import importlib.metadata as md
    jsonschema_version = md.version('jsonschema')
except Exception:
    jsonschema_version = 'unknown'

receipt = {
    'source_commit': 'db726794ad33c1922e08c02eaaf6e62cc3ab27d9',
    'source_tag': 'v1.0.1-eval-2026-01-10',
    'source_checksums_verified': os.environ.get('SRC_OK', 'unknown') == 'true',
    'base_image': base_image,
    'python': platform.python_version(),
    'jsonschema': jsonschema_version,
    'tagged_input_baseline': {
        **parse('baseline_574.txt'),
        'exit': int(os.environ.get('A_EXIT', '-1')),
        'note': 'reproducible result for the committed tagged inputs',
    },
    'historical_count_reconstruction': {
        **parse('reconstruction_558.txt'),
        'exit': int(os.environ.get('B_EXIT', '-1')),
        'note': 'reconstruction only; requires a 3-record normalized golden file; NOT the tagged-input result',
    },
}

(out / 'receipt.json').write_text(json.dumps(receipt, indent=2) + chr(10), encoding='utf-8')
print(json.dumps(receipt, indent=2))