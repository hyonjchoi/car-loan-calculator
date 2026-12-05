"""Refresh mortgage app data: weekly rates (Freddie Mac PMMS via FRED) and ZIP property-tax rates (Census ACS)."""
import csv, io, json, os, sys, urllib.request, datetime

OUT = os.path.join(os.path.dirname(__file__), '..', 'mortgage', 'data')
os.makedirs(OUT, exist_ok=True)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'car-loan-calculator data updater'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode('utf-8')

def fred(series):
    rows = list(csv.reader(io.StringIO(get(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}'))))
    for d, v in reversed(rows[1:]):
        if v not in ('.', ''):
            return d, float(v)
    raise RuntimeError('no data for ' + series)

def rates():
    d30, r30 = fred('MORTGAGE30US')
    d15, r15 = fred('MORTGAGE15US')
    data = {'date': d30, 'r30': r30, 'r15': r15, 'source': 'Freddie Mac PMMS (FRED)'}
    with open(os.path.join(OUT, 'rates.json'), 'w') as f:
        json.dump(data, f)
    print('rates', data)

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
        url = (f'https://api.census.gov/data/{year}/acs/acs5?get=B25103_001E,B25077_001E'
               '&for=zip%20code%20tabulation%20area:*')
        try:
            rows = json.loads(get(url))
        except Exception as e:
            print('census', year, 'failed:', e); continue
        head = rows[0]
        it, iv, iz = head.index('B25103_001E'), head.index('B25077_001E'), head.index('zip code tabulation area')
        z = {}
        for r in rows[1:]:
            try:
                tax, val = int(r[it]), int(r[iv])
            except (TypeError, ValueError):
                continue
            if tax > 0 and val >= 20000:
                z[r[iz]] = [round(tax / val * 100, 2), tax]
        if len(z) < 1000:
            print('census', year, 'too few rows'); continue
        with open(path, 'w') as f:
            json.dump({'year': year, 'built': datetime.date.today().isoformat(),
                       'source': f'Census ACS 5-year {year}', 'z': z}, f, separators=(',', ':'))
        print('proptax', year, len(z)); return
    print('proptax: no census year worked', file=sys.stderr)

if __name__ == '__main__':
    rates()
    proptax(force=os.environ.get('FORCE_TAX') == '1')
