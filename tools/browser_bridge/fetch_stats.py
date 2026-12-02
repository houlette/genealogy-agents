#!/usr/bin/env python3
"""Measure a site's bot check or rate limit from the bridge's fetch log.

The daemon writes one JSON line per browser request to
scratch/bridge/fetch-log.jsonl (time, agent, site, request, duration,
outcome, and whether the reply was a block page such as FamilySearch's
"Pardon Our Interruption"). This tool reads it and prints, for each site:

- the requests by day and outcome;
- each block episode (blocked replies less than --gap minutes apart): when
  it began, how many fetches went before it in the last 5, 15, 30 and 60
  minutes and since the previous episode, and how long until the next
  successful fetch (an upper limit on how long the block lasted);
- the most fetches seen in any 5, 15 and 60 minutes with no block, which is
  a lower limit on any rate limit.

    python3 tools/browser_bridge/fetch_stats.py                  # the fetch log
    python3 tools/browser_bridge/fetch_stats.py --backfill       # also the image fetches in older daemon logs
    python3 tools/browser_bridge/fetch_stats.py --site familysearch --all
    python3 tools/browser_bridge/fetch_stats.py --backfill --html-as-block   # old bare HTML replies as blocks

"Fetches" are image and file downloads (/download_fs, /download_file);
--all counts every browser request (navigation, scripts, screenshots).
The daemon logs before 2 December 2026 hold only FamilySearch download_fs
lines, so --backfill adds those alone. One site's numbers are only as good
as the log: requests made outside the bridge, or by the site's own viewer
while a page loads, are not counted.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
DEFAULT_LOG = os.path.join(ROOT, 'scratch', 'bridge', 'fetch-log.jsonl')
FETCH_PATHS = ('/download_fs', '/download_file')
BLOCK = re.compile(r'pardon our interruption|too many requests|access denied|captcha|unusual traffic', re.I)

SAVED = re.compile(r'^(\d\d:\d\d:\d\d) download_fs: (\S+) saved image (\S+) .* by fetch, (\d+) bytes')
FAILED = re.compile(r'^(\d\d:\d\d:\d\d) download_fs: fetch failed for (\S+) image (\S+): (.*)')
LOGNAME = re.compile(r'daemon-(\d{4}-\d\d-\d\d)(?:-(\d\d)(\d\d))?')


def read_log(path):
    recs = []
    if not os.path.exists(path):
        return recs
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    recs.append(json.loads(line))
                except ValueError:
                    pass
    return recs


def backfill(log_dir):
    """Records for the download_fs lines of dated daemon logs. Lines carry
    only a clock time, so the date comes from the file name and moves on a
    day each time the clock goes backwards."""
    recs = []
    for path in sorted(glob.glob(os.path.join(log_dir, 'daemon-*.log'))):
        m = LOGNAME.search(os.path.basename(path))
        if not m:
            continue
        day = dt.date.fromisoformat(m.group(1))
        last = None
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                sm, fm = SAVED.match(line), FAILED.match(line)
                hit = sm or fm
                if not hit:
                    continue
                clock = dt.time.fromisoformat(hit.group(1))
                if last is not None and clock < last:
                    day += dt.timedelta(days=1)
                last = clock
                when = dt.datetime.combine(day, clock).astimezone()
                rec = {'ts': when.strftime('%Y-%m-%dT%H:%M:%S%z'), 't': when.timestamp(), 'path': '/download_fs',
                       'site': 'familysearch', 'agent': hit.group(2), 'image': hit.group(3), 'source': os.path.basename(path)}
                if sm:
                    rec.update(outcome='ok', blocked=False, size=int(sm.group(4)))
                else:
                    blocked = bool(BLOCK.search(fm.group(4)))
                    # Before 2 December 2026 the log often kept only 'returned 200
                    # text/html', without the page: probably the bot check, not shown.
                    html = not blocked and 'text/html' in fm.group(4)
                    rec.update(outcome='blocked' if blocked else 'html reply' if html else 'error',
                               blocked=blocked, error=fm.group(4)[:200])
                recs.append(rec)
    return recs


def site_key(rec):
    return (rec.get('site') or rec.get('host') or 'unknown').split(',')[0]


def fmt(t):
    return dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')


def max_clean_window(ok_times, block_times, minutes):
    """The most successful fetches in any window of `minutes` holding no block."""
    w = minutes * 60
    best, j = 0, 0
    blocks = sorted(block_times)
    for i, t in enumerate(ok_times):
        while ok_times[j] < t - w:
            j += 1
        if not any(t - w <= b <= t for b in blocks):
            best = max(best, i - j + 1)
    return best


def report(recs, site=None, count_all=False, gap=10, html_as_block=False, out=sys.stdout):
    by_site = defaultdict(list)
    for r in recs:
        if r.get('t') is None:
            continue
        if site and site_key(r) != site:
            continue
        by_site[site_key(r)].append(r)
    if not by_site:
        print('No records.', file=out)
        return
    for s, rs in sorted(by_site.items()):
        rs.sort(key=lambda r: r['t'])
        fetches = [r for r in rs if count_all or r.get('path') in FETCH_PATHS]
        print(f'== {s}: {len(fetches)} {"requests" if count_all else "fetches"} '
              f'from {fmt(rs[0]["t"])} to {fmt(rs[-1]["t"])}', file=out)
        days = defaultdict(Counter)
        for r in fetches:
            days[fmt(r['t'])[:10]][r.get('outcome', '?')] += 1
        for d, c in sorted(days.items()):
            print(f'  {d}: ' + ', '.join(f'{k} {v}' for k, v in sorted(c.items())), file=out)
        ok = [r['t'] for r in fetches if r.get('outcome') == 'ok' and not r.get('blocked')]
        blocked = [r for r in fetches if r.get('blocked') or (html_as_block and r.get('outcome') == 'html reply')]
        episodes = []
        for r in blocked:
            if episodes and r['t'] - episodes[-1][-1]['t'] <= gap * 60:
                episodes[-1].append(r)
            else:
                episodes.append([r])
        if not episodes:
            print('  No block seen.', file=out)
        prev_end = None
        for ep in episodes:
            start, end = ep[0]['t'], ep[-1]['t']
            before = {m: sum(1 for t in ok if start - m * 60 <= t < start) for m in (5, 15, 30, 60)}
            since = sum(1 for t in ok if (prev_end is None or t > prev_end) and t < start)
            nxt = next((t for t in ok if t > end), None)
            agents = sorted({r.get('agent') or '?' for r in ep})
            print(f'  Block at {fmt(start)} ({len(ep)} blocked, {", ".join(agents)}): fetches before it '
                  f'in 5/15/30/60 min {before[5]}/{before[15]}/{before[30]}/{before[60]}; '
                  f'{since} since {"the previous block" if prev_end else "the log began"}; '
                  + (f'next success {int((nxt - end) / 60)} min after the last block' if nxt
                     else 'no success since'), file=out)
            prev_end = end
        bt = [r['t'] for r in blocked]
        if ok:
            print('  Most successful fetches with no block in any 5/15/60 min: '
                  + '/'.join(str(max_clean_window(ok, bt, m)) for m in (5, 15, 60)), file=out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--log', default=DEFAULT_LOG)
    ap.add_argument('--backfill', action='store_true', help='add the download_fs lines of dated daemon logs')
    ap.add_argument('--site')
    ap.add_argument('--all', action='store_true', help='count every browser request, not only downloads')
    ap.add_argument('--html-as-block', action='store_true',
                    help="count the old logs' bare 'text/html' replies as blocks")
    ap.add_argument('--gap', type=float, default=10, help='minutes between blocks that start a new episode')
    a = ap.parse_args()
    recs = read_log(a.log)
    if a.backfill:
        first = min((r['t'] for r in recs if r.get('t')), default=None)
        old = backfill(os.path.dirname(a.log))
        # Keep only daemon-log records from before the fetch log began.
        recs += [r for r in old if first is None or r['t'] < first]
    report(recs, site=a.site, count_all=a.all, gap=a.gap, html_as_block=a.html_as_block)


if __name__ == '__main__':
    main()
