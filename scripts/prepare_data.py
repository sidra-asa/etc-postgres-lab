#!/usr/bin/env python3
"""Fetch daily official TDCS archives, validate CSVs, merge in time order."""
import argparse, concurrent.futures, csv, datetime as dt, gzip, hashlib, io, json, math, pathlib, time, urllib.request, urllib.error, tarfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = 'https://tisvcloud.freeway.gov.tw/history/TDCS'

def jobs(start, end, kind):
    stamp = dt.datetime.combine(start, dt.time())
    while stamp.date() < end:
        day, hour = stamp.strftime('%Y%m%d'), stamp.strftime('%H')
        yield f'{kind}/{day}/{hour}/TDCS_{kind}_{day}_{stamp:%H%M%S}.csv'
        stamp += dt.timedelta(minutes=5)

def validate(raw, kind, day):
    rows = []
    for i, row in enumerate(csv.reader(io.StringIO(raw.decode('utf-8-sig'))), 1):
        if not row: continue
        if len(row) != (5 if kind == 'M03A' else 6): raise ValueError(f'row {i}: wrong column count')
        row = [x.strip() for x in row]
        # Official TDCS CSVs may use YYYY/MM/DD HH:MM instead of ISO 8601.
        stamp = dt.datetime.fromisoformat(row[0].replace('/', '-'))
        if stamp.tzinfo is not None or stamp.date() != day or stamp.minute % 5 or stamp.second or stamp.microsecond: raise ValueError(f'row {i}: unexpected timestamp')
        # Normalize once for the filename cross-check and PostgreSQL COPY.
        row[0] = stamp.isoformat(sep=' ', timespec='seconds')
        if not row[1] or not row[2]: raise ValueError(f'row {i}: empty key')
        int(row[3]); int(row[-1])
        if kind == 'M05A' and row[4] and not math.isfinite(float(row[4])): raise ValueError(f'row {i}: invalid speed')
        rows.append(row)
    if not rows: raise ValueError('empty CSV')
    return rows

def fetch_archive(kind, day, cache, offline):
    rel = f'{kind}/{kind}_{day:%Y%m%d}.tar.gz'
    url = f'{BASE}/{rel}'
    path = cache / rel
    if path.exists():
        return path
    if offline:
        raise FileNotFoundError(f'Offline archive missing: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.part')
    for attempt in range(3):
        try:
            print(f'Downloading {url}', flush=True)
            req = urllib.request.Request(url, headers={'User-Agent': 'ETC-Postgres-Lab/1.0'})
            with urllib.request.urlopen(req, timeout=60) as r, tmp.open('wb') as out:
                for chunk in iter(lambda: r.read(1024*1024), b''):
                    out.write(chunk)
            with tarfile.open(tmp, 'r:gz') as archive:
                if not any(m.isfile() and m.name.lower().endswith('.csv') for m in archive):
                    raise ValueError('No CSV files in archive')
            tmp.replace(path)
            return path
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            if (isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 404)) or attempt == 2:
                raise RuntimeError(f'Download failed: {url}: {exc}') from exc
            time.sleep(2**attempt)


def archive_rows(path, kind, day):
    expected = {pathlib.PurePosixPath(rel).name for rel in jobs(day, day+dt.timedelta(days=1), kind)}
    with tarfile.open(path, 'r:gz') as archive:
        members = {}
        for member in archive.getmembers():
            if not member.isfile() or not member.name.lower().endswith('.csv'):
                continue
            name = pathlib.PurePosixPath(member.name).name
            if name in members:
                raise ValueError(f'{path}: duplicate CSV name {name}')
            members[name] = member
        missing = expected - members.keys()
        extra = members.keys() - expected
        if missing or extra:
            raise ValueError(f'{path}: missing {len(missing)} CSVs {sorted(missing)[:5]}, unexpected {len(extra)} CSVs {sorted(extra)[:5]}')
        for name in sorted(expected):
            with archive.extractfile(members[name]) as f:
                raw = f.read()
            try:
                rows = validate(raw, kind, day)
                stamp = dt.datetime.strptime(name[-19:-4], '%Y%m%d_%H%M%S')
                if any(dt.datetime.fromisoformat(row[0]) != stamp for row in rows):
                    raise ValueError('CSV timestamps do not match filename')
            except Exception as exc:
                raise ValueError(f'{path}/{name}: {exc}') from exc
            yield name, rows, hashlib.sha256(raw).hexdigest()

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start',required=True,type=dt.date.fromisoformat)
    p.add_argument('--end',required=True,type=dt.date.fromisoformat,help='exclusive date')
    p.add_argument('--cache',type=pathlib.Path,default=ROOT/'raw')
    p.add_argument('--offline',action='store_true',help='use only cached official files')
    p.add_argument('--workers',type=int,default=3,choices=range(1,5))
    a=p.parse_args()
    if a.end<=a.start: p.error('end must follow start')
    dest=ROOT/'data'; dest.mkdir(exist_ok=True)
    manifest={'source':BASE,'start':str(a.start),'end_exclusive':str(a.end),'datasets':{}}
    # Invalidate old manifest first so a failed refresh cannot accidentally build mixed data.
    (dest/'manifest.json').unlink(missing_ok=True)
    days = [a.start + dt.timedelta(days=i) for i in range((a.end-a.start).days)]
    for kind in ('M03A','M05A'):
        count = 0; hashes = {}; archive_hashes = {}
        out=dest/(kind.lower()+'.csv.gz'); tmp=out.with_suffix('.tmp')
        with tmp.open('wb') as binary, gzip.GzipFile(filename='',mode='wb',fileobj=binary,mtime=0) as gz, io.TextIOWrapper(gz,encoding='utf-8',newline='') as txt, concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
            writer=csv.writer(txt,lineterminator='\n')
            for offset in range(0,len(days),a.workers):
                batch=days[offset:offset+a.workers]
                for day, path in zip(batch,pool.map(lambda d:fetch_archive(kind,d,a.cache,a.offline),batch)):
                    archive_hashes[f'{kind}/{path.name}']=sha(path)
                    for name,rows,digest in archive_rows(path,kind,day):
                        writer.writerows(rows); count+=len(rows); hashes[f'{kind}/{day:%Y%m%d}/{name}']=digest
                    print(f'{kind}: {day} done, {count} rows',flush=True)
        tmp.replace(out)
        manifest['datasets'][kind]={'rows':count,'files':len(hashes),'merged_sha256':sha(out),'source_sha256':hashes,'archive_sha256':archive_hashes}
    if max(d['rows'] for d in manifest['datasets'].values())<=100000: raise SystemExit('Acceptance failed: neither table exceeds 100000 rows')
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print('Ready to build. No synthetic data used.')
if __name__=='__main__': main()
