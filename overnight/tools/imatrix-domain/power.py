import math

def se(p, n):
    return math.sqrt(p*(1-p)/n)

print("Binomial SE at p=0.85")
for n in (100, 500, 1275, 2000, 5100):
    print(f"  N_graded={n:5d}  SE={100*se(0.85,n):.2f} pp  halfwidth95={196*se(0.85,n):.1f} pp")

print("\nPer-pillar (5 pillars, 20 items each), p=0.94")
for n in (20, 100, 200):
    print(f"  N_graded={n:4d}  SE={100*se(0.94,n):.2f} pp")

print("\nObserved P4 delta -8.0pp on 20 items x 5 seeds")
print(f"  binomial SE with 100 cells: {100*se(0.94,100):.2f} pp -> z={8.0/(100*se(0.94,100)):.2f}")
print(f"  item-cluster SE with 20 items: {100*se(0.94,20):.2f} pp -> z={8.0/(100*se(0.94,20)):.2f}")

print("\nOverall +2.00pp on 100 items (415/500 vs 425/500)")
print(f"  binomial SE with 500 cells: {100*se(0.85,500):.2f} pp -> z={2.0/(100*se(0.85,500)):.2f}")
print(f"  item-cluster SE with 100 items: {100*se(0.85,100):.2f} pp -> z={2.0/(100*se(0.85,100)):.2f}")

print("\nItems needed for a 2pp delta at 2 sigma (independent items, worst-case p=0.5 and p=0.85)")
for p in (0.5, 0.85):
    for target in (2.0, 1.0):
        n = (196*math.sqrt(p*(1-p))/target)**2
        print(f"  p={p}  delta={target}pp -> N={math.ceil(n)} items")

print("\nPaired McNemar rough: to see 2pp net from discordant pairs b,c with b-c=0.02N,")
print("  need N such that (b+c) gives power; if 8% of items flip, at N=300 expect 24 flips ->")
for N in (100, 300, 500):
    flips = 0.08*N
    print(f"  N={N}: discordant~{flips:.0f}, net 2pp = {0.02*N:.0f} items -> z={(0.02*N)/math.sqrt(flips):.2f}")
