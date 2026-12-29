"""Check syntax, duplicate JSON keys and whitespace without new tools or imports."""
from ast import parse
from json import loads
from pathlib import Path


def unique(pairs):
    result = {}
    for key, value in pairs:
        assert key not in result, f'duplicate JSON key: {key}'
        result[key] = value
    return result


paths = set(Path('custom_components/running_log').rglob('*')) | set(Path('tests').rglob('*')) | {Path('hacs.json')}
for path in sorted(paths):
    if path.suffix not in {'.py', '.json', '.yaml'} or not path.is_file():
        continue
    source = path.read_text(encoding='utf-8')
    assert source.endswith('\n'), f'{path}: missing final newline'
    for row, line in enumerate(source.splitlines(), 1):
        assert line.rstrip() == line and '\t' not in line, f'{path}:{row}: unexpected whitespace'
    if path.suffix == '.py':
        parse(source, filename=str(path))
    if path.suffix == '.json':
        loads(source, object_pairs_hook=unique)
print('Focused Python/JSON/YAML source checks passed')
