"""Offline empirical evaluation suite for BKT recovery, next-answer prediction, and adaptive selection."""

from config import ensure_dirs,REPORTS_DIR
from datetime import datetime,timezone
from engine.bkt import fit_params,predict_correct,update
from engine.graph import PrereqGraph
from engine.models import BktParams
from engine.selector import ThompsonSelector
from json import dumps,JSONDecodeError,loads
from numpy import array,clip,float64,mean as np_mean,percentile,zeros
from numpy.random import default_rng
from pathlib import Path
from repository.bank_loader import DEFAULT_TEMPLATE_PATH,load_template_json
from service.real_data import load_cached_real_evaluation,REAL_DATA_REPORT_PATH,run_real_data_evaluation
from sklearn.metrics import log_loss,roc_auc_score
from time import perf_counter
from typing import Any

EVALUATION_REPORT_PATH=REPORTS_DIR/"evaluation.json"
DEFAULT_EVAL_PARAMS=BktParams(p_init=0.25,p_learn=0.18,p_guess=0.15,p_slip=0.10)

def _simulate_single_skill(
    rng:Any,
    n_students:int,
    n_steps:int,
    params:BktParams,
)->list[list[int]]:
    """Simulate binary practice sequences on one skill with known BKT parameters."""
    sequences:list[list[int]]=[]
    for _ in range(n_students):
        known=bool(rng.random()<params.p_init)
        seq:list[int]=[]
        for _ in range(n_steps):
            p_corr=(1.0-params.p_slip) if known else params.p_guess
            obs=1 if rng.random()<p_corr else 0
            seq.append(obs)
            if not known and rng.random()<params.p_learn:
                known=True
        sequences.append(seq)
    return sequences

def _run_param_recovery(sequences:list[list[int]],true_params:BktParams)->tuple[dict[str,Any],BktParams]:
    """Experiment (a): fit BKT parameters on simulated sequences and measure absolute errors."""
    fitted=fit_params(sequences)
    true_d={
        "p_init":round(true_params.p_init,4),
        "p_learn":round(true_params.p_learn,4),
        "p_guess":round(true_params.p_guess,4),
        "p_slip":round(true_params.p_slip,4),
    }
    fit_d={
        "p_init":round(fitted.p_init,4),
        "p_learn":round(fitted.p_learn,4),
        "p_guess":round(fitted.p_guess,4),
        "p_slip":round(fitted.p_slip,4),
    }
    err_d={k:round(abs(true_d[k]-fit_d[k]),4) for k in true_d}
    mae=round(sum(err_d.values())/4.0,4)
    return {
        "n_students":len(sequences),
        "n_answers":len(sequences[0]) if sequences else 0,
        "true":true_d,
        "fitted":fit_d,
        "abs_error":err_d,
        "mean_abs_error":mae,
    },fitted

def _eval_binary_metrics(y_true:list[int],y_prob:list[float])->dict[str,float]:
    """Compute accuracy, ROC AUC, and log loss for probability predictions."""
    y_arr=array(y_true,dtype=int)
    p_arr=clip(array(y_prob,dtype=float64),1e-6,1.0-1e-6)
    acc=float(np_mean((p_arr>=0.5)==(y_arr==1)))
    auc=float(roc_auc_score(y_arr,p_arr)) if len(set(y_true))>1 else 0.5
    ll=float(log_loss(y_arr,p_arr))
    return {
        "accuracy":round(acc,4),
        "auc":round(auc,4),
        "log_loss":round(ll,4),
    }

