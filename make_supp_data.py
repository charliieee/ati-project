"""Build all data (JSON) and publication-quality figures for the Supplementary Information."""

import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import persona_clustering as pc
from assignment_rules import ACTIVE, apply_rules, homogeneity

XLSX = pc.HERE / "data" / "Overview_evaluation_cleaned_Claude.xlsx"
OUT = pc.OUT
ORDER = ["Embedded Clinician", "Academic Researcher", "Public Communicator",
         "Policy Shaper", "Industry Mover"]
plt.rcParams.update({"font.family": "Arial", "font.size": 9})

df = pc.load(XLSX)
fin = pd.read_csv(OUT / "assignments_final.csv")
df = df.merge(fin[["ID", "final"]], on="ID")

# ---- publications (frozen coding, incl. corrected rows for IDs 16 and 28) ----
pubs = pd.concat([pd.read_excel(XLSX, sheet_name=f"Publications ({c} Cohort)")
                  for c in ["1st", "2nd", "3rd"]], ignore_index=True)
pubs = pubs[pd.to_numeric(pubs.ID, errors="coerce").notna()].astype({"ID": int}).reset_index(drop=True)
t = pubs["Type of Publication"].astype(str).str.strip().str.lower()
cat = pd.Series(None, index=pubs.index, dtype=object)
cat[t.str.contains("original|protocol|case|research article|research report")] = "Research"
cat[t.str.contains("debate|editorial|comment|perspective|letter|opinion")] = "Opinion/Debate"
cat[t.str.contains("review|chapter|overview")] = "Knowledge"
cat[t.str.contains("opportunistic")] = "Research"        # ID 16: Original Research (coder-confirmed)
cat[t.str.contains("^2025$", regex=True)] = "Knowledge"  # ID 28: narrative review (coder-confirmed)
cat[t.str.contains("preprint|conference|poster|proffered")] = "EXCLUDED"
pubs["cat"] = cat
kept = pubs[pubs.cat.isin(["Research", "Opinion/Debate", "Knowledge"])].merge(fin[["ID", "final"]], on="ID")

acts = pd.concat([pd.read_excel(XLSX, sheet_name=f"AI Activities ({c} Cohort)")
                  for c in ["1st", "2nd", "3rd"]], ignore_index=True)
acts = acts[pd.to_numeric(acts.ID, errors="coerce").notna()].astype({"ID": int})
acts = acts[~acts["Sort of Activity"].astype(str).str.contains("no evidence", case=False)]

data = {}

# ---- Table S2: rules and match counts ----
hits, assigned = apply_rules(df)
data["S2"] = {
    "hits_per_rule": hits.sum().astype(int).to_dict(),
    "unique": int((hits.sum(axis=1) == 1).sum()),
    "consensus": int((hits.sum(axis=1) != 1).sum()),
}

# ---- Table S3: stability metrics (from persona_clustering runs) ----
s3 = {}
for name, active in [("A", pc.ACTIVE_A), ("B", pc.ACTIVE_B)]:
    X = df[active]
    coords, _ = pc.mca_coords(X)
    sil = {k: round(s, 3) for k, s in pc.silhouette_scan(coords).items()}
    k = max(sil, key=sil.get)
    from scipy.spatial.distance import pdist, squareform
    from sklearn.metrics import adjusted_rand_score
    lab = pc.ward_labels(coords, k)
    s3[name] = {
        "n_active": len(active), "silhouette": sil, "k": k,
        "sizes": np.bincount(lab)[1:].tolist(),
        "jaccard": pc.boot_jaccard(X, k).round(2).tolist(),
        "loo": [round(v, 2) for v in pc.loo_ari(X, k)],
        "ari_pam": round(adjusted_rand_score(
            lab, pc.pam(squareform(pdist(X.values, metric="hamming")), k)), 2),
    }
data["S3"] = s3

# ---- Table S4: adjudication summary (rule combination x final type) ----
adj = pd.read_csv(OUT / "adjudication_worksheet.csv")[["ID", "matched_rules"]] \
    .merge(fin[["ID", "final"]], on="ID")
data["S4"] = (adj.groupby(["matched_rules", "final"]).size()
              .reset_index(name="n").to_dict("records"))

# ---- Table S5: extended persona characteristics ----
pub_n = kept.groupby("ID").size()
act_n = acts.groupby("ID").size()
cit = pd.to_numeric(kept["Citations "], errors="coerce").groupby(kept.ID).sum()
cit[16] = cit.get(16, 0) + 34  # citations of shifted ID-16 row
s5 = {}
for p in ORDER:
    g = df[df.final == p]
    pn = g.ID.map(pub_n).fillna(0).astype(int)
    an = g.ID.map(act_n).fillna(0).astype(int)
    pcat = kept[kept.final == p].cat.value_counts()
    s5[p] = {
        "n": len(g), "cohorts": [int((g.Cohort == c).sum()) for c in (1, 2, 3)],
        "pubs": f"{pn.median():.0f} ({pn.min()}–{pn.max()}); {pn.sum()}",
        "types_RDK": [int(pcat.get(c, 0)) for c in ("Research", "Opinion/Debate", "Knowledge")],
        "acts": f"{an.median():.0f} ({an.min()}–{an.max()}); {an.sum()}",
        "citations": int(g.ID.map(cit).fillna(0).sum()),
        "prevalence": {v: round(float(g[v].mean()), 2) for v in ACTIVE},
    }
