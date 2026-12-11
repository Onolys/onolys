#!/usr/bin/env python3
"""Validate explicit release target bundles and derive the staging Hosting target.

Staging and eval always run isolated (STAGING_GCP_PROJECT / EVAL_GCP_PROJECT required; each role reads only its own
prefixed variables). No cloud commands or credentials are used here.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from hosting_release import HOSTING_TARGET, STAGING_SITE, staging_policy

STAGING_TARGET = 'app-staging'
FIREBASE_PREFIX = {'staging': 'STAGING_ISOLATED_VITE_FIREBASE_', 'eval': 'EVAL_VITE_FIREBASE_'}


def validate(role: str, env: dict[str, str]) -> None:
    prefix = role.upper()
    project = env.get(f'{prefix}_GCP_PROJECT', '')
    if project != f'onolys-{role}':
        raise ValueError(f'{prefix}_GCP_PROJECT must be onolys-{role}')
    values = {field: env.get(f'{prefix}_{field}', '') for field in ('WIF_PROVIDER', 'DEPLOYER_SA', 'HOSTING_SITE')}
    missing = [f'{prefix}_{field}' for field, value in values.items() if not value]
    if missing:
        raise ValueError('Active isolated target requires ' + ', '.join(missing))
    if not re.fullmatch(r'projects/[0-9]+/locations/global/workloadIdentityPools/[a-z0-9-]+/providers/[a-z0-9-]+', values['WIF_PROVIDER']):
        raise ValueError(f'{prefix}_WIF_PROVIDER must be a full workload identity provider resource name')
    if not re.fullmatch(r'[a-z][a-z0-9-]*@' + re.escape(project) + r'\.iam\.gserviceaccount\.com', values['DEPLOYER_SA']):
        raise ValueError(f'{prefix}_DEPLOYER_SA must belong to {project}')
    # Each role signs in through its own project's Firebase web app.
    firebase = FIREBASE_PREFIX[role]
    for field in ('API_KEY', 'AUTH_DOMAIN', 'APP_ID'):
        value = env.get(f'{firebase}{field}', '')
        if not value or any(char.isspace() for char in value):
            raise ValueError(f'{firebase}{field} is required for isolated {role}')
    if env[f'{firebase}AUTH_DOMAIN'] != f'onolys-{role}.firebaseapp.com':
        raise ValueError(f'Isolated {role} must use its own Firebase auth domain')
    if not re.fullmatch(r'1:[0-9]+:web:[a-z0-9]+', env[f'{firebase}APP_ID']):
        raise ValueError(f'Isolated {role} needs its own Firebase web app ID')
    site = values['HOSTING_SITE']
    if role == 'staging' and site != STAGING_SITE:
        raise ValueError(f'STAGING_HOSTING_SITE must be {STAGING_SITE} (the supported callback origin)')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,28}[a-z0-9]', site):
        raise ValueError(f'{prefix}_HOSTING_SITE must name a new isolated Firebase Hosting site')


def configure_staging_hosting(config: Path, project: str, site: str, voice_origin: str) -> None:
    """Derive the staging Hosting target from the prod `app` entry in this job's checkout.

    Staging shares the prod header policy exactly. Only the `/v1/**` Cloud Run service, the voice origin in the CSP and
    the site mapping (written to the job's `.firebaserc`) differ.
    """
    data = json.loads(config.read_text())
    entries = [data['hosting']] if isinstance(data['hosting'], dict) else data['hosting']
    if any(item.get('target') == STAGING_TARGET for item in entries):
        raise ValueError(f'{config} must not define {STAGING_TARGET}; it is derived from {HOSTING_TARGET}')
    prod, = (item for item in entries if item.get('target') == HOSTING_TARGET)
    staging = staging_policy(prod, voice_origin)
    staging['target'] = STAGING_TARGET
    data['hosting'] = [*entries, staging]
    config.write_text(json.dumps(data, indent=2) + '\n')
    rc = config.parent / '.firebaserc'
    mapping = json.loads(rc.read_text()) if rc.exists() else {}
    mapping.setdefault('targets', {}).setdefault(project, {}).setdefault('hosting', {})[STAGING_TARGET] = [site]
    rc.write_text(json.dumps(mapping, indent=2) + '\n')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('staging')
    sub.add_parser('eval')
    hosting = sub.add_parser('staging-hosting')
    hosting.add_argument('config', type=Path)
    hosting.add_argument('project')
    hosting.add_argument('site')
    hosting.add_argument('voice_origin')
    args = parser.parse_args()
    try:
        if args.command == 'staging-hosting':
            configure_staging_hosting(args.config, args.project, args.site, args.voice_origin)
        else:
            validate(args.command, dict(os.environ))
    except (ValueError, OSError) as exc:
        print(f'Invalid release target: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