def _run_next_answer_prediction(sequences:list[list[int]])->dict[str,Any]:
    """Experiment (b): 70/30 student-split next-answer prediction comparing BKT to two baselines."""
    split_idx=int(round(0.7*len(sequences)))
    train_seqs=sequences[:split_idx]
    test_seqs=sequences[split_idx:]
    fitted=fit_params(train_seqs)
    global_rate=float(clip(np_mean(array(train_seqs,dtype=float64)),1e-6,1.0-1e-6))

    y_true:list[int]=[]
    bkt_preds:list[float]=[]
    global_preds:list[float]=[]
    running_preds:list[float]=[]

    for seq in test_seqs:
        p=fitted.p_init
        hits=0
        seen=0
        for obs in seq:
            y_true.append(obs)
            bkt_preds.append(predict_correct(p,fitted))
            global_preds.append(global_rate)
            running_preds.append((hits/seen) if seen>0 else global_rate)
            p=update(p,bool(obs),fitted)
            seen+=1
            hits+=obs

    return {
        "train_students":len(train_seqs),
        "test_students":len(test_seqs),
        "n_predictions":len(y_true),
        "fitted_train_params":{
            "p_init":round(fitted.p_init,4),
            "p_learn":round(fitted.p_learn,4),
            "p_guess":round(fitted.p_guess,4),
            "p_slip":round(fitted.p_slip,4),
        },
        "models":{
            "bkt":_eval_binary_metrics(y_true,bkt_preds),
            "global_constant":_eval_binary_metrics(y_true,global_preds),
            "student_running_accuracy":_eval_binary_metrics(y_true,running_preds),
        },
    }

def _build_ai_graph()->tuple[PrereqGraph,dict[int,float]]:
    """Build Artificial Intelligence prerequisite DAG and exam weights from template JSON."""
    raw=load_template_json(DEFAULT_TEMPLATE_PATH)
    topics=raw["topics"]
    name_to_id={str(item["name"]).strip():idx for idx,item in enumerate(topics)}
    graph=PrereqGraph()
    weights:dict[int,float]={}
    for idx,item in enumerate(topics):
        graph.add_topic(idx)
        weights[idx]=float(item["weight"])
        for pre_name in item.get("prerequisites",[]):
            graph.add_edge(name_to_id[str(pre_name).strip()],idx)
    return graph,weights

