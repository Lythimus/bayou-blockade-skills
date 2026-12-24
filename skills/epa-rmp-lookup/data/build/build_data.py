"""Build data/oca.json from EPA's OCA guidance.

  pdftotext -layout oca-chps.pdf oca.txt; pdftotext -layout oca-apds.pdf apds.txt
  python3 -I parse_tables.py oca.txt tables.json
  python3 -I build_data.py apds.txt tables.json ~/.cache/bayou/epa-rmp-lookup/lookups/lookups.json ../oca.json

Exhibits B-2 and C-1 are read from apds.txt; the toxic-gas list below was transcribed from Exhibit B-1 (density
class) and 40 CFR 68 appendix A (endpoints), keyed by the RMP database's ChemicalID, which has no CAS.
"""
import json, re, sys
apds_txt, tables_json, lookups_json, out_json = sys.argv[1:5]
lk = json.load(open(lookups_json))['ChemicalID']
tables = json.load(open(tables_json))
c1 = {}
for l in open(apds_txt, errors='ignore'):
    m = re.match(r'^\s*([\d-]+-\d)\s+(.+?)\s{2,}(Gas|Liquid)\s+([\d,]+)(\*?)', l)
    if m:
        c1[m.group(2).strip()] = {'cas': m.group(1), 'state': m.group(3), 'hc': int(m.group(4).replace(',', '')), 'est': bool(m.group(5))}
base = lambda s: re.sub(r'\s+', ' ', s.split('[')[0]).strip().lower().rstrip('-').strip()
extra = {"144": "Bromotrifluoroethylene [Ethene, bromotrifluoro-]", "146": "2-Pentene, (Z)", "147": "2-Pentene, (E)"}
cb = {base(k): k for k in c1}
flam = {}
for cid, name in lk.items():
    key = extra.get(cid) or cb.get(base(name))
    if key:
        v = c1[key]; flam[cid] = {"name": name, "cas": v["cas"], "hc_kj_kg": v["hc"], "hc_estimated": v["est"], "state_25c": v["state"]}
assert len(flam) == 63, len(flam)
# Toxic gases: Exhibit B-1 (density class) with endpoints from 40 CFR 68 Appendix A (eCFR 2026-12-01).
# table: "buoyant"/"dense" generic; both = B-1 footnote d/i (lighter than air but may behave dense).
tox = {
 "56": ("Ammonia (anhydrous)", "7664-41-7", 0.14, "chemical", [9, 10]),
 "67": ("Arsine", "7784-42-1", 0.0019, "dense", None),
 "73": ("Boron trichloride", "10294-34-5", 0.010, "dense", None),
 "52": ("Boron trifluoride", "7637-07-2", 0.028, "dense", None),
 "62": ("Chlorine", "7782-50-5", 0.0087, "chemical", [11]),
 "71": ("Chlorine dioxide", "10049-04-4", 0.0028, "dense", None),
 "40": ("Cyanogen chloride", "506-77-4", 0.030, "dense", None),
 "76": ("Diborane", "19287-45-7", 0.0011, "both", None),
 "9":  ("Ethylene oxide", "75-21-8", 0.090, "dense", None),
 "61": ("Fluorine", "7782-41-4", 0.0039, "dense", None),
 "6":  ("Hydrocyanic acid", "74-90-8", 0.011, "both", None),
 "54": ("Hydrogen chloride (anhydrous)", "7647-01-0", 0.030, "dense", None),
 "55": ("Hydrogen fluoride (treated as anhydrous)", "7664-39-3", 0.016, "both", None),
 "64": ("Hydrogen selenide", "7783-07-5", 0.00066, "dense", None),
 "63": ("Hydrogen sulfide", "7783-06-4", 0.042, "dense", None),
 "5":  ("Methyl chloride", "74-87-3", 0.82, "dense", None),
 "7":  ("Methyl mercaptan", "74-93-1", 0.049, "dense", None),
 "72": ("Nitric oxide", "10102-43-9", 0.031, "dense", None),
 "10": ("Phosgene", "75-44-5", 0.00081, "dense", None),
 "68": ("Phosphine", "7803-51-2", 0.0035, "dense", None),
 "49": ("Sulfur dioxide (anhydrous)", "7446-09-5", 0.0078, "chemical", [12]),
 "65": ("Sulfur tetrafluoride", "7783-60-0", 0.0092, "dense", None),
}
toxic = {cid: {"name": n, "cas": cas, "endpoint_mg_l": ep, "table": t, "chemical_tables": ct, "rmp_name": lk[cid]}
         for cid, (n, cas, ep, t, ct) in tox.items()}

