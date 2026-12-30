#!/usr/bin/python3 -I
"""Installed by an administrator, never executed from the checked-out release."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time

ROOT = Path('/opt/iplusplus-releases')
LEGACY = Path('/opt/iplusplus-club')
CURRENT = ROOT / 'current'
PENDING = ROOT / 'pending'
BLOCKED = ROOT / 'blocked'
APP = 'iplusplus-club.service'
REPO = 'Moonhalf383/ipphomepage'
SHA = re.compile('[0-9a-f]{40}')


def output(*args):
    return sp.check_output(args, text=True).strip()


def api(path):
    url = f'https://api.github.com/repos/{REPO}/{path}'
    return json.loads(output('curl', '-fsS', '--max-time', '25', url))


def head():
    sha = api('git/ref/heads/main')['object']['sha']
    if not SHA.fullmatch(sha):
        raise ValueError('invalid main SHA')
    return sha


def passed(sha):
    runs = api('actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1')['workflow_runs']
    if not runs:
        return False
    run = runs[0]
    print('CI', run['id'], run['head_sha'], run['status'], run['conclusion'], flush=True)
    return (run['head_sha'] == sha and run['head_branch'] == 'main'
            and run['event'] == 'push' and run['head_repository']['full_name'] == REPO
            and run['path'] == '.github/workflows/ci.yml'
            and run['status'] == 'completed' and run['conclusion'] == 'success')


def build(sha):
    stage = ROOT / '.build'
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    shutil.chown(stage, user='ippbuild', group='ippbuild')
    # No root commands, production credentials or database access in npm hooks.
    sp.run(['systemd-run', '--wait', '--collect', '--pipe', '--unit=ipp-build',
            '--uid=ippbuild', '--working-directory=' + str(stage),
            '-p', 'ProtectSystem=strict', '-p', 'ProtectHome=yes', '-p', 'PrivateTmp=yes',
            '-p', 'NoNewPrivileges=yes', '-p', 'PrivateDevices=yes', '-p', 'KillMode=control-group',
            '-p', 'ReadWritePaths=' + str(stage), '-p', 'CacheDirectory=ipp-build',
            '-p', 'RuntimeMaxSec=12min', '-p', 'MemoryMax=2G', '-p', 'Nice=10',
            '--setenv=HOME=/var/cache/ipp-build', '--setenv=SHARP_IGNORE_GLOBAL_LIBVIPS=1',
            '/bin/bash', '-euo', 'pipefail', '-c', '''
        umask 022
        curl -fsS --max-time 120 "$1" | tar xz --strip-components=1 --no-same-owner
        npm ci --no-audit --no-fund
        npm run build
        test -s dist/index.html && test -s node_modules/tsx/dist/cli.mjs || exit 1
        test -s server/index.ts
    ''', 'build', f'https://codeload.github.com/{REPO}/tar.gz/{sha}'], check=True)
    sp.run(['chown', '-hRP', 'root:root', stage], check=True)
    sp.run(['chmod', '-R', 'go-w', stage], check=True)
    stage.rename(ROOT / sha)


def link(path, target):
    temp = path.with_suffix('.next')
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    temp.replace(path)


def restart(target):
    link(CURRENT, target)
    sp.run(['systemctl', 'reset-failed', APP], check=False)
    sp.run(['systemctl', 'restart', APP], check=True)
    for _ in range(30):
        time.sleep(1)
        try:
            pid = output('systemctl', 'show', '-p', 'MainPID', '--value', APP)
            if Path(f'/proc/{pid}/cwd').resolve() != target:
                continue
            body = output('curl', '-fs', '--max-time', '2', 'http://127.0.0.1:3001/api/health')
            if json.loads(body).get('ok') is True and output('curl', '-fs', '--max-time', '2',
                                                            'http://127.0.0.1:3001/'):
                print('healthy', target, flush=True)
                return
        except (sp.CalledProcessError, ValueError, OSError):
            continue
    raise RuntimeError(f'health check failed: {target}')


def recover():
    previous = PENDING.readlink()
    print('rolling back to', previous, flush=True)
    restart(previous)
    PENDING.unlink()


def activate(target):
    previous = CURRENT.readlink()
    sp.run(['systemctl', 'start', 'iplusplus-club-backup.service'], check=True)
    link(PENDING, previous)
    try:
        restart(target)
    except BaseException:
        BLOCKED.write_text(target.name)
        recover()
        raise
    PENDING.unlink()
    link(ROOT / 'previous', previous)
    BLOCKED.unlink(missing_ok=True)


def deploy():
    sha = head()
    target = ROOT / sha
    if CURRENT.readlink() == target or (BLOCKED.exists() and BLOCKED.read_text() == sha):
        return
    if not passed(sha):
        return
    if not target.exists():
        build(sha)
    if head() != sha or not passed(sha):
        print('main or CI changed during build; skipping')
        return
    activate(target)
    releases = sorted((p for p in ROOT.iterdir() if SHA.fullmatch(p.name)),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    for path in releases[3:]:
        if path not in (target, (ROOT / 'previous').readlink()):
            shutil.rmtree(path)


if __name__ == '__main__':
    with (ROOT / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if PENDING.is_symlink():
            recover()
        elif sys.argv[1:] == ['rollback']:
            previous = (ROOT / 'previous').readlink()
            if previous != LEGACY and not (previous.parent == ROOT and SHA.fullmatch(previous.name)):
                raise ValueError('invalid rollback target')
            if not previous.is_dir():
                raise FileNotFoundError(previous)
            activate(previous)
        elif len(sys.argv) == 1:
            deploy()
        else:
            sys.exit('usage: iplusplus-deploy [rollback]')
