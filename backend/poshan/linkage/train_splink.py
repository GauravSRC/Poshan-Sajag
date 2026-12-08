"""Child-360 linkage: train a Splink 4 (DuckDB) model over the union of all sources, cluster records
into golden child IDs, evaluate against the hidden ground truth and export the review queue.

Pipeline-only (pandas, splink, duckdb). Outputs:
  artifacts/linkage/model.json        trained Splink model (for admin new-record matching)
  artifacts/linkage/records.parquet   normalised records (no hidden truth)
  artifacts/linkage/clusters.json     src_id -> golden child_id
  artifacts/linkage/review_pairs.json uncertain pairs (0.60-0.95) for worker confirmation
  artifacts/evidence/linkage.json     precision / recall / F1 / purity

Thresholds: >= 0.95 auto-link, 0.60-0.95 worker review, < 0.60 keep separate.
"""

from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd

from poshan.core.config import get_settings
from poshan.linkage.normalize import normalize_record

AUTO_LINK = 0.95
REVIEW_MIN = 0.60
SEED = 2026


def _settings() -> Any:
    import splink.comparison_level_library as cll
    import splink.comparison_library as cl
    from splink import SettingsCreator, block_on

    # A true match almost never has a completely different given name AND date of birth. Fixing these
    # m-probabilities (expert prior) stops shared household fields from linking siblings.
    given = cl.CustomComparison(
        output_column_name="given_name",
        comparison_levels=[
            cll.NullLevel("given_norm"),
            cll.ExactMatchLevel("given_norm"),
            cll.ExactMatchLevel("given_phon"),
            cll.JaroWinklerLevel("given_norm", 0.92),
            cll.JaroWinklerLevel("given_norm", 0.80),
            cll.ElseLevel().configure(m_probability=0.002, fix_m_probability=True),
        ],
    )
    dob = cl.CustomComparison(
        output_column_name="dob",
        comparison_levels=[
            cll.CustomLevel("(dob_l IS NULL AND dob_year_l IS NULL) OR (dob_r IS NULL AND dob_year_r IS NULL)",
                            "null").configure(is_null_level=True),
            cll.CustomLevel("dob_l = dob_r", "exact"),
            cll.CustomLevel(
                "dob_l IS NOT NULL AND dob_r IS NOT NULL AND substr(dob_l,1,4) = substr(dob_r,1,4) "
                "AND substr(dob_l,6,2) = substr(dob_r,9,2) AND substr(dob_l,9,2) = substr(dob_r,6,2)",
                "day-month swap"),
            cll.CustomLevel(
                "abs(date_diff('day', try_cast(dob_l AS DATE), try_cast(dob_r AS DATE))) <= 31", "within 31 days"),
            cll.CustomLevel("(dob_l IS NULL OR dob_r IS NULL) AND dob_year_l = dob_year_r", "year-only, same year"),
            cll.CustomLevel("(dob_l IS NULL OR dob_r IS NULL) AND abs(dob_year_l - dob_year_r) <= 1",
                            "year-only, +/-1 year"),
            cll.ElseLevel().configure(m_probability=0.002, fix_m_probability=True),
        ],
    )
    # Mother's name, father's name and the family phone are household attributes shared by siblings,
    # so they enter as ONE comparison instead of three "independent" pieces of evidence.
    household = cl.CustomComparison(
        output_column_name="household",
        comparison_levels=[
            cll.CustomLevel(
                "(mother_phon_l IS NULL OR mother_phon_r IS NULL) AND (father_phon_l IS NULL OR father_phon_r IS NULL) "
                "AND (phone_hash_l IS NULL OR phone_hash_r IS NULL)", "null").configure(is_null_level=True),
            cll.CustomLevel("phone_hash_l = phone_hash_r AND (mother_phon_l = mother_phon_r OR father_phon_l = father_phon_r)",
                            "phone + parent name"),
            cll.CustomLevel("phone_hash_l = phone_hash_r", "phone only"),
            cll.CustomLevel("mother_phon_l = mother_phon_r OR father_phon_l = father_phon_r", "parent name"),
            cll.CustomLevel("jaro_winkler_similarity(mother_norm_l, mother_norm_r) >= 0.88", "mother name similar"),
            cll.ElseLevel(),
        ],
    )
    return SettingsCreator(
        link_type="dedupe_only",
        unique_id_column_name="unique_id",
        comparisons=[given, dob, household, cl.ExactMatch("sex"), cl.ExactMatch("awc")],
        blocking_rules_to_generate_predictions=[
            block_on("awc", "given_init"),
            block_on("awc", "dob_year"),
            block_on("phone_hash"),
            block_on("mother_phon", "dob_year"),
        ],
        retain_intermediate_calculation_columns=True,
        additional_columns_to_retain=["source"],
    )


