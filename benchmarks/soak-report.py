#!/usr/bin/env python3
import csv
rows = list(csv.DictReader(open('/home/jamesontb/benchmarks/thermal-soak.csv')))
t = [float(r['junction_C']) for r in rows if r['junction_C']]
p = [float(r['power_W']) for r in rows if r['power_W']]
pwm = [float(r['pwm7']) for r in rows if r['pwm7']]
rpm = [float(r['fan7_rpm']) for r in rows if r['fan7_rpm']]
n = len(t)
print(f"samples={n}  duration={rows[-1]['t_s']}s")
print(f"junction: start {t[0]:.0f}C  peak {max(t):.0f}C  steady(last 40%) {sum(t[int(n*0.6):])/len(t[int(n*0.6):]):.1f}C  end {t[-1]:.0f}C")
print(f"power:    peak {max(p):.0f} W")
print(f"pwm7:     peak {max(pwm):.0f}/255    fan7: peak {max(rpm):.0f} RPM")
print()
print("  t(s) | junction | power | pwm7 |   rpm")
for r in rows[::max(1, n // 14)]:
    print(f"  {r['t_s']:>5} | {r['junction_C']:>6}C | {r['power_W']:>4}W | {r['pwm7']:>4} | {r['fan7_rpm']:>5}")
