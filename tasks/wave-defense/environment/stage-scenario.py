import hashlib
import json
from pathlib import Path

world = Path('/var/game/world')
overlay = json.loads((world / 'overlay.json').read_text())
assert overlay['engine'] == '2.0.77'
target = world / 'scenario'
for entry in overlay['copy']:
    data = (Path('/opt/factorio/server/data') / entry['from']).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry['sha256'], entry['from']
    path = target / entry['to']
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as output:
        output.write(data)
for edit in overlay['edits']:
    path = target / edit['file']
    text = path.read_text()
    assert text.count(edit['old']) == 1, edit['file']
    path.write_text(text.replace(edit['old'], edit['new']))
