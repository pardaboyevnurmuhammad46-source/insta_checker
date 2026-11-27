"""
Locust CSV natijalaridan hisobot. ./loadtest.sh o'zi chaqiradi.

    python3 loadtest/report.py aralash <papka> <prefix>
    python3 loadtest/report.py sigim   <papka> <user soni> <user soni> ...
    python3 loadtest/report.py video   <papka> <prefix>

Chegara (sig'im va endpoint bahosi): xato 0, 95% < 500 ms, 99% < 1000 ms. Login (/api/token/)
baholanmaydi: u bir marta bo'ladi va parol hash'i ataylab sekin.
"""
import csv
import re
import sys
from pathlib import Path

CHECK_TYPES = ('XAVFSIZLIK', 'STATISTIKA', 'BOSQICH')
P95_LIMIT, P99_LIMIT = 500, 1000


def load(folder: Path, prefix: str):
    stats = list(csv.DictReader(open(folder / f'{prefix}_stats.csv')))
    fpath = folder / f'{prefix}_failures.csv'
    failures = list(csv.DictReader(open(fpath))) if fpath.exists() else []
    return stats, failures


def http_rows(stats):
    return [r for r in stats if r['Name'] != 'Aggregated' and r['Type'] not in CHECK_TYPES]


def category(row) -> str:
    if row['Method'] in ('XAVFSIZLIK', 'STATISTIKA', 'BOSQICH'):
        return row['Method']
    err = row['Error']
    if re.search(r'\b5\d\d\b', err):
        return 'SERVER (5xx)'
    if re.search(r'Timeout|timed out|ConnectionError|RemoteDisconnected|Connection refused', err, re.I):
        return 'ULANISH / TIMEOUT'
    if re.search(r'\b40[13]\b', err):
        return 'RUXSAT (401/403)'
    return 'BOSHQA'


def endpoint_table(rows):
    print(f"{'endpoint':<44}{'soni':>7}{'xato':>6}{'median':>8}{'95%':>7}{'99%':>7}  baho")
    for r in rows:
        login = r['Name'] == '/api/token/'
        p95, p99, f = int(r['95%']), int(r['99%']), int(r['Failure Count'])
        ok = f == 0 and (login or (p95 < P95_LIMIT and p99 < P99_LIMIT))
        mark = '(login)' if login and f == 0 else ('✅' if ok else '❌')
        print(f"{(r['Type'] + ' ' + r['Name'])[:43]:<44}{r['Request Count']:>7}{f:>6}{r['50%']:>8}{p95:>7}{p99:>7}  {mark}")


def aralash(folder: Path, prefix: str):
    stats, failures = load(folder, prefix)
    rows = http_rows(stats)
    agg = next(r for r in stats if r['Name'] == 'Aggregated')
    print(f"Jami: {agg['Request Count']} qator, RPS {float(agg['Requests/s']):.1f}\n")
    print("== Endpointlar ==")
    endpoint_table(rows)

    print("\n== Yuk ostidagi tekshiruvlar ==")
    print(f"{'tur':<12}{'tekshiruv':<46}{'soni':>8}{'XATO':>7}")
    for r in stats:
        if r['Type'] in ('XAVFSIZLIK', 'STATISTIKA'):
            print(f"{r['Type']:<12}{r['Name'][:45]:<46}{r['Request Count']:>8}{r['Failure Count']:>7}")

    print("\n== XATO qatorlari ==")
    if not failures:
        print("(yo'q)")
    else:
        print(f"{'tur':<20}{'qayerda':<40}{'soni':>6}  xato")
        for f in sorted(failures, key=lambda f: -int(f['Occurrences'])):
            print(f"{category(f):<20}{(f['Method'] + ' ' + f['Name'])[:39]:<40}{f['Occurrences']:>6}  {f['Error'][:90]}")
    by_cat: dict[str, int] = {}
    for f in failures:
        by_cat[category(f)] = by_cat.get(category(f), 0) + int(f['Occurrences'])
    total = sum(by_cat.values())
    detail = ', '.join(f"{k} {v}" for k, v in sorted(by_cat.items())) or 'hammasi 0'
    print(f"\nXATO qatorlari: {len(failures)} ta ({total} marta): {detail}")
    sec, st = by_cat.get('XAVFSIZLIK', 0), by_cat.get('STATISTIKA', 0)
    print(f"BAHO: {'✅' if not failures else '❌'}  XAVFSIZLIK xatosi: {sec}, STATISTIKA xatosi: {st}")


