#!/usr/bin/env python3
"""Restore keycloak + keycloak-postgres services to docker-compose.yml."""
import yaml

COMPOSE_PATH = '/home/gotcha/repos/Arish-v5/docker-compose.yml'

with open(COMPOSE_PATH) as f:
    data = yaml.safe_load(f)

if 'services' not in data:
    data['services'] = {}

# keycloak-postgres
data['services']['keycloak-postgres'] = {
    'image': 'postgres:16-alpine',
    'container_name': 'arish_keycloak_db',
    'restart': 'unless-stopped',
    'environment': {
        'POSTGRES_DB': 'keycloak',
        'POSTGRES_USER': '${KEYCLOAK_DB_USER}',
        'POSTGRES_PASSWORD': '${KEYCLOAK_DB_PASSWORD}',
    },
    'volumes': ['keycloak-pgdata:/var/lib/postgresql/data'],
    'networks': ['arish-v5'],
    'healthcheck': {
        'test': ['CMD-SHELL', 'pg_isready -U ${KEYCLOAK_DB_USER} -d keycloak'],
        'interval': '10s',
        'timeout': '5s',
        'retries': 5,
    },
    'deploy': {'resources': {'limits': {'memory': '256M'}}},
}

# keycloak
data['services']['keycloak'] = {
    'image': 'quay.io/keycloak/keycloak:${KEYCLOAK_IMAGE_VERSION}',
    'container_name': 'arish_keycloak',
    'restart': 'unless-stopped',
    'command': 'start-dev --import-realm',
    'environment': {
        'KC_DB': 'postgres',
        'KC_DB_URL': 'jdbc:postgresql://keycloak-postgres:5432/keycloak',
        'KC_DB_USERNAME': '${KEYCLOAK_DB_USER}',
        'KC_DB_PASSWORD': '${KEYCLOAK_DB_PASSWORD}',
        'KC_HOSTNAME': '${KEYCLOAK_HOSTNAME:-localhost}',
        'KC_HTTP_ENABLED': 'true',
        'KC_PROXY_HEADERS': 'xforwarded',
        'KC_HEALTH_ENABLED': 'true',
        'KEYCLOAK_ADMIN': '${KEYCLOAK_BOOTSTRAP_ADMIN_USER}',
        'KEYCLOAK_ADMIN_PASSWORD': '${KEYCLOAK_BOOTSTRAP_ADMIN_PASSWORD}',
    },
    'ports': ['${KEYCLOAK_PORT:-8091}:8080'],
    'volumes': [
        './docker/keycloak/arish-realm.json:/opt/keycloak/data/import/arish-realm.json:ro',
    ],
    'depends_on': {
        'keycloak-postgres': {'condition': 'service_healthy'},
    },
    'networks': ['arish-v5'],
    'healthcheck': {
        'test': [
            'CMD', 'bash', '-c',
            "exec 3<>/dev/tcp/localhost/9000 && "
            "printf 'GET /health/ready HTTP/1.1\\r\\nHost: localhost\\r\\n\\r\\n' >&3 && "
            "grep -q '200' <&3",
        ],
        'interval': '15s',
        'timeout': '10s',
        'retries': 10,
        'start_period': '30s',
    },
    'deploy': {'resources': {'limits': {'memory': '1G'}}},
}

# Ensure volume
if 'volumes' not in data:
    data['volumes'] = {}
data['volumes']['keycloak-pgdata'] = None

with open(COMPOSE_PATH, 'w') as f:
    yaml.dump(data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

print('OK: keycloak + keycloak-postgres added to docker-compose.yml')