# Exhibit B-2 (toxic liquids), pages B-4 to B-6. A row is CAS, name, MW, vapor pressure, endpoint mg/L,
# ppm, basis (free text), LFA, LFB, DF, LLF, worst-case table, alternative table. Names can wrap to the
# next line, and footnote letters print as stray "c"/"e" lines or as a suffix ("Buoyantd", "(100%)f").
lines = open(apds_txt, errors='ignore').read().split('\n')
b2s = next(i for i, l in enumerate(lines) if l.strip() == 'Exhibit B-2')
b2e = next(i for i, l in enumerate(lines) if l.strip() == 'Exhibit B-3')
row_re = re.compile(r'^\s*(\d+-\d+-\d)\s+(.+?)\s{2,}([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(.+?)\s+'
                    r'([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)\s+(Dense|Buoyantd?)\s+(Dense|Buoyantd?)\s*$')
b2 = []
for i in range(b2s, b2e):
    m = row_re.match(lines[i])
    if not m:
        continue
    name = re.sub(r'\)f$', ')', m.group(2).strip())
    nxt = lines[i + 1] if i + 1 < b2e else ''
    cont = re.match(r'^\s{10,}([A-Za-z(].*?)(\s{2,}|$)', nxt)
    if cont and not row_re.match(nxt) and len(nxt) - len(nxt.lstrip()) < 25:
        name += ' ' + cont.group(1).strip()
    worst = m.group(12)
    b2.append({"name": name, "cas": m.group(1), "mw": float(m.group(3)), "endpoint_mg_l": float(m.group(5)),
               "lfa": float(m.group(8)), "lfb": float(m.group(9)), "df": float(m.group(10)),
               # footnote d: "Use dense gas table if substance is at an elevated temperature"
               "table": "dense" if worst == "Dense" else "buoyant",
               "table_elevated": "dense" if worst in ("Dense", "Buoyantd") else "buoyant"})
assert len(b2) == 51, len(b2)  # CAS rows counted in the PDF, pages B-4 to B-6
bb = {base(r["name"]): r for r in b2}
liquids = {}
for cid, name in lk.items():
    r = bb.get(base(name))
    if r and cid not in toxic:
        liquids[cid] = dict(r, rmp_name=name)
# Nitric acid (100%) is in B-2, but the RMP lists nitric acid only as solutions (80% and 40%), which
# belong to Exhibit B-3; those stay unscreened.
assert len(liquids) == 50, (len(liquids), sorted(set(bb) - {base(lk[c]) for c in liquids}))
keep = {k: tables[k] for k in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12")}
out = {
 "source": {
   "guidance": "EPA, Risk Management Program Guidance for Offsite Consequence Analysis, EPA 550-B-99-009, March 2009 (chapters dated April 15, 1999)",
   "guidance_url": "https://www.epa.gov/sites/default/files/2013-11/documents/oca-chps.pdf",
   "appendices_url": "https://www.epa.gov/sites/default/files/2017-05/documents/oca-apds.pdf",
   "endpoints": "40 CFR part 68 appendix A, read on eCFR 2026-12-08",
   "density": "OCA guidance Appendix B, Exhibit B-1 (pages B-2 to B-3)",
   "toxic_liquids": "OCA guidance Appendix B, Exhibit B-2 (pages B-4 to B-6): endpoint, LFA, LFB, DF, worst-case table; endpoints match 40 CFR 68 appendix A",
   "liquid_equations": "Chapter 3, Equations 3-3 (ambient, LFA) and 3-4 (elevated, LFB): QR = QS x 1.4 x LF x DF; Equation 3-5: t = QS/QR; 10-minute tables if t <= 10, else 60-minute",
   "heats_of_combustion": "OCA guidance Appendix C, Exhibit C-1 (pages C-3 to C-5)",
   "flammable_equation": "Appendix C, Equation C-2: D(mi) = 0.0081 x (0.1 x W(lb) x Hc/4,680)^(1/3)",
   "extracted": "2026-12-08 with pdftotext -layout; tables checked for gaps and monotonicity and against Examples 4, 5, 13, 14, 15 and 16"},
 "tables": keep, "toxic_gases": toxic, "toxic_liquids": liquids, "flammables": flam}
json.dump(out, open(out_json, 'w'), indent=1)
print(len(toxic), len(liquids), len(flam))