def load_records(data_dir: Path) -> tuple[pd.DataFrame, pd.Series]:
    awcs = json.loads((data_dir / "awcs.json").read_text(encoding="utf-8"))
    village_to_awc = {a["village"].lower(): f"{a['num']:02d}" for a in awcs}
    raw = pd.read_parquet(data_dir / "source_records.parquet")
    truth = raw.set_index("src_id")["truth_child_id"]
    recs = [normalize_record(r, village_to_awc) for r in raw.drop(columns=["truth_child_id"]).to_dict("records")]
    df = pd.DataFrame(recs)
    return df, truth


def train(df: pd.DataFrame) -> tuple[Any, pd.DataFrame]:
    from splink import DuckDBAPI, Linker, block_on

    logging.getLogger("splink").setLevel(logging.WARNING)
    linker = Linker(df, _settings(), DuckDBAPI(), set_up_basic_logging=False)
    linker.training.estimate_probability_two_random_records_match(
        [block_on("given_phon", "dob"), block_on("phone_hash", "dob")], recall=0.6)
    linker.training.estimate_u_using_random_sampling(max_pairs=3e6, seed=SEED)
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("dob"))
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("awc", "given_phon"))
    preds = linker.inference.predict(threshold_match_probability=0.2)
    return linker, preds


def _pairs(groups: dict[str, list[str]]) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for ids in groups.values():
        for a, b in combinations(sorted(ids), 2):
            out.add((a, b))
    return out


def evaluate(pred: pd.DataFrame, clusters: dict[str, str], truth: pd.Series) -> dict[str, Any]:
    true_groups: dict[str, list[str]] = defaultdict(list)
    for sid, tid in truth.items():
        true_groups[str(tid)].append(str(sid))
    true_pairs = _pairs(true_groups)

    def prf(pred_pairs: set[tuple[str, str]]) -> dict[str, float]:
        tp = len(pred_pairs & true_pairs)
        p = tp / len(pred_pairs) if pred_pairs else 0.0
        r = tp / len(true_pairs) if true_pairs else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "pairs": len(pred_pairs)}

    direct = {tuple(sorted((a, b))) for a, b, p in zip(pred["unique_id_l"], pred["unique_id_r"],
                                                        pred["match_probability"], strict=True) if p >= AUTO_LINK}
    cl_groups: dict[str, list[str]] = defaultdict(list)
    for sid, cid in clusters.items():
        cl_groups[cid].append(sid)
    cluster_pairs = _pairs(cl_groups)
    purity_num = sum(Counter(truth[s] for s in ids).most_common(1)[0][1] for ids in cl_groups.values())
    # how many true children are split across >1 cluster
    split = sum(1 for ids in true_groups.values() if len({clusters[s] for s in ids}) > 1)
    by_threshold = {}
    for t in (0.5, 0.6, 0.8, 0.9, 0.95, 0.99):
        pp = {tuple(sorted((a, b))) for a, b, p in zip(pred["unique_id_l"], pred["unique_id_r"],
                                                        pred["match_probability"], strict=True) if p >= t}
        by_threshold[str(t)] = prf(pp)  # type: ignore[arg-type]
    return {
        "pairwise_at_auto_link": prf(direct),  # type: ignore[arg-type]
        "clustered_pairs": prf(cluster_pairs),
        "cluster_purity": round(purity_num / len(clusters), 4),
        "true_children": len(true_groups),
        "clusters": len(cl_groups),
        "true_children_split": split,
        "by_threshold": by_threshold,
    }


