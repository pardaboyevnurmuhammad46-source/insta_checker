"""
benchmark_stats.sh natijasidan (samples.csv) soatiga tekshirish quvvatini hisoblaydi va
1 million post uchun kerakli quvvat bilan solishtiradi.

    python3 loadtest/benchmark_report.py <samples.csv> <worker_concurrency>
"""
import csv
import math
import sys

rows = [{k: float(v or 0) for k, v in r.items()} for r in csv.DictReader(open(sys.argv[1]))]
concurrency = int(sys.argv[2]) if len(sys.argv) > 2 else 6
if not rows:
    raise SystemExit("Namuna yo'q")

last = rows[-1]
total, checked, elapsed = last['jami'], last['tekshirildi'], last['soniya']

# Barqaror tezlik: 10% dan 90% gacha bo'lgan oraliq (boshlanish va oxirgi dumni chiqarib tashlaymiz)
lo = next((r for r in rows if r['tekshirildi'] >= 0.10 * total), rows[0])
hi = next((r for r in rows if r['tekshirildi'] >= 0.90 * total), last)
if hi['soniya'] > lo['soniya']:
    steady_per_h = (hi['tekshirildi'] - lo['tekshirildi']) / (hi['soniya'] - lo['soniya']) * 3600
else:
    steady_per_h = checked / max(elapsed, 1) * 3600
overall_per_h = checked / max(elapsed, 1) * 3600
if steady_per_h <= 0:
    raise SystemExit(f"Hech bir post tekshirilmadi ({elapsed:.0f} s). Worker/beat loglarini tekshiring.")
api_calls = last['list_media_api'] + last['insights_api'] + last['metrics_api']

print("=" * 68)
print(f"STATISTIKA BENCHMARK NATIJASI  (worker concurrency={concurrency})")
print("=" * 68)
print(f"Tekshirildi: {checked:,.0f} / {total:,.0f} post, {elapsed / 60:.1f} daqiqada")
print(f"Barqaror tezlik (10%..90% oralig'i): {steady_per_h:,.0f} post/soat  ({steady_per_h / 3600:.1f} post/s)")
print(f"O'rtacha (boshidan oxirigacha):      {overall_per_h:,.0f} post/soat")
print(f"Mock API chaqiruvlari: {api_calls:,.0f} (post boshiga {api_calls / max(checked, 1):.2f})")
print(f"Worker CPU (o'rtacha): {sum(r['worker_cpu'] for r in rows) / len(rows):.0f}%  "
      f"(kutish asosan API kechikishida, CPU emas)")

# 1 000 000 post: adaptiv oraliqlar bo'yicha soatiga nechta tekshiruv kerak
# (seed bilan bir xil yosh taqsimoti, CHECK_INTERVAL_* standart qiymatlari)
dist = [  # (ulush, tekshiruv oralig'i soatda, izoh)
    (0.05, 0.5, "0-24 soat, har 30 daqiqa"),
    (0.15, 3, "1-7 kun, har 3 soat"),
    (0.30, 12, "7-30 kun, har 12 soat"),
    (0.50, 24, "30+ kun, kuniga 1 marta"),
]
N = 1_000_000
need_per_h = sum(N * share / interval for share, interval, _ in dist)
print()
print("1 MILLION POST UCHUN HISOB")
for share, interval, note in dist:
    print(f"  {share * 100:4.0f}% ({note:<24}) -> {N * share / interval:>9,.0f} tekshiruv/soat")
print(f"  Jami kerak: {need_per_h:,.0f} tekshiruv/soat")
print(f"  Bitta to'liq aylanish (1M postni bir marta tekshirish): {N / steady_per_h:.1f} soat")
ratio = need_per_h / steady_per_h
need_conc = math.ceil(concurrency * ratio)
print(f"  Hozirgi quvvat yetadimi: {'HA' if ratio <= 1 else 'YOQ'} "
      f"(kerakli / mavjud = {ratio:.2f}x)")
print(f"  Kerakli worker concurrency (taxminan chiziqli): {need_conc} "
      f"(hozir {concurrency}); API kechikishi kutish bo'lgani uchun -P gevent bilan bitta jarayonda ham bo'ladi")