def stage_verdict(folder: Path, users: int):
    stats, failures = load(folder, f'sigim{users}')
    rows = [r for r in http_rows(stats) if r['Name'] != '/api/token/']
    worst = max(rows, key=lambda r: int(r['95%']))
    worst99 = max(rows, key=lambda r: int(r['99%']))
    errors = sum(int(f['Occurrences']) for f in failures)
    agg = next(r for r in stats if r['Name'] == 'Aggregated')
    ok = errors == 0 and int(worst['95%']) < P95_LIMIT and int(worst99['99%']) < P99_LIMIT
    return ok, {'users': users, 'rps': float(agg['Requests/s']), 'p95': int(worst['95%']), 'p95_at': worst['Name'],
                'p99': int(worst99['99%']), 'p99_at': worst99['Name'], 'errors': errors}


def sigim(folder: Path, stages: list[int]):
    print(f"{'user':>6}{'RPS':>8}{'eng sekin 95%':>15}{'eng sekin 99%':>15}{'xato':>7}  baho  (qayerda)")
    passed, first_fail = None, None
    for u in stages:
        if not (folder / f'sigim{u}_stats.csv').exists():
            continue
        ok, d = stage_verdict(folder, u)
        print(f"{u:>6}{d['rps']:>8.1f}{d['p95']:>12} ms{d['p99']:>12} ms{d['errors']:>7}  {'✅' if ok else '❌'}    "
              f"(95%: {d['p95_at']}; 99%: {d['p99_at']})")
        if ok and first_fail is None:
            passed = d
        elif not ok and first_fail is None:
            first_fail = d
    print()
    if passed and first_fail:
        print(f"XULOSA: sayt bir vaqtda {passed['users']} odamni ko'taradi "
              f"(95% <= {passed['p95']} ms, xato 0, {passed['rps']:.0f} so'rov/s). "
              f"{first_fail['users']} odamda chegaradan oshdi: 95% = {first_fail['p95']} ms, 99% = {first_fail['p99']} ms, "
              f"xato {first_fail['errors']}.")
    elif passed:
        print(f"XULOSA: sayt sinalgan eng katta yuk — {passed['users']} odamni ko'taradi, chegaraga yetilmadi "
              f"(95% <= {passed['p95']} ms). Ko'proq bosqich bilan qayta sinang: SIGIM_STAGES=\"...\"")
    else:
        print(f"XULOSA: birinchi bosqichdayoq ({stages[0]} odam) chegaradan oshdi: 95% = {first_fail['p95']} ms, "
              f"99% = {first_fail['p99']} ms, xato {first_fail['errors']}.")


def video(folder: Path, prefix: str):
    stats, failures = load(folder, prefix)
    rows = sorted((r for r in stats if r['Type'] == 'BOSQICH'), key=lambda r: r['Name'])
    print(f"{'bosqich':<46}{'soni':>6}{'xato':>6}{'median':>9}{'95%':>9}{'max':>9}")
    for r in rows:
        sec = lambda k: f"{float(r[k]) / 1000:.1f}s"  # noqa: E731
        print(f"{r['Name'][:45]:<46}{r['Request Count']:>6}{r['Failure Count']:>6}{sec('50%'):>9}{sec('95%'):>9}"
              f"{sec('Max Response Time'):>9}")
    for f in failures:
        print(f"  ❌ {category(f)}: {f['Method']} {f['Name']}: {f['Error'][:100]} ({f['Occurrences']} marta)")
    print("\nIzoh: 'soni' — nechta video quvurdan o'tdi; vaqtlar mock rejimda (Meta qayta ishlashi 5 s deb olingan).")


if __name__ == '__main__':
    mode, folder = sys.argv[1], Path(sys.argv[2])
    if mode == 'aralash':
        aralash(folder, sys.argv[3])
    elif mode == 'sigim':
        sigim(folder, [int(x) for x in sys.argv[3:]])
    elif mode == 'video':
        video(folder, sys.argv[3])
    else:
        sys.exit(f"noma'lum rejim: {mode}")
