"""Locust natija CSV'sini o'qib, endpoint bo'yicha baho chiqaradi.

Login (/api/token/) alohida ko'rsatiladi: u testda faqat bir marta (on_start) bo'ladi va
parol hash'i ataylab sekin (~300-600 ms), shuning uchun umumiy 95% ni buzmasligi kerak.
Chegara: har bir endpointda xato 0, 95% < 500 ms, 99% < 1000 ms.
"""
import csv
import sys

rows = list(csv.DictReader(open(sys.argv[1])))
agg = next(r for r in rows if r['Name'] == 'Aggregated')
req, fail = int(agg['Request Count']), int(agg['Failure Count'])
print(f"Jami so'rov: {req}, xato: {fail} ({100 * fail / max(req, 1):.2f}%), RPS: {float(agg['Requests/s']):.1f}")
print(f"{'endpoint':<34}{'soni':>7}{'xato':>6}{'median':>8}{'95%':>7}{'99%':>7}  baho")
bad = []
for r in rows:
    if r['Name'] == 'Aggregated':
        continue
    p95, p99, f = int(r['95%']), int(r['99%']), int(r['Failure Count'])
    is_login = r['Name'] == '/api/token/'
    ok = f == 0 and (is_login or (p95 < 500 and p99 < 1000))
    if not ok:
        bad.append(r['Name'])
    mark = '(login, baholanmaydi)' if is_login and f == 0 else ('✅' if ok else '❌')
    print(f"{r['Type'] + ' ' + r['Name']:<34}{r['Request Count']:>7}{f:>6}{r['50%']:>8}{p95:>7}{p99:>7}  {mark}")
print("BAHO:", "✅ barcha endpointlar chegaradan past" if not bad else "❌ chegaradan oshdi: " + ", ".join(bad))
