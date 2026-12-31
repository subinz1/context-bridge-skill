#!/usr/bin/env python3
"""Capture or compare local Git metadata for a session handoff."""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

CONFLICTS = {'DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'}
GIT_REPOSITORY_ENV = (
    'GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR', 'GIT_PREFIX',
    'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_NAMESPACE',
    'GIT_CEILING_DIRECTORIES',
)


class SnapshotError(Exception):
    pass


def git(path, *args, required=True):
    env = os.environ.copy()
    for name in GIT_REPOSITORY_ENV:
        env.pop(name, None)
    try:
        result = subprocess.run(
            ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-C',
             str(path), *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, env=env,
        )
    except OSError as exc:
        raise SnapshotError('Git or the requested directory is unavailable') from exc
    if result.returncode and required:
        raise SnapshotError('Git could not read the requested working tree')
    return result.stdout if result.returncode == 0 else None


def git_text(path, *args, required=True):
    result = git(path, *args, required=required)
    if result is None:
        return None
    text = os.fsdecode(result)
    return text[:-1] if text.endswith('\n') else text


def snapshot(path, include_paths=False):
    directory = Path(path).expanduser().resolve()
    inside = git_text(directory, 'rev-parse', '--is-inside-work-tree')
    if inside != 'true':
        raise SnapshotError('The requested path is not a Git working tree')
    root = git_text(directory, 'rev-parse', '--show-toplevel')
    head = git_text(directory, 'rev-parse', '--verify', '--quiet', 'HEAD', required=False)
    branch = git_text(directory, 'symbolic-ref', '--short', '-q', 'HEAD', required=False)
    upstream = git_text(directory, 'rev-parse', '--abbrev-ref', '--symbolic-full-name',
                        '@{upstream}', required=False)
    counts = {'staged': 0, 'unstaged': 0, 'untracked': 0, 'conflicted': 0}
    paths = []
    records = git(directory, 'status', '--porcelain=v1', '-z', '--untracked-files=all').split(b'\0')
    index = 0
    while index < len(records) and records[index]:
        record = records[index]
        if len(record) < 4 or record[2:3] != b' ':
            raise SnapshotError('Git returned an unrecognized status record')
        status = record[:2].decode('ascii', errors='replace')
        item = {'status': status, 'path': os.fsdecode(record[3:])}
        if status == '??':
            counts['untracked'] += 1
        else:
            counts['staged'] += int(status[0] != ' ')
            counts['unstaged'] += int(status[1] != ' ')
            counts['conflicted'] += int(status in CONFLICTS)
        if 'R' in status or 'C' in status:
            index += 1
            if index >= len(records) or not records[index]:
                raise SnapshotError('Git returned an incomplete rename record')
            item['original_path'] = os.fsdecode(records[index])
        if include_paths:
            paths.append(item)
        index += 1
    ahead = behind = None
    if head is not None and upstream is not None:
        distance = git_text(directory, 'rev-list', '--left-right', '--count',
                            'HEAD...@{upstream}', required=False)
        if distance:
            parts = distance.split()
            if len(parts) == 2 and all(part.isdigit() for part in parts):
                ahead, behind = map(int, parts)
    result = {'path': root, 'branch': branch, 'head': head, 'upstream': upstream,
              'ahead': ahead, 'behind': behind, 'counts': counts}
    if include_paths:
        result['paths'] = paths
    return result


def capture(paths, include_paths=False):
    repositories = []
    for path in paths:
        try:
            repositories.append(snapshot(path, include_paths))
        except (SnapshotError, OSError) as exc:
            repositories.append({'path': str(path), 'error': str(exc)})
    return {'format_version': 1, 'captured_at': datetime.now(timezone.utc).isoformat(),
            'repositories': repositories,
            'note': 'Local metadata only; remote status and file contents are not verified.'}


def compare(checkpoint, paths=None):
    if not isinstance(checkpoint, dict) or checkpoint.get('format_version') != 1:
        raise ValueError('Unsupported or invalid checkpoint format')
    saved = checkpoint.get('repositories')
    if not isinstance(saved, list) or not saved or not all(
            isinstance(repo, dict) and isinstance(repo.get('path'), str) for repo in saved):
        raise ValueError('Checkpoint must contain repository paths')
    for repo in saved:
        if 'error' in repo:
            continue
        counts = repo.get('counts')
        if not all(key in repo for key in ('branch', 'head', 'upstream', 'ahead', 'behind')) or \
                not isinstance(counts, dict) or not all(
                    type(counts.get(key)) is int and counts[key] >= 0
                    for key in ('staged', 'unstaged', 'untracked', 'conflicted')):
            raise ValueError('Checkpoint is missing repository metadata')
        if 'paths' in repo and not isinstance(repo['paths'], list):
            raise ValueError('Checkpoint has invalid path metadata')
    if paths is not None and len(paths) != len(saved):
        raise ValueError('Provide one --repo for every saved repository, in order')
    results = []
    for index, old in enumerate(saved):
        path = paths[index] if paths is not None else old['path']
        if 'error' in old:
            results.append({'path': path, 'error': 'Saved repository state was unavailable'})
            continue
        try:
            current = snapshot(path, include_paths='paths' in old)
        except (SnapshotError, OSError) as exc:
            results.append({'path': path, 'error': str(exc)})
            continue
        fields = ('branch', 'head', 'upstream', 'ahead', 'behind', 'counts', 'paths')
        changes = {field: {'before': old.get(field), 'after': current.get(field)}
                   for field in fields if old.get(field) != current.get(field)}
        results.append({'path': current['path'], 'metadata_changes': changes})
    return {'format_version': 1, 'compared_at': datetime.now(timezone.utc).isoformat(),
            'repositories': results,
            'note': 'Matching metadata or counts do not prove files or contents are unchanged; '
                    'remote status and test results are not verified.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    save = commands.add_parser('capture', help='print local repository metadata as JSON')
    save.add_argument('--repo', action='append', help='working tree path; repeat for multiple repositories')
    save.add_argument('--include-paths', action='store_true', help='include changed filenames')
    check = commands.add_parser('compare', help='compare a saved checkpoint to current local metadata')
    check.add_argument('checkpoint', help='path to a capture JSON file')
    check.add_argument('--repo', action='append', help='replacement repository path, in saved order')
    args = parser.parse_args(argv)
    try:
        if args.command == 'capture':
            result = capture(args.repo or ['.'], args.include_paths)
        else:
            with open(args.checkpoint, encoding='utf-8') as source:
                result = compare(json.load(source), args.repo)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f'Cannot process checkpoint: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 1 if any('error' in repo for repo in result['repositories']) else 0


if __name__ == '__main__':
    sys.exit(main())
