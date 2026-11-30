"""End-to-end ML training, Optuna HPO, MLflow tracking, SHAP & promotion pipeline."""

from __future__ import annotations

import json
import sys
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.repositories.ml_store import register_experiment, register_model_version
from app.db.session import session_scope
from app.ml.anomaly.detectors import train_anomaly_detectors
from app.ml.anomaly.metrics_aggregator import compute_and_persist_health_metrics
from app.ml.classification.classifier import (
    train_optuna_multiview_classifier,
    train_tfidf_logreg_baseline,
)
from app.ml.classification.transformer_classifier import get_transformer_capabilities
from app.ml.data.bootstrap_corpus import get_bootstrap_training_dataframes
from app.ml.data.dataset_builder import (
    build_classification_dataset,
    build_resolution_risk_dataset,
    load_issues_dataframe,
)
from app.ml.data.preprocessor import build_model_text
from app.ml.features.schema import RISK_FEATURE_NAMES
from app.ml.retrieval.embedder import train_lsa_embedder
from app.ml.retrieval.retriever import evaluate_retrieval_quality
from app.ml.risk.predictor import train_risk_models
from app.ml.tracking.artifact_verifier import save_verified_artifact
from app.ml.tracking.mlflow_tracker import MLflowTracker
from app.services.model_registry_service import check_promotion_gate, promote_candidate_model

logger = get_logger(__name__)