def _run_adaptive_vs_random(rng:Any,n_students:int=200,n_steps:int=60)->dict[str,Any]:
    """Experiment (c): compare Thompson+prerequisite selection against uniform random over AI template."""
    graph,weights=_build_ai_graph()
    n_topics=len(weights)
    target_count=int((0.8*n_topics)+0.9999)
    sim_params=DEFAULT_EVAL_PARAMS

    adapt_finals:list[float]=[]
    rand_finals:list[float]=[]
    adapt_steps_80:list[int]=[]
    rand_steps_80:list[int]=[]
    adapt_curve=zeros(n_steps,dtype=float64)
    rand_curve=zeros(n_steps,dtype=float64)

    for s_idx in range(n_students):
        init_known=[bool(rng.random()<sim_params.p_init) for _ in range(n_topics)]
        # Paired RNG streams so both policies face comparable stochasticity per student
        rng_a=default_rng(int(rng.integers(0,2**31-1)))
        rng_b=default_rng(int(rng.integers(0,2**31-1)))
        selector=ThompsonSelector(seed=1000+s_idx)

        true_a=list(init_known)
        est_a={tid:sim_params.p_init for tid in range(n_topics)}
        reached_a:int|None=None
        for step in range(n_steps):
            unlocked=graph.unlocked(est_a,threshold=0.6)
            if not unlocked:
                unlocked=list(range(n_topics))
            tid=selector.select(unlocked,est_a,weights=weights)
            assert tid is not None
            p_corr=(1.0-sim_params.p_slip) if true_a[tid] else sim_params.p_guess
            obs=bool(rng_a.random()<p_corr)
            selector.record(tid,obs)
            est_a[tid]=update(est_a[tid],obs,sim_params)
            if not true_a[tid] and rng_a.random()<sim_params.p_learn:
                true_a[tid]=True
            mean_true_a=sum(1.0 if k else 0.0 for k in true_a)/n_topics
            adapt_curve[step]+=mean_true_a
            if reached_a is None and sum(1 for k in true_a if k)>=target_count:
                reached_a=step+1
        adapt_finals.append(sum(1.0 if k else 0.0 for k in true_a)/n_topics)
        if reached_a is not None:
            adapt_steps_80.append(reached_a)

        true_b=list(init_known)
        est_b={tid:sim_params.p_init for tid in range(n_topics)}
        reached_b:int|None=None
        for step in range(n_steps):
            tid=int(rng_b.integers(0,n_topics))
            p_corr=(1.0-sim_params.p_slip) if true_b[tid] else sim_params.p_guess
            obs=bool(rng_b.random()<p_corr)
            est_b[tid]=update(est_b[tid],obs,sim_params)
            if not true_b[tid] and rng_b.random()<sim_params.p_learn:
                true_b[tid]=True
            mean_true_b=sum(1.0 if k else 0.0 for k in true_b)/n_topics
            rand_curve[step]+=mean_true_b
            if reached_b is None and sum(1 for k in true_b if k)>=target_count:
                reached_b=step+1
        rand_finals.append(sum(1.0 if k else 0.0 for k in true_b)/n_topics)
        if reached_b is not None:
            rand_steps_80.append(reached_b)

    adapt_curve/=float(n_students)
    rand_curve/=float(n_students)

    diffs=array(adapt_finals,dtype=float64)-array(rand_finals,dtype=float64)
    mean_diff=float(np_mean(diffs))
    boot_means=zeros(1000,dtype=float64)
    for b in range(1000):
        idx=rng.integers(0,n_students,size=n_students)
        boot_means[b]=float(np_mean(diffs[idx]))
    ci_low=float(percentile(boot_means,2.5))
    ci_high=float(percentile(boot_means,97.5))

    if ci_low>0.0:
        verdict="Adaptive Thompson selection outperformed random topic selection with a positive 95% bootstrap CI."
    elif ci_high<0.0:
        verdict="Random topic selection outperformed adaptive selection on this 60-step horizon (95% bootstrap CI below zero)."
    else:
        verdict="Adaptive and random policies showed no statistically clear difference (95% bootstrap CI spans zero)."

    return {
        "n_students":n_students,
        "n_steps":n_steps,
        "n_topics":n_topics,
        "adaptive":{
            "mean_final_true_mastery":round(float(np_mean(adapt_finals)),4),
            "mean_steps_to_80pct":round(float(np_mean(adapt_steps_80)),2) if adapt_steps_80 else None,
            "students_reaching_80pct":len(adapt_steps_80),
        },
        "random":{
            "mean_final_true_mastery":round(float(np_mean(rand_finals)),4),
            "mean_steps_to_80pct":round(float(np_mean(rand_steps_80)),2) if rand_steps_80 else None,
            "students_reaching_80pct":len(rand_steps_80),
        },
        "paired_mean_diff":round(mean_diff,4),
        "bootstrap_ci_95":[round(ci_low,4),round(ci_high,4)],
        "verdict":verdict,
        "adaptive_curve":[round(float(x),4) for x in adapt_curve],
        "random_curve":[round(float(x),4) for x in rand_curve],
    }

def load_cached_evaluation(report_path:Path|None=None)->dict[str,Any]|None:
    """Load previously saved evaluation JSON if present and valid."""
    target=report_path if report_path is not None else EVALUATION_REPORT_PATH
    if not target.is_file():
        return None
    try:
        data=loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else None
    except (OSError,JSONDecodeError):
        return None

def run_evaluation(seed:int=42,report_path:Path|None=None)->dict[str,Any]:
    """Run all 3 simulated BKT/selection experiments deterministically and persist evaluation.json."""
    t0=perf_counter()
    rng=default_rng(seed)
    sequences=_simulate_single_skill(rng,n_students=300,n_steps=40,params=DEFAULT_EVAL_PARAMS)
    exp_a,_=_run_param_recovery(sequences,DEFAULT_EVAL_PARAMS)
    exp_b=_run_next_answer_prediction(sequences)
    exp_c=_run_adaptive_vs_random(rng,n_students=200,n_steps=60)
    elapsed=round(perf_counter()-t0,3)

    result:dict[str,Any]={
        "seed":seed,
        "generated_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runtime_seconds":elapsed,
        "parameter_recovery":exp_a,
        "next_answer_prediction":exp_b,
        "adaptive_vs_random":exp_c,
    }

    target=report_path if report_path is not None else EVALUATION_REPORT_PATH
    if report_path is None:
        ensure_dirs()
    else:
        target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(dumps(result,indent=2),encoding="utf-8")
    return result
