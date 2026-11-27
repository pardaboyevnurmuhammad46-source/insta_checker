"""Test davomida yig'ilgan `docker stats` yozuvlaridan har konteynerning eng yuqori RAM va CPU qiymatini chiqaradi."""
import re
import sys

UNITS = {'B': 1 / 1024 / 1024, 'KiB': 1 / 1024, 'MiB': 1, 'GiB': 1024}

peak = {}
for line in open(sys.argv[1]):
    parts = line.split()  # vaqt nom ishlatilgan / jami CPU%
    if len(parts) < 6:
        continue
    name, mem, cpu = parts[1], parts[2], float(parts[-1].rstrip('%'))
    m = re.match(r'([\d.]+)(\w+)', mem)
    mb = float(m.group(1)) * UNITS.get(m.group(2), 1)
    old_mb, old_cpu = peak.get(name, (0.0, 0.0))
    peak[name] = (max(old_mb, mb), max(old_cpu, cpu))

for name, (mb, cpu) in sorted(peak.items()):
    print(f"{name.replace('insta_loadtest-', 'lt-').replace('insta_checker-', ''):<16} RAM max {mb:7.0f} MB   CPU max {cpu:6.1f}%")
