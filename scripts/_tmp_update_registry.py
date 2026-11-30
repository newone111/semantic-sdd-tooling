import sys

import yaml

REG_PATH = '/home/gotcha/repos/Arish-v5/contracts/epic-2.6/registry.yaml'

try:
    with open(REG_PATH) as f:
        reg = yaml.safe_load(f)
except (OSError, yaml.YAMLError) as exc:
    print(f'Failed to read registry: {exc}', file=sys.stderr)
    sys.exit(1)

for e in reg['entries']:
    if e['id'] == 'F15-06':
        e['status'] = 'IMPLEMENTED'
        e['evidence'] = '.evidence/epic-2.6/v15/R15-103/'
    if e['id'] in ('F15-02', 'F15-03'):
        e['status'] = 'IMPLEMENTED'
        e['evidence'] = '.evidence/epic-2.6/v15/R15-100/'

try:
    with open(REG_PATH, 'w') as f:
        yaml.dump(reg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
except OSError as exc:
    print(f'Failed to write registry: {exc}', file=sys.stderr)
    sys.exit(1)

print('Registry updated: F15-02, F15-03, F15-06 -> IMPLEMENTED')

try:
    with open(REG_PATH) as f:
        reg2 = yaml.safe_load(f)
except (OSError, yaml.YAMLError) as exc:
    print(f'Failed to verify registry: {exc}', file=sys.stderr)
    sys.exit(1)

for e in reg2['entries']:
    if e['id'] in ('F15-02', 'F15-03', 'F15-06'):
        print(f"  {e['id']}: status={e['status']}")