def golden_ids(df: pd.DataFrame, clusters: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Map raw cluster ids to pseudonymous golden ids PS-<awc>-<seq>. Clusters with no Poshan Tracker
    record are not enrolled children; they are returned separately as orphans."""
    by_cluster: dict[str, list[dict[str, Any]]] = defaultdict(list)
    recs = df.set_index("unique_id").to_dict("index")
    for sid, cid in clusters.items():
        by_cluster[cid].append({"src_id": sid, **recs[sid]})
    enrolled = []
    orphans: list[str] = []
    for cid, members in by_cluster.items():
        pts = sorted(m["src_id"] for m in members if m["source"] == "pt")
        if pts:
            awc = Counter(m["awc"] for m in members if m["awc"]).most_common(1)[0][0]
            enrolled.append((awc, pts[0], cid))
        else:
            orphans.append(cid)
    enrolled.sort()
    seq: Counter[str] = Counter()
    mapping: dict[str, str] = {}
    for awc, _pt, cid in enrolled:
        seq[awc] += 1
        mapping[cid] = f"PS-{awc}-{seq[awc]:04d}"
    return mapping, orphans


def review_pairs(pred: pd.DataFrame, clusters: dict[str, str], golden: dict[str, str], df: pd.DataFrame,
                 linker: Any) -> list[dict[str, Any]]:
    recs = df.set_index("unique_id").to_dict("index")
    out = []
    cand = pred[(pred["match_probability"] >= REVIEW_MIN) & (pred["match_probability"] < AUTO_LINK)]
    for row in cand.sort_values("match_probability", ascending=False).itertuples():
        a, b = row.unique_id_l, row.unique_id_r
        ca, cb = clusters[a], clusters[b]
        if ca == cb:
            continue
        ga, gb = golden.get(ca), golden.get(cb)
        if ga is None and gb is None:
            continue
        if ga is None:  # put the enrolled child on the left
            a, b, ca, cb, ga, gb = b, a, cb, ca, gb, ga
        gamma = {c: int(getattr(row, f"gamma_{c}")) for c in ("given_name", "dob", "household", "sex", "awc")}
        out.append({
            "pair_id": f"LP-{len(out) + 1:04d}",
            "left": {"src_id": a, "golden_id": ga, **{k: recs[a][k] for k in ("source", "given_norm", "mother_norm",
                                                                             "father_norm", "dob", "dob_year", "sex", "awc")}},
            "right": {"src_id": b, "golden_id": gb, **{k: recs[b][k] for k in ("source", "given_norm", "mother_norm",
                                                                              "father_norm", "dob", "dob_year", "sex", "awc")}},
            "match_probability": round(float(row.match_probability), 4),
            "match_weight": round(float(row.match_weight), 2),
            "gamma": gamma,
            "question": "family" if recs[b]["source"] == "family_id" else "child",
        })
    return out


def run() -> dict[str, Any]:
    s = get_settings()
    data_dir, out_dir = s.artifacts_dir / "data", s.artifacts_dir / "linkage"
    out_dir.mkdir(parents=True, exist_ok=True)
    df, truth = load_records(data_dir)
    linker, preds = train(df)
    pred_df = preds.as_pandas_dataframe()
    clustered = linker.clustering.cluster_pairwise_predictions_at_threshold(preds, threshold_match_probability=AUTO_LINK)
    cl_df = clustered.as_pandas_dataframe()[["unique_id", "cluster_id"]]
    clusters = {str(u): str(c) for u, c in zip(cl_df["unique_id"], cl_df["cluster_id"], strict=True)}
    metrics = evaluate(pred_df, clusters, truth)
    golden, orphans = golden_ids(df, clusters)
    pairs = review_pairs(pred_df, clusters, golden, df, linker)
    src_to_golden = {sid: golden.get(cid) for sid, cid in clusters.items()}
    model = _stable(linker.misc.save_model_to_json())
    model["linker_uid"] = "poshan-link"  # Splink draws a random id; fix it so rebuilds are byte-identical
    (out_dir / "model.json").write_text(json.dumps(model, indent=2), encoding="utf-8", newline="\n")
    df.to_parquet(out_dir / "records.parquet", index=False)
    (out_dir / "clusters.json").write_text(json.dumps(
        {"auto_link_threshold": AUTO_LINK, "src_to_child": dict(sorted(src_to_golden.items())),
         "orphan_records": sorted(s for s, c in clusters.items() if c in set(orphans))}, indent=0), encoding="utf-8", newline="\n")
    (out_dir / "review_pairs.json").write_text(json.dumps(pairs, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    lambda_ = model.get("probability_two_random_records_match")
    evidence = {
        "synthetic": True,
        "method": "Splink 4 (DuckDB) Fellegi-Sunter, u by random sampling, m by EM; clustering at 0.95",
        "thresholds": {"auto_link": AUTO_LINK, "review_min": REVIEW_MIN},
        "records": int(len(df)),
        "sources": df["source"].value_counts().to_dict(),
        "golden_children": len(golden),
        "orphan_records": sum(1 for c in clusters.values() if c in set(orphans)),
        "review_pairs": len(pairs),
        "prior_match_probability": lambda_,
        **metrics,
    }
    ev_path = s.artifacts_dir / "evidence" / "linkage.json"
    ev_path.parent.mkdir(parents=True, exist_ok=True)
    ev_path.write_text(json.dumps(evidence, indent=1), encoding="utf-8", newline="\n")
    return evidence


def _stable(obj: Any) -> Any:
    """Round floats to 12 significant digits: parallel aggregation leaves last-digit noise."""
    if isinstance(obj, float):
        return float(f"{obj:.12g}")
    if isinstance(obj, dict):
        return {k: _stable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stable(v) for v in obj]
    return obj


def main() -> dict[str, Any]:
    ev = run()
    print(json.dumps({k: v for k, v in ev.items() if k != "by_threshold"}, indent=1))
    return ev


if __name__ == "__main__":
    main()
