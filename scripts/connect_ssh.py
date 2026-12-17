#!/usr/bin/env python3
"""Agent-facing setup. Discover locally, then bind a verified, authorized target.

Never publishes, changes the SSH client configuration, or enrolls credentials.
The agent obtains any missing authorization through the user's own platform.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from urllib.parse import urlsplit

if __package__:
    from . import publish_ssh as client
else:
    import publish_ssh as client

release, require = client.release, client.require


def binding_name(project_root, project_id):
    root = project_root.resolve(strict=True)
    require(root.is_dir() and root != root.parent, 'Specify the current project directory')
    require(release.SLUG.fullmatch(project_id), 'Invalid project ID')
    return 'auto-' + release.digest(os.fsencode(root) + b'\0' + project_id.encode())[:32]


def alias_hints(host):
    """Only literal aliases for this site's hostname. No DNS, scans, or key access."""
    path = Path.home() / '.ssh' / 'config'
    if not host or path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        return []
    matches, names = set(), []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not re.match(r'^\s*(?:host|hostname|match|include)(?:\s|=)', line, re.I):
            continue
        try:
            words = shlex.split(line.replace('=', ' ', 1), comments=True)
        except ValueError:
            names = []
            continue
        if not words:
            continue
        keyword = words[0].lower()
        if keyword == 'host':
            names = [x for x in words[1:] if re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', x)]
        elif keyword in ('match', 'include'):
            names = []
        elif keyword == 'hostname' and len(words) == 2 and words[1].lower() == host.lower():
            matches.update(names)
    return sorted(matches)


def identity(args):
    meta = {}
    if args.package:
        require(args.package.is_dir() and not args.package.is_symlink(), 'Use a real package directory')
        meta = json.loads(release.regular(args.package, 'delivery.json').read_bytes())
        require(meta.get('schemaVersion') == 1 and meta.get('projectId'), 'Invalid delivery manifest')
    slug = args.project_id or meta.get('projectId')
    require(slug and slug == meta.get('projectId', slug), 'Missing or conflicting project ID')
    url = meta.get('baseUrl')
    if url:
        parts = urlsplit(url)
        require(parts.scheme in ('https', 'http') and parts.hostname and '@' not in parts.netloc
                and not parts.query and not parts.fragment and parts.path.endswith('/' + slug + '/'),
                'Invalid project URL in manifest')
        require(not args.public_url or args.public_url == url, 'Site differs from package. Resolve the target first.')
    return slug, url


def assert_matches(c, args, slug, url):
    require(c['projectId'] == slug and (not url or c['publicUrl'] == url),
            'Different project or URL. Existing binding was not changed.')
    for option, field in (('ssh_alias', 'sshAlias'), ('ssh_host', 'sshHost'), ('ssh_user', 'sshUser'),
                          ('identity_name', 'identityName'),
                          ('ssh_port', 'sshPort'), ('public_url', 'publicUrl'),
                          ('site_root', 'siteRoot'), ('releases_root', 'releasesRoot')):
        value = getattr(args, option)
        require(value is None or value == c.get(field), 'Conflicting ' + field + '. Verify the intended target.')


def target(args, slug):
    # A package can identify a project, but cannot authorize a destination.
    missing = [k for k in ('public_url', 'site_root', 'releases_root') if not getattr(args, k)]
    if not args.ssh_alias:
        if not args.ssh_host:
            missing.append('authorized_ssh_target')
        elif not args.ssh_user:
            missing.append('ssh_user')
    if missing:
        return None, missing
    c = dict(projectId=slug, publicUrl=args.public_url, siteRoot=args.site_root,
             releasesRoot=args.releases_root)
    if args.identity_name:
        c['identityName'] = args.identity_name
    if args.ssh_alias:
        _, values = client.ssh_settings(args.ssh_alias)
        if values['hostname'] == args.ssh_alias and not args.ssh_user:
            return None, ['confirmed_ssh_user']
        c.update(sshAlias=args.ssh_alias, sshHost=values['hostname'],
                 sshUser=values['user'], sshPort=int(values['port']))
    else:
        c.update(sshAlias=args.ssh_host, sshHost=args.ssh_host, sshUser=args.ssh_user,
                 sshPort=args.ssh_port if args.ssh_port is not None else 22, direct=True)
    return client.validate_profile(c), []


def connect(args):
    slug, url = identity(args)
    name = binding_name(args.project_root, slug)
    here = client.profile_path(name)
    for root in (args.project_root, args.package):
        if root is not None:
            require(not here.resolve().is_relative_to(root.resolve()),
                    'Personal profile must be outside the project and package')
    summary = dict(projectId=slug, profile=name)
    if os.path.lexists(here):
        c = client.load_profile(name)
        assert_matches(c, args, slug, url)
        if args.profile:
            require(client.load_profile(args.profile) == c, 'A different local profile is already bound')
        if args.action == 'discover':
            return dict(summary, state='bound', publicUrl=c['publicUrl'])
        return dict(summary, **client.run(c, 'check'))
    if args.action == 'discover':
        # Local hints are never login targets until the agent verifies the mapping.
        hostname = urlsplit(args.public_url or url or '').hostname
        return dict(summary, state='unbound', matchingAliases=alias_hints(hostname),
                    hasManifestUrl=bool(url))
    if args.profile:
        c = client.load_profile(args.profile)
    else:
        c, missing = target(args, slug)
        if missing:
            return dict(summary, state='needs_evidence', missing=missing)
    assert_matches(c, args, slug, url)
    if args.package:
        client.validate_package(args.package, c)
    # Only save after the account, server directories and URL agree. No upload.
    server = client.request(c)
    old = server['manifest']
    if old is None:
        client.check_vacant(c['publicUrl'])
    else:
        release.inventory(old, c)
        release.audit(c['publicUrl'], {'delivery.json': server['before'], 'index.html': old['web']['webSha256']})
    client.save_new(name, c)
    return dict(summary, state='bound', publicUrl=c['publicUrl'], first=old is None)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('discover', 'connect'))
    p.add_argument('--project-root', type=Path, required=True)
    p.add_argument('--package', type=Path)
    p.add_argument('--project-id', help='For setup before the first package exists')
    p.add_argument('--profile', help='Previously authorized local profile, if explicitly selected')
    p.add_argument('--ssh-alias')
    p.add_argument('--ssh-host')
    p.add_argument('--ssh-user')
    p.add_argument('--ssh-port', type=int)
    p.add_argument('--identity-name', help='Optional authorized key basename under the local SSH directory')
    p.add_argument('--public-url')
    p.add_argument('--site-root')
    p.add_argument('--releases-root')
    return p


if __name__ == '__main__':
    try:
        result = connect(parser().parse_args())
        print(json.dumps(result))
        sys.exit(2 if result['state'] == 'needs_evidence' else 0)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
        detail = 'SSH configuration or connection failed' if isinstance(exc, subprocess.SubprocessError) else str(exc)
        print('STOP:', detail, file=sys.stderr)
        sys.exit(1)
