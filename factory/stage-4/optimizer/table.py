import json, sys
def load(f):
    out = {}
    for fn in f.split(","):
        for l in open(fn):
            if l.startswith("{"):
                d = json.loads(l); out[(d["seed"], d["size"])] = d
    return out
a, b = load(sys.argv[1]), load(sys.argv[2])
print("| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |")
print("|---|---|---|---|---|---|---|---|---|")
mins = []
for k in sorted(a, key=lambda k: (["small","typical","largest","tight","light"].index(k[1]), k[0])):
    x, y = a[k], b.get(k)
    if not y: continue
    print(f"| {k[0]} | {k[1]} | {x['top']} | {x['value']} | {x['pct']} | {y['value']} | {y['pct']} | {y['value']-x['value']} | {x['slowest_ms']}/{y['slowest_ms']} |")
    mins.append(y['value']-x['value'])
print(f"\nmin(opt−start) = {min(mins)}; days = {len(mins)}; below start: {sum(1 for m in mins if m < 0)}; equal: {sum(1 for m in mins if m == 0)}")
print(f"opt %: min {min(b[k]['pct'] for k in a if k in b)}, mean {round(sum(b[k]['pct'] for k in a if k in b)/len(mins),2)}; start %: min {min(a[k]['pct'] for k in a if k in b)}, mean {round(sum(a[k]['pct'] for k in a if k in b)/len(mins),2)}")