data["S5"] = s5
w, b = homogeneity(df, df.final)
data["homogeneity"] = [round(w, 2), round(b, 2)]
(OUT / "supp_data.json").write_text(json.dumps(data, indent=1))

# ---- Figures S1-S3 ----
def fig_s1():
    fig, ax = plt.subplots(figsize=(7, 3))
    xpos, ticks = 0, []
    for name in ["A", "B"]:
        jac = s3[name]["jaccard"]
        x = np.arange(len(jac)) + xpos
        ax.bar(x, jac, color="#9e9e9e", edgecolor="black", linewidth=0.5)
        ticks += [(xi, f"C{i+1}") for i, xi in enumerate(x)]
        ax.text(x.mean(), 1.04, f"Variant {name} (k={s3[name]['k']})", ha="center")
        xpos += len(jac) + 1
    ax.axhline(0.75, ls="--", color="black", lw=1)
    ax.text(xpos - 1, 0.77, "stability threshold 0.75", ha="right", fontsize=8)
    ax.set_xticks([t[0] for t in ticks], [t[1] for t in ticks], fontsize=7)
    ax.set_ylabel("Bootstrap Jaccard similarity"), ax.set_ylim(0, 1.12)
    fig.tight_layout(), fig.savefig(OUT / "supp_fig_S1.png", dpi=300)

def fig_s2():
    coords, _ = pc.mca_coords(df[pc.ACTIVE_B])
    lab = pc.ward_labels(coords, 6)
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    for c, mk in zip(range(1, 7), ["o", "s", "^", "D", "v", "P"]):
        m = lab == c
        ax.scatter(coords[m, 0], coords[m, 1], marker=mk, alpha=0.8,
                   label=f"Cluster {c} (n={m.sum()})")
    ax.set_xlabel("MCA dimension 1"), ax.set_ylabel("MCA dimension 2")
    ax.legend(fontsize=7)
    fig.tight_layout(), fig.savefig(OUT / "supp_fig_S2.png", dpi=300)

def fig_s3():
    S = {"Career pathway score": df[["Industry", "Teaching", "FurtherEd", "FellowProg", "IndivFellow"]].sum(1),
         "Publication score": df[["PubResearch", "PubDebate", "PubTheory"]].sum(1),
         "Activity score": df[["Speaker", "Writing", "Policy", "Influencer", "ResearchAct", "MedTech"]].sum(1)}
    keys = list(S)
    fig, axes = plt.subplots(1, 3, figsize=(9, 3))
    for ax, (x, y) in zip(axes, [(0, 1), (0, 2), (1, 2)]):
        cnt = pd.crosstab(S[keys[x]], S[keys[y]]).stack()
        cnt = cnt[cnt > 0]
        ax.scatter(cnt.index.get_level_values(0), cnt.index.get_level_values(1),
                   s=cnt.values * 30, color="#666666", alpha=0.7)
        ax.set_xlabel(keys[x]), ax.set_ylabel(keys[y])
    fig.tight_layout(), fig.savefig(OUT / "supp_fig_S3.png", dpi=300)

LABELS = {  # English display labels for the active indicators
    "Industry": "Med-tech industry role", "Teaching": "Teaching",
    "FurtherEd": "Further AI education", "FellowProg": "Structured programme",
    "IndivFellow": "Individual research fellowship",
    "PubResearch": "Publications: research", "PubDebate": "Publications: opinion/debate",
    "PubTheory": "Publications: knowledge", "Speaker": "Expert speaking",
    "Writing": "Written opinion sharing", "Policy": "Policy engagement",
    "ResearchAct": "Research activities",
}

def fig_s4():
    prev = pd.DataFrame({f"{p}\n(n={D['n']})": {LABELS[v]: D["prevalence"][v] for v in ACTIVE}
                         for p, D in ((p, data["S5"][p]) for p in ORDER)})
    fig, ax = plt.subplots(figsize=(7.5, 5))
    im = ax.imshow(prev, cmap="Greys", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(prev.columns)), prev.columns, fontsize=8,
                  rotation=25, ha="right")
    ax.set_yticks(range(len(prev.index)), prev.index, fontsize=8)
    for i in range(prev.shape[0]):
        for j in range(prev.shape[1]):
            v = prev.iloc[i, j]
            ax.text(j, i, f"{v:.0%}", ha="center", va="center", fontsize=7,
                    color="white" if v > 0.55 else "black")
    fig.colorbar(im, shrink=0.7, label="Prevalence")
    fig.tight_layout(), fig.savefig(OUT / "supp_fig_S4.png", dpi=300)

fig_s1(), fig_s2(), fig_s3(), fig_s4()
print("supp_data.json + Figures S1-S4 geschrieben")