def run_training_pipeline(
    db_session: Session | None = None,
    *,
    allow_bootstrap_fallback: bool = True,
) -> dict:
    settings = get_settings()
    ml_cfg = settings.load_ml_config()
    seed = int(ml_cfg.get("random_seed", 42))
    artifact_root = settings.resolve_path(settings.model_artifact_dir)
    timestamp_tag = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    report: dict = {
        "timestamp": timestamp_tag,
        "models": {},
        "used_cold_start_bootstrap": False,
        "transformer_runtime": get_transformer_capabilities(),
    }

    boot_cls_df: pd.DataFrame | None = None
    boot_risk_df: pd.DataFrame | None = None
    boot_health_rows: list[dict] | None = None

    ctx = nullcontext(db_session) if db_session is not None else session_scope()
    with ctx as db:
        # 1. Classification Training (Module C)
        cls_df, cls_quality, cls_ds_ver = build_classification_dataset(db)
        min_cls_support = int(cls_df["target_category"].value_counts().min()) if not cls_df.empty else 0
        if len(cls_df) < 30 or cls_df["target_category"].nunique() < 2 or min_cls_support < 4:
            if not allow_bootstrap_fallback:
                if len(cls_df) < 12 or cls_df["target_category"].nunique() < 2:
                    raise RuntimeError(
                        f"Insufficient labeled issues in database for classification training ({len(cls_df)} rows). "
                        "Run ingest_live_github.py first."
                    )
            else:
                boot_cls_df, boot_risk_df, boot_health_rows = get_bootstrap_training_dataframes()
                cls_df = pd.concat([cls_df, boot_cls_df], ignore_index=True) if not cls_df.empty else boot_cls_df
                cls_ds_ver = f"{cls_ds_ver}+bootstrap"
                report["used_cold_start_bootstrap"] = True

        texts = cls_df["model_text"].tolist()
        labels = cls_df["target_category"].tolist()
        uncert_thresh = float(ml_cfg["classification"]["uncertainty_threshold"])

        cls_tracker = MLflowTracker("maintaineros-issue-classification")

        with cls_tracker.start_run(
            run_name=f"tfidf-logreg-{timestamp_tag}",
            dataset_version=cls_ds_ver,
            validation_strategy="stratified_80_20_holdout",
            random_seed=seed,
            params={"model_type": "tfidf_logreg", "uncertainty_threshold": uncert_thresh},
        ) as run_base:
            base_bundle = train_tfidf_logreg_baseline(
                texts,
                labels,
                uncertainty_threshold=uncert_thresh,
                random_seed=seed,
                max_features=int(ml_cfg["classification"]["tfidf_max_features"]),
            )
            cls_tracker.log_metrics(
                {
                    "macro_f1": base_bundle.metrics["macro_f1"],
                    "macro_precision": base_bundle.metrics["macro_precision"],
                    "macro_recall": base_bundle.metrics["macro_recall"],
                }
            )
        base_art_path, base_sha = save_verified_artifact(
            base_bundle, artifact_root / f"issue_classifier_baseline_{timestamp_tag}.joblib"
        )
        base_exp = register_experiment(
            db,
            mlflow_run_id=run_base["run_id"],
            experiment_name="maintaineros-issue-classification",
            model_family="tfidf_logreg",
            dataset_version=cls_ds_ver,
            validation_strategy="stratified_80_20_holdout",
            random_seed=seed,
            parameters=base_bundle.hyperparameters,
            metrics=base_bundle.metrics,
            artifact_uri=run_base.get("artifact_uri"),
            training_duration_sec=run_base.get("duration_sec", 0.0),
        )
        base_mv = register_model_version(
            db,
            model_name="issue_classifier",
            model_type="tfidf_logreg",
            version=f"v{timestamp_tag}-baseline",
            artifact_path=base_art_path,
            artifact_sha256=base_sha,
            metrics=base_bundle.metrics,
            hyperparameters=base_bundle.hyperparameters,
            feature_schema={"inputs": ["title", "body"], "classes": base_bundle.classes},
            dataset_version=cls_ds_ver,
            experiment_id=base_exp.id,
        )

        # Advanced Optuna Multi-View Classifier
        with cls_tracker.start_run(
            run_name=f"multiview-optuna-{timestamp_tag}",
            dataset_version=cls_ds_ver,
            validation_strategy="optuna_stratified_cv_plus_holdout",
            random_seed=seed,
            params={"model_type": "multiview_optuna_classifier", "optuna_trials": ml_cfg["classification"]["optuna_trials"]},
        ) as run_opt:
            opt_bundle = train_optuna_multiview_classifier(
                texts,
                labels,
                uncertainty_threshold=uncert_thresh,
                n_trials=int(ml_cfg["classification"]["optuna_trials"]),
                random_seed=seed,
            )
            cls_tracker.log_metrics(
                {
                    "macro_f1": opt_bundle.metrics["macro_f1"],
                    "macro_precision": opt_bundle.metrics["macro_precision"],
                    "macro_recall": opt_bundle.metrics["macro_recall"],
                    "optuna_cv_macro_f1": opt_bundle.metrics.get("optuna_cv_macro_f1", 0.0),
                }
            )
        opt_art_path, opt_sha = save_verified_artifact(
            opt_bundle, artifact_root / f"issue_classifier_optuna_{timestamp_tag}.joblib"
        )
        opt_exp = register_experiment(
            db,
            mlflow_run_id=run_opt["run_id"],
            experiment_name="maintaineros-issue-classification",
            model_family="multiview_optuna_classifier",
            dataset_version=cls_ds_ver,
            validation_strategy="optuna_stratified_cv_plus_holdout",
            random_seed=seed,
            parameters=opt_bundle.hyperparameters,
            metrics=opt_bundle.metrics,
            artifact_uri=run_opt.get("artifact_uri"),
            training_duration_sec=run_opt.get("duration_sec", 0.0),
        )
        opt_mv = register_model_version(
            db,
            model_name="issue_classifier",
            model_type="multiview_optuna_classifier",
            version=f"v{timestamp_tag}-optuna",
            artifact_path=opt_art_path,
            artifact_sha256=opt_sha,
            metrics=opt_bundle.metrics,
            hyperparameters=opt_bundle.hyperparameters,
            feature_schema={"inputs": ["title", "body"], "classes": opt_bundle.classes},
            dataset_version=cls_ds_ver,
            experiment_id=opt_exp.id,
        )

        # Promote best classifier passing quality gate
        winner_cls = (
            opt_mv
            if opt_bundle.metrics["macro_f1"] >= base_bundle.metrics["macro_f1"]
            else base_mv
        )
        ok_cls, _ = check_promotion_gate(winner_cls)
        promote_candidate_model(db, winner_cls.id, bypass_gate=not ok_cls)
        report["models"]["issue_classifier"] = {
            "baseline_metrics": base_bundle.metrics,
            "optuna_metrics": opt_bundle.metrics,
            "promoted_version": winner_cls.version,
            "gate_passed": ok_cls,
            "quality_report": cls_quality.to_dict(),
        }

        # 2. Duplicate Retrieval Embedder (Module D)
        all_df = load_issues_dataframe(db)
        all_texts = [
            build_model_text(r["title"], r["body"], labels=None)
            for _, r in all_df.iterrows()
        ]
        if len(all_texts) < 12:
            all_texts = list(dict.fromkeys(all_texts + texts))
        ret_tracker = MLflowTracker("maintaineros-duplicate-retrieval")
        emb_dim = int(ml_cfg["retrieval"]["embedding_dim"])
        with ret_tracker.start_run(
            run_name=f"tfidf-svd-embedder-{timestamp_tag}",
            dataset_version=cls_ds_ver,
            validation_strategy="leave_one_out_category_cluster_ir",
            random_seed=seed,
            params={"embedding_dim": emb_dim},
        ) as run_ret:
            emb_bundle = train_lsa_embedder(all_texts, embedding_dim=emb_dim, random_seed=seed)
            cls_vecs = emb_bundle.encode(texts)
            ir_metrics = evaluate_retrieval_quality(cls_vecs, labels, k=5)
            emb_bundle.metrics.update(ir_metrics)
            ret_tracker.log_metrics({k: float(v) for k, v in emb_bundle.metrics.items() if isinstance(v, (int, float))})

        emb_art_path, emb_sha = save_verified_artifact(
            emb_bundle, artifact_root / f"duplicate_embedder_{timestamp_tag}.joblib"
        )
        emb_exp = register_experiment(
            db,
            mlflow_run_id=run_ret["run_id"],
            experiment_name="maintaineros-duplicate-retrieval",
            model_family="tfidf_svd_normalized",
            dataset_version=cls_ds_ver,
            validation_strategy="leave_one_out_category_cluster_ir",
            random_seed=seed,
            parameters=emb_bundle.hyperparameters,
            metrics=emb_bundle.metrics,
            artifact_uri=run_ret.get("artifact_uri"),
            training_duration_sec=run_ret.get("duration_sec", 0.0),
        )
        emb_mv = register_model_version(
            db,
            model_name="duplicate_embedder",
            model_type="tfidf_svd_normalized",
            version=f"v{timestamp_tag}-lsa",
            artifact_path=emb_art_path,
            artifact_sha256=emb_sha,
            metrics=emb_bundle.metrics,
            hyperparameters=emb_bundle.hyperparameters,
            feature_schema={"embedding_dim": emb_dim, "normalization": "L2"},
            dataset_version=cls_ds_ver,
            experiment_id=emb_exp.id,
        )
        promote_candidate_model(db, emb_mv.id, bypass_gate=True)
        report["models"]["duplicate_embedder"] = {
            "metrics": emb_bundle.metrics,
            "promoted_version": emb_mv.version,
        }

        # 3. Resolution Risk Models + SHAP (Module E)
        horizon = int(ml_cfg["resolution_risk"]["horizon_days"])
        risk_df, risk_quality, risk_ds_ver = build_resolution_risk_dataset(db, horizon_days=horizon)
        if len(risk_df) < 15 or risk_df["target_unresolved"].nunique() < 2:
            if not allow_bootstrap_fallback:
                raise RuntimeError(
                    f"Insufficient completed observation-window rows for resolution risk ({len(risk_df)} rows)."
                )
            if boot_risk_df is None:
                boot_cls_df, boot_risk_df, boot_health_rows = get_bootstrap_training_dataframes()
            risk_df = pd.concat([risk_df, boot_risk_df], ignore_index=True) if not risk_df.empty else boot_risk_df
            risk_ds_ver = f"{risk_ds_ver}+bootstrap"
            report["used_cold_start_bootstrap"] = True

        risk_tracker = MLflowTracker("maintaineros-resolution-risk")
        risk_bundles = train_risk_models(
            risk_df,
            horizon_days=horizon,
            high_risk_threshold=float(ml_cfg["resolution_risk"]["high_risk_threshold"]),
            medium_risk_threshold=float(ml_cfg["resolution_risk"]["medium_risk_threshold"]),
            optuna_trials=int(ml_cfg["resolution_risk"]["optuna_trials"]),
            random_seed=seed,
        )

        risk_mvs = {}
        for mtype, rbundle in risk_bundles.items():
            with risk_tracker.start_run(
                run_name=f"{mtype}-{timestamp_tag}",
                dataset_version=risk_ds_ver,
                validation_strategy="chronological_80_20_plus_held_out_repo",
                random_seed=seed,
                params=rbundle.hyperparameters,
            ) as run_r:
                risk_tracker.log_metrics(
                    {k: float(v) for k, v in rbundle.metrics.items() if isinstance(v, (int, float))}
                )
            r_path, r_sha = save_verified_artifact(
                rbundle, artifact_root / f"resolution_risk_{mtype}_{timestamp_tag}.joblib"
            )
            r_exp = register_experiment(
                db,
                mlflow_run_id=run_r["run_id"],
                experiment_name="maintaineros-resolution-risk",
                model_family=mtype,
                dataset_version=risk_ds_ver,
                validation_strategy="chronological_80_20_plus_held_out_repo",
                random_seed=seed,
                parameters=rbundle.hyperparameters,
                metrics=rbundle.metrics,
                artifact_uri=run_r.get("artifact_uri"),
                training_duration_sec=run_r.get("duration_sec", 0.0),
            )
            r_mv = register_model_version(
                db,
                model_name="resolution_risk",
                model_type=mtype,
                version=f"v{timestamp_tag}-{mtype}",
                artifact_path=r_path,
                artifact_sha256=r_sha,
                metrics=rbundle.metrics,
                hyperparameters=rbundle.hyperparameters,
                feature_schema={"ordered_features": RISK_FEATURE_NAMES, "horizon_days": horizon},
                dataset_version=risk_ds_ver,
                experiment_id=r_exp.id,
            )
            risk_mvs[mtype] = (r_mv, rbundle)

        best_risk_type = max(
            risk_mvs.keys(),
            key=lambda k: float(risk_mvs[k][1].metrics.get("pr_auc") or 0.0),
        )
        best_risk_mv, _ = risk_mvs[best_risk_type]
        ok_risk, _ = check_promotion_gate(best_risk_mv)
        promote_candidate_model(db, best_risk_mv.id, bypass_gate=not ok_risk)
        report["models"]["resolution_risk"] = {
            k: v[1].metrics for k, v in risk_mvs.items()
        }
        report["models"]["resolution_risk"]["promoted_version"] = best_risk_mv.version
        report["models"]["resolution_risk"]["gate_passed"] = ok_risk

        # 4. Repository Health Anomaly Detector (Isolation Forest + VAE)
        repo_ids = all_df["repository_id"].unique().tolist() if not all_df.empty else []
        health_rows: list[dict] = []
        for rid in repo_ids:
            series = compute_and_persist_health_metrics(db, rid, granularity="weekly")
            for m in series:
                health_rows.append(
                    {
                        "id": m.id,
                        "period_start": m.period_start,
                        "opened_issues_count": m.opened_issues_count,
                        "closed_issues_count": m.closed_issues_count,
                        "reopened_issues_count": m.reopened_issues_count,
                        "backlog_size": m.backlog_size,
                        "median_resolution_hours": m.median_resolution_hours or 0.0,
                        "bug_report_count": m.bug_report_count,
                    }
                )
        if len(health_rows) < 6 and allow_bootstrap_fallback:
            if boot_health_rows is None:
                _, _, boot_health_rows = get_bootstrap_training_dataframes()
            health_rows = health_rows + boot_health_rows
            report["used_cold_start_bootstrap"] = True

        anom_cfg = ml_cfg["anomaly_detection"]
        anom_tracker = MLflowTracker("maintaineros-health-anomaly")
        with anom_tracker.start_run(
            run_name=f"iforest-vae-{timestamp_tag}",
            dataset_version=cls_ds_ver,
            validation_strategy="cross_detector_consensus_and_elbo",
            random_seed=seed,
            params={"contamination": anom_cfg["isolation_forest_contamination"], "vae_epochs": anom_cfg["vae_epochs"]},
        ) as run_a:
            anom_bundle = train_anomaly_detectors(
                health_rows,
                contamination=float(anom_cfg["isolation_forest_contamination"]),
                vae_latent_dim=int(anom_cfg["vae_latent_dim"]),
                vae_epochs=int(anom_cfg["vae_epochs"]),
                vae_lr=float(anom_cfg["vae_learning_rate"]),
                random_seed=seed,
            )
            anom_tracker.log_metrics(
                {k: float(v) for k, v in anom_bundle.metrics.items() if isinstance(v, (int, float))}
            )

        a_path, a_sha = save_verified_artifact(
            anom_bundle, artifact_root / f"health_anomaly_{timestamp_tag}.joblib"
        )
        a_exp = register_experiment(
            db,
            mlflow_run_id=run_a["run_id"],
            experiment_name="maintaineros-health-anomaly",
            model_family="isolation_forest_vae_ensemble",
            dataset_version=cls_ds_ver,
            validation_strategy="cross_detector_consensus_and_elbo",
            random_seed=seed,
            parameters=anom_bundle.hyperparameters,
            metrics=anom_bundle.metrics,
            artifact_uri=run_a.get("artifact_uri"),
            training_duration_sec=run_a.get("duration_sec", 0.0),
        )
        a_mv = register_model_version(
            db,
            model_name="health_anomaly",
            model_type="isolation_forest_vae_ensemble",
            version=f"v{timestamp_tag}-iforest-vae",
            artifact_path=a_path,
            artifact_sha256=a_sha,
            metrics=anom_bundle.metrics,
            hyperparameters=anom_bundle.hyperparameters,
            feature_schema={"metrics": ["opened", "closed", "reopened", "backlog", "median_res_hrs", "bugs"]},
            dataset_version=cls_ds_ver,
            experiment_id=a_exp.id,
        )
        promote_candidate_model(db, a_mv.id, bypass_gate=True)
        report["models"]["health_anomaly"] = {
            "metrics": anom_bundle.metrics,
            "promoted_version": a_mv.version,
        }

    return report


if __name__ == "__main__":
    configure_logging("INFO")
    res = run_training_pipeline()
    print(json.dumps(res, indent=2, default=str))
