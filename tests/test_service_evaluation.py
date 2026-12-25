"""Tests for deterministic BKT recovery, next-answer prediction, and adaptive vs. random evaluation."""

from json import loads
from pathlib import Path
from service.evaluation import load_cached_evaluation,run_evaluation

def test_evaluation_determinism_schema_and_bounds(tmp_path:Path)->None:
    """Verify run_evaluation determinism, tolerance bounds, AUC range, JSON schema, and <5s speed."""
    out1=tmp_path/"eval1.json"
    out2=tmp_path/"eval2.json"

    r1=run_evaluation(seed=42,report_path=out1)
    r2=run_evaluation(seed=42,report_path=out2)

    assert r1["runtime_seconds"]<5.0
    assert r1["parameter_recovery"]==r2["parameter_recovery"]
    assert r1["next_answer_prediction"]==r2["next_answer_prediction"]
    assert r1["adaptive_vs_random"]==r2["adaptive_vs_random"]

    # Parameter recovery errors within coarse-grid tolerance
    rec=r1["parameter_recovery"]
    for key,err in rec["abs_error"].items():
        assert err<=0.12,f"Error too high for {key}: {err}"

    # Next-answer prediction AUC bounds and BKT beating global constant
    pred=r1["next_answer_prediction"]["models"]
    assert 0.5<pred["bkt"]["auc"]<=1.0
    assert 0.5<=pred["student_running_accuracy"]["auc"]<=1.0
    assert pred["bkt"]["log_loss"]<pred["global_constant"]["log_loss"]

    # Adaptive vs. random schema
    adv=r1["adaptive_vs_random"]
    assert len(adv["adaptive_curve"])==60
    assert len(adv["random_curve"])==60
    assert len(adv["bootstrap_ci_95"])==2
    assert adv["bootstrap_ci_95"][0]<=adv["paired_mean_diff"]<=adv["bootstrap_ci_95"][1]

    # Persisted JSON matches and loads cleanly
    loaded=load_cached_evaluation(out1)
    assert loaded is not None
    raw=loads(out1.read_text(encoding="utf-8"))
    assert raw["seed"]==42
    assert set(raw.keys())=={
        "seed",
        "generated_at",
        "runtime_seconds",
        "parameter_recovery",
        "next_answer_prediction",
        "adaptive_vs_random",
    }
