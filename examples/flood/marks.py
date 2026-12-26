"""marks.py <folder>: the 1910 flood marks of Paris with their survey, from the public pages (95 small pages, one every 0.3 s) -> marks.json"""

import csv
import html
import json
import os
import re
import subprocess
import sys
import time

F = sys.argv[1]
os.makedirs(F + "/pages", exist_ok=True)
rows = list(csv.DictReader(open(F + "/m.csv", encoding="utf-8-sig"), delimiter=";"))
K = "Altitude calculée de l'eau (nivellement le plus récent)"
out = []
for r in rows:
    i = r["URL"].rsplit("/", 1)[1]
    f = f"{F}/pages/{i}.html"
    if not os.path.exists(f):
        subprocess.run(["curl", "-sL", "-A", "Mozilla/5.0", r["URL"], "-o", f])
        time.sleep(0.3)
    t = open(f, errors="ignore").read()
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    t = re.sub(r"\s*\n\s*", "\n", html.unescape(re.sub(r"<[^>]+>", "\n", t)))
    n = t.split("Nivellements", 1)[1] if "Nivellements" in t else ""

    def g(a, n=n):
        m = re.search(re.escape(a) + r"\s*:\s*\n([^\n]+)", n)
        return m.group(1) if m else None

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    out.append(
        dict(
            id=i,
            name=r["Description"],
            lon=float(r["X (WGS84)"]),
            lat=float(r["Y (WGS84)"]),
            water=num(r[K]),
            sys=r[[k for k in r if k.startswith("Syst")][0]],
            expert=r[[k for k in r if k.startswith("Expertise du")][0]],
            geo=r["Expertise géolocalisation"],
            kind=r["Nature du repère"],
            method=g("Méthode"),
            ref=g("Description référence du repère"),
            ref_alt=num(g("Altitude de la référence (en m)")),
            above=num(g("Différence entre le niveau d’eau et la référence (en m)")),
            url=r["URL"],
            comment=r["Commentaires"],
        )
    )
json.dump(out, open(F + "/marks.json", "w"), indent=1, ensure_ascii=False)
