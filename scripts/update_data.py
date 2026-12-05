"""Refresh mortgage app data: weekly rates (Freddie Mac PMMS via FRED) and ZIP property-tax rates (Census ACS)."""
import csv, io, json, os, sys, urllib.request, datetime

OUT = os.path.join(os.path.dirname(__file__), '..', 'mortgage', 'data')
os.makedirs(OUT, exist_ok=True)

import time
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'

def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode('utf-8-sig')
        except Exception as e:
            last = e; print('retry', url, e); time.sleep(5 * (i + 1))
    raise last

def fred(series):
    rows = list(csv.reader(io.StringIO(get(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}'))))
    for d, v in reversed(rows[1:]):
        if v not in ('.', ''):
            return d, float(v)
    raise RuntimeError('no data for ' + series)

def freddie():
    rows = list(csv.DictReader(io.StringIO(get('https://www.freddiemac.com/pmms/docs/PMMS_history.csv'))))
    for r in reversed(rows):
        try:
            r30, r15 = float(r['pmms30']), float(r['pmms15'])
        except (KeyError, TypeError, ValueError):
            continue
        m, d, y = r['date'].split('/')
        return f'{int(y):04d}-{int(m):02d}-{int(d):02d}', r30, r15
    raise RuntimeError('no PMMS rows')

def rates():
    try:
        d30, r30, r15 = freddie(); src = 'Freddie Mac PMMS'
    except Exception as e:
        print('freddie failed:', e)
        d30, r30 = fred('MORTGAGE30US'); _, r15 = fred('MORTGAGE15US'); src = 'Freddie Mac PMMS (FRED)'
    data = {'date': d30, 'r30': r30, 'r15': r15, 'source': src}
    with open(os.path.join(OUT, 'rates.json'), 'w') as f:
        json.dump(data, f)
    print('rates', data)

def sf_table(url, col):
    """ACS table-based summary file (pipe-delimited). Returns {zcta: value} for ZCTA rows."""
    text = get(url)
    lines = text.splitlines()
    head = lines[0].split('|')
    ig, ic = head.index('GEO_ID'), head.index(col)
    out = {}
    for ln in lines[1:]:
        f = ln.split('|')
        g = f[ig]
        if g.startswith('860Z200US'):
            try:
                out[g[-5:]] = float(f[ic])
            except ValueError:
                pass
    print('sf', url.rsplit('/', 1)[-1], len(out))
    return out

def proptax(force=False):
    path = os.path.join(OUT, 'proptax.json')
    if os.path.exists(path) and not force:
        try:
            built = json.load(open(path)).get('built', '2000-01-01')
            if (datetime.date.today() - datetime.date.fromisoformat(built)).days < 120:
                print('proptax fresh, skip'); return
        except Exception:
            pass
    this = datetime.date.today().year
    for year in range(this - 1, this - 5, -1):
        z = {}
        try:
            base = f'https://www2.census.gov/programs-surveys/acs/summary_file/{year}/table-based-SF/data/5YRData/'
            tax = sf_table(base + f'acsdt5y{year}-b25103.dat', 'B25103_E001')
            val = sf_table(base + f'acsdt5y{year}-b25077.dat', 'B25077_E001')
            for k, t in tax.items():
                v = val.get(k)
                if t and v and t > 0 and v >= 20000:
                    z[k] = [round(t / v * 100, 2), int(t)]
        except Exception as e:
            print('census file', year, 'failed:', e); continue
        if len(z) < 1000:
            print('census', year, 'too few rows', len(z)); continue
        with open(path, 'w') as f:
            json.dump({'year': year, 'built': datetime.date.today().isoformat(),
                       'source': f'Census ACS 5-year {year}', 'z': z}, f, separators=(',', ':'))
        print('proptax', year, len(z)); return
    print('proptax: no census year worked', file=sys.stderr)

if __name__ == '__main__':
    ok = True
    try:
        rates()
    except Exception as e:
        ok = False; print('rates failed:', e, file=sys.stderr)
    proptax(force=os.environ.get('FORCE_TAX') == '1')
    if not ok:
        sys.exit(1)
