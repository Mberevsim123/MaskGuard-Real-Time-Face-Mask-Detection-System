#!/usr/bin/env python3
"""Set missing production variables for a linked Railway service."""
import argparse
import json
import secrets
import subprocess
import sys
from urllib.parse import urlsplit


def railway(*args, input_text=None):
    try:
        return subprocess.run(
            ['railway', *args], input=input_text, text=True, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ).stdout
    except FileNotFoundError:
        sys.exit('Railway CLI not found. Install it and run railway login and railway link first.')
    except subprocess.CalledProcessError as exc:
        sys.exit(f'Railway command failed: {exc.stderr.strip() or "check your login and linked service"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service', required=True, help='Railway service name or ID')
    parser.add_argument('--environment', required=True, help='Railway environment name or ID')
    parser.add_argument('--domain', help='Public HTTPS hostname, e.g. app.up.railway.app')
    args = parser.parse_args()
    target = ['--service', args.service, '--environment', args.environment]
    try:
        existing = json.loads(railway('variable', 'list', *target, '--json'))
    except json.JSONDecodeError:
        sys.exit('Could not read Railway variables as JSON; update the Railway CLI and try again.')
    if not isinstance(existing, dict):
        sys.exit('Unexpected Railway variable response; no variables were changed.')

    domain = args.domain
    needs_domain = not existing.get('DJANGO_ALLOWED_HOSTS') or not existing.get('DJANGO_CSRF_TRUSTED_ORIGINS')
    if needs_domain and not domain:
        if not sys.stdin.isatty():
            sys.exit('Provide --domain with the public Railway hostname.')
        domain = input('Public Railway hostname (e.g. app.up.railway.app): ').strip()
    if domain:
        parsed = urlsplit('https://' + domain)
        if not parsed.hostname or parsed.netloc != domain or parsed.path or parsed.query or parsed.fragment:
            sys.exit('Use a hostname only for --domain, without https://, a path, or a port.')
        if parsed.port is not None:
            sys.exit('Use a hostname only for --domain, without a port.')

    defaults = {
        'MASKGUARD_DATA_DIR': '/data',
        'DJANGO_DEBUG': 'false',
        'DJANGO_SECRET_KEY': secrets.token_urlsafe(64),
        'ALLOW_REGISTRATION': 'false',
    }
    if domain:
        defaults.update(DJANGO_ALLOWED_HOSTS=domain, DJANGO_CSRF_TRUSTED_ORIGINS='https://' + domain)
    for key, value in defaults.items():
        if existing.get(key):
            print(f'{key}: already set; preserved')
            continue
        # stdin avoids exposing the generated secret in the command line.
        railway('variable', 'set', key, '--stdin', '--skip-deploys', *target, input_text=value)
        print(f'{key}: set')
    print('\nAttach a Railway volume at /data, enable Wait for CI, and apply the staged changes or redeploy.')
    print('Existing variables were preserved. Configure additional hostnames and external API credentials as needed.')


if __name__ == '__main__':
    main()
