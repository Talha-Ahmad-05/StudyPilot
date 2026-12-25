"""Real-world educational dataset loader, BKT evaluator, and model_versions logger."""

from collections.abc import Callable
from config import DATA_DIR,ensure_dirs,get_logger,REPORTS_DIR
from csv import reader as csv_reader
from datetime import datetime,timezone
from engine.bkt import fit_params,predict_correct,update
from engine.models import BktParams
from json import dumps,JSONDecodeError,loads
from numpy import array,clip,float64,mean as np_mean,median as np_median
from numpy.random import default_rng
from pandas import DataFrame,read_csv,to_numeric
from pathlib import Path
from repository.database import get_connection,init_database
from sklearn.metrics import log_loss,roc_auc_score
from threading import Event
from time import perf_counter
from typing import Any

DATASETS_DIR=DATA_DIR/"datasets"
REAL_DATA_REPORT_PATH=REPORTS_DIR/"real_data_evaluation.json"
MAX_FILE_BYTES=200*1024*1024
_logger=get_logger("real_data")

def _check_abort(cancel_event:Event|None,deadline:float|None)->None:
    """Raise InterruptedError on cancellation or TimeoutError on hard timeout."""
    if cancel_event is not None and cancel_event.is_set():
        raise InterruptedError("Real-data evaluation cancelled by user.")
    if deadline is not None and perf_counter()>deadline:
        raise TimeoutError("Real-data evaluation exceeded the 4-minute hard timeout.")

def _read_header(csv_path:Path)->tuple[list[str],str]:
    """Read CSV header row trying utf-8 then latin-1 encoding."""
    for enc in ("utf-8","latin-1"):
        try:
            with csv_path.open("r",encoding=enc,newline="") as fh:
                row=next(csv_reader(fh),[])
            return [col.strip().lstrip("\ufeff") for col in row],enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Unable to decode header of {csv_path.name}")

def detect_dataset_schema(headers:list[str])->dict[str,str|None]|None:
    """Detect ASSISTments 2009, ASSISTments 2015, or Statics2011 schema from CSV headers."""
    clean={h.strip().lstrip("\ufeff"):h.strip().lstrip("\ufeff") for h in headers}
    lower_map={k.lower():v for k,v in clean.items()}

    if {"user_id","skill_name","correct","order_id"}.issubset(lower_map):
        return {
            "schema":"assistments_2009",
            "label":"ASSISTments 2009-2010",
            "user_col":lower_map["user_id"],
            "skill_col":lower_map["skill_name"],
            "correct_col":lower_map["correct"],
            "order_col":lower_map["order_id"],
        }

    if {"user_id","correct"}.issubset(lower_map):
        skill_col=lower_map.get("sequence_id") or lower_map.get("skill") or lower_map.get("skill_id")
        if skill_col is not None:
            order_col=lower_map.get("order_id") or lower_map.get("log_id") or lower_map.get("ms_first_response")
            return {
                "schema":"assistments_2015",
                "label":"ASSISTments 2015",
                "user_col":lower_map["user_id"],
                "skill_col":skill_col,
                "correct_col":lower_map["correct"],
                "order_col":order_col,
            }

    if {"anon student id","correct first attempt"}.issubset(lower_map):
        kc_col=None
        for cand in ("kc (subskills)","kc (default)","kc","step name","step"):
            if cand in lower_map:
                kc_col=lower_map[cand]
                break
        if kc_col is None:
            for lk,orig in lower_map.items():
                if lk.startswith("kc"):
                    kc_col=orig
                    break
        if kc_col is not None:
            order_col=lower_map.get("time") or lower_map.get("transaction id") or lower_map.get("step start time")
            return {
                "schema":"statics_2011",
                "label":"Statics 2011",
                "user_col":lower_map["anon student id"],
                "skill_col":kc_col,
                "correct_col":lower_map["correct first attempt"],
                "order_col":order_col,
            }

    return None

def _finalize_preprocessed(
    df:Any,
    user_col:str,
    skill_col:str,
    correct_col:str,
    order_col:str|None,
    seed:int=42,
    top_skills:int=40,
    max_rows:int=150000,
)->dict[str,Any]:
    """Sort by user/order, keep top skills, and cap rows by deterministic student sampling."""
    if order_col and order_col in df.columns:
        df=df.sort_values([user_col,order_col],kind="mergesort")
    else:
        df=df.sort_values([user_col],kind="mergesort")

    top_idx=df[skill_col].value_counts().nlargest(top_skills).index
    df=df[df[skill_col].isin(top_idx)].copy()

    unique_users=sorted(df[user_col].unique().tolist())
    if len(df)>max_rows and unique_users:
        rng=default_rng(seed)
        perm=rng.permutation(len(unique_users))
        counts=df[user_col].value_counts().to_dict()
        chosen:list[str]=[]
        running=0
        for idx in perm:
            uid=unique_users[int(idx)]
            cnt=int(counts.get(uid,0))
            if chosen and running+cnt>max_rows:
                continue
            chosen.append(uid)
            running+=cnt
            if running>=max_rows:
                break
        df=df[df[user_col].isin(set(chosen))].copy()
        if len(df)>max_rows:
            df=df.iloc[:max_rows].copy()

    final_users=sorted(df[user_col].unique().tolist())
    return {
        "df":df,
        "user_col":user_col,
        "skill_col":skill_col,
        "correct_col":correct_col,
        "users":final_users,
        "n_rows":int(len(df)),
        "n_users":len(final_users),
        "n_skills":int(df[skill_col].nunique()),
    }

def preprocess_dataset(
    csv_path:Path,
    schema_info:dict[str,str|None],
    encoding:str="utf-8",
    seed:int=42,
    top_skills:int=40,
    max_rows:int=150000,
)->dict[str,Any]:
    """Load only needed columns, clean binary responses, sort, keep top skills, and cap rows by student."""
    user_col=str(schema_info["user_col"])
    skill_col=str(schema_info["skill_col"])
    correct_col=str(schema_info["correct_col"])
    order_col=schema_info.get("order_col")
    usecols=[user_col,skill_col,correct_col]+([str(order_col)] if order_col else [])

    try:
        df=read_csv(csv_path,usecols=usecols,encoding=encoding,low_memory=False)
    except UnicodeDecodeError:
        df=read_csv(csv_path,usecols=usecols,encoding="latin-1",low_memory=False)

    df=df.dropna(subset=[user_col,skill_col,correct_col]).copy()
    df[skill_col]=df[skill_col].astype(str).str.strip()
    df=df[df[skill_col]!=""]

    # Keep only exact binary 0/1 responses
    num_corr=to_numeric(df[correct_col],errors="coerce")
    df=df[num_corr.isin([0,1])].copy()
    df[correct_col]=num_corr.loc[df.index].astype(int)

    df[user_col]=df[user_col].astype(str).str.strip()
    df=df[df[user_col]!=""]

    return _finalize_preprocessed(
        df,
        user_col=user_col,
        skill_col=skill_col,
        correct_col=correct_col,
        order_col=str(order_col) if order_col else None,
        seed=seed,
        top_skills=top_skills,
        max_rows=max_rows,
    )

def _load_statics_skill_map(folder_path:Path)->dict[int,str]:
    """Map 1-based question IDs to skill names/IDs via Qmatrix.csv and optional STATICS_sid_sname."""
    qmat_path=folder_path/"Qmatrix.csv"
    if not qmat_path.is_file():
        return {}

    sid_names:dict[int,str]={}
    sname_path=folder_path/"STATICS_sid_sname"
    if sname_path.is_file():
        with sname_path.open("r",encoding="utf-8",errors="replace") as fh:
            for line_no,raw in enumerate(fh):
                if line_no==0 and raw.lower().startswith("skillid"):
                    continue
                parts=raw.rstrip("\r\n").split("\t",1)
                if len(parts)==2 and parts[0].strip().isdigit() and parts[1].strip():
                    sid_names[int(parts[0].strip())]=parts[1].strip()

    q_to_skill:dict[int,str]={}
    with qmat_path.open("r",encoding="utf-8",newline="") as fh:
        for row_idx,row in enumerate(csv_reader(fh),start=1):
            for col_idx,cell in enumerate(row,start=1):
                if cell.strip()=="1":
                    q_to_skill[row_idx]=sid_names.get(col_idx,f"skill_{col_idx}")
                    break
    return q_to_skill

def preprocess_statics_3line(
    folder_path:Path,
    seed:int=42,
    top_skills:int=40,
    max_rows:int=150000,
)->dict[str,Any]:
    """Parse 3-line-per-student STATICS_train.csv + STATICS_test.csv into normalized frame."""
    q_to_skill=_load_statics_skill_map(folder_path)
    rows:list[tuple[str,str,int,int]]=[]

    for split_name in ("train","test"):
        fpath=folder_path/f"STATICS_{split_name}.csv"
        if not fpath.is_file():
            continue
        lines=[ln.strip() for ln in fpath.read_text(encoding="utf-8",errors="replace").splitlines() if ln.strip()]
        stu_idx=0
        pos=0
        while pos+2<len(lines):
            q_parts=[x.strip() for x in lines[pos+1].split(",") if x.strip()]
            c_parts=[x.strip() for x in lines[pos+2].split(",") if x.strip()]
            uid=f"{split_name}_{stu_idx}"
            for order_id,(q_tok,c_tok) in enumerate(zip(q_parts,c_parts)):
                if c_tok not in ("0","1"):
                    continue
                if q_tok.isdigit():
                    qid=int(q_tok)
                    skill=q_to_skill.get(qid,f"q_{qid}")
                else:
                    skill=q_tok
                rows.append((uid,skill,int(c_tok),order_id))
            stu_idx+=1
            pos+=3

    df=DataFrame(rows,columns=["user_id","skill_name","correct","order_id"])
    return _finalize_preprocessed(
        df,
        user_col="user_id",
        skill_col="skill_name",
        correct_col="correct",
        order_col="order_id",
        seed=seed,
        top_skills=top_skills,
        max_rows=max_rows,
    )

def _binary_metrics(y_true:list[int],y_prob:list[float])->dict[str,float]:
    """Compute accuracy, ROC AUC, and log loss for probability predictions."""
    if not y_true:
        return {"accuracy":0.0,"auc":0.5,"log_loss":0.0}
    y_arr=array(y_true,dtype=int)
    p_arr=clip(array(y_prob,dtype=float64),1e-6,1.0-1e-6)
    acc=float(np_mean((p_arr>=0.5)==(y_arr==1)))
    auc=float(roc_auc_score(y_arr,p_arr)) if len(set(y_true))>1 else 0.5
    ll=float(log_loss(y_arr,p_arr,labels=[0,1]))
    return {
        "accuracy":round(acc,4),
        "auc":round(auc,4),
        "log_loss":round(ll,4),
    }

def _extract_skill_sequences(
    df:Any,
    user_col:str,
    skill_col:str,
    correct_col:str,
    user_set:set[str],
)->dict[str,list[list[int]]]:
    """Group binary response sequences by skill for a subset of users."""
    sub=df[df[user_col].isin(user_set)]
    grouped:dict[str,list[list[int]]]={}
    for (skill,_uid),grp in sub.groupby([skill_col,user_col],sort=False):
        grouped.setdefault(str(skill),[]).append(grp[correct_col].astype(int).tolist())
    return grouped

def evaluate_preprocessed_dataset(
    name:str,
    schema_info:dict[str,str|None],
    prep:dict[str,Any],
    seed:int=42,
    cancel_event:Event|None=None,
    deadline:float|None=None,
)->dict[str,Any]:
    """Split students 70/30, fit per-skill BKT on train, predict-before-update on test."""
    df=prep["df"]
    user_col=str(prep["user_col"])
    skill_col=str(prep["skill_col"])
    correct_col=str(prep["correct_col"])
    users=list(prep["users"])

    rng=default_rng(seed)
    perm=rng.permutation(len(users))
    split=max(1,int(round(0.7*len(users))))
    if split>=len(users) and len(users)>1:
        split=len(users)-1
    train_users={users[int(i)] for i in perm[:split]}
    test_users={users[int(i)] for i in perm[split:]}

    train_by_skill=_extract_skill_sequences(df,user_col,skill_col,correct_col,train_users)
    test_by_skill=_extract_skill_sequences(df,user_col,skill_col,correct_col,test_users)

    train_df=df[df[user_col].isin(train_users)]
    global_mean=float(clip(float(train_df[correct_col].mean()) if len(train_df) else 0.5,1e-6,1.0-1e-6))

    y_true_all:list[int]=[]
    bkt_all:list[float]=[]
    glob_all:list[float]=[]
    skill_all:list[float]=[]
    run_all:list[float]=[]

    fitted_list:list[BktParams]=[]
    skills_evaluated=0
    skills_bkt_beats_skill_mean=0

    for skill,train_seqs in sorted(train_by_skill.items()):
        _check_abort(cancel_event,deadline)
        test_seqs=test_by_skill.get(skill,[])
        if not test_seqs or not train_seqs:
            continue

        fitted=fit_params(train_seqs)
        fitted_list.append(fitted)
        train_flat=[x for seq in train_seqs for x in seq]
        skill_mean=float(clip(sum(train_flat)/max(1,len(train_flat)),1e-6,1.0-1e-6))

        sk_true:list[int]=[]
        sk_bkt:list[float]=[]
        sk_mean:list[float]=[]
        for seq in test_seqs:
            p=fitted.p_init
            hits=0
            seen=0
            for obs in seq:
                pred=predict_correct(p,fitted)
                run_pred=float(clip((hits/seen) if seen>0 else global_mean,1e-6,1.0-1e-6))

                y_true_all.append(obs)
                bkt_all.append(pred)
                glob_all.append(global_mean)
                skill_all.append(skill_mean)
                run_all.append(run_pred)

                sk_true.append(obs)
                sk_bkt.append(pred)
                sk_mean.append(skill_mean)

                p=update(p,bool(obs),fitted)
                seen+=1
                hits+=obs

        skills_evaluated+=1
        if len(set(sk_true))>1:
            bkt_ll=_binary_metrics(sk_true,sk_bkt)["log_loss"]
            mean_ll=_binary_metrics(sk_true,sk_mean)["log_loss"]
            if bkt_ll<mean_ll:
                skills_bkt_beats_skill_mean+=1

    if fitted_list:
        med=BktParams(
            p_init=round(float(np_median([p.p_init for p in fitted_list])),4),
            p_learn=round(float(np_median([p.p_learn for p in fitted_list])),4),
            p_guess=round(float(np_median([p.p_guess for p in fitted_list])),4),
            p_slip=round(float(np_median([p.p_slip for p in fitted_list])),4),
        )
    else:
        med=BktParams()

    return {
        "name":name,
        "schema":str(schema_info["schema"]),
        "label":str(schema_info["label"]),
        "n_rows":int(prep["n_rows"]),
        "n_users":int(prep["n_users"]),
        "n_skills":int(prep["n_skills"]),
        "train_users":len(train_users),
        "test_users":len(test_users),
        "n_predictions":len(y_true_all),
        "skills_evaluated":skills_evaluated,
        "skills_bkt_beats_skill_mean":skills_bkt_beats_skill_mean,
        "median_params":{
            "p_init":med.p_init,
            "p_learn":med.p_learn,
            "p_guess":med.p_guess,
            "p_slip":med.p_slip,
        },
        "models":{
            "bkt":_binary_metrics(y_true_all,bkt_all),
            "global_mean":_binary_metrics(y_true_all,glob_all),
            "per_skill_mean":_binary_metrics(y_true_all,skill_all),
            "student_running_accuracy":_binary_metrics(y_true_all,run_all),
        },
        "_test_by_skill":test_by_skill,
    }

def evaluate_cross_dataset(
    src_name:str,
    src_params:BktParams,
    tgt_eval:dict[str,Any],
)->dict[str,Any]:
    """Evaluate source dataset's median BKT parameters on target dataset's held-out students."""
    y_true:list[int]=[]
    y_prob:list[float]=[]
    for seqs in tgt_eval["_test_by_skill"].values():
        for seq in seqs:
            p=src_params.p_init
            for obs in seq:
                y_true.append(obs)
                y_prob.append(predict_correct(p,src_params))
                p=update(p,bool(obs),src_params)
    metrics=_binary_metrics(y_true,y_prob)
    return {
        "source":src_name,
        "target":tgt_eval["name"],
        "n_predictions":len(y_true),
        **metrics,
    }

def _record_inactive_model_version(
    dataset_name:str,
    params:BktParams,
    bkt_metrics:dict[str,float],
    db_path:Path|None=None,
)->int|None:
    """Insert pooled fitted parameters as an inactive row in model_versions."""
    try:
        init_database(db_path)
        ts=datetime.now(timezone.utc).isoformat(timespec="seconds")
        with get_connection(db_path) as conn:
            cur=conn.execute(
                """INSERT INTO model_versions(
                    created_at,p_init,p_learn,p_guess,p_slip,auc,logloss,ece,is_active,notes
                ) VALUES(?,?,?,?,?,?,?,?,0,?)""",
                (
                    ts,
                    params.p_init,
                    params.p_learn,
                    params.p_guess,
                    params.p_slip,
                    bkt_metrics.get("auc"),
                    bkt_metrics.get("log_loss"),
                    None,
                    f"fit on {dataset_name}",
                ),
            )
            return int(cur.lastrowid)
    except Exception as exc:
        _logger.warning("Could not record inactive model_version for %s: %s",dataset_name,exc)
        return None

def load_cached_real_evaluation(report_path:Path|None=None)->dict[str,Any]|None:
    """Load cached real-data evaluation JSON if present and valid."""
    target=report_path if report_path is not None else REAL_DATA_REPORT_PATH
    if not target.is_file():
        return None
    try:
        data=loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else None
    except (OSError,JSONDecodeError):
        return None

def run_real_data_evaluation(
    datasets_dir:Path|None=None,
    report_path:Path|None=None,
    db_path:Path|None=None,
    seed:int=42,
    timeout_seconds:float=240.0,
    cancel_event:Event|None=None,
    progress_cb:Callable[[float,str],None]|None=None,
)->dict[str,Any]:
    """Discover real CSV datasets, preprocess, evaluate BKT vs. baselines, log inactive models, and save JSON."""
    t0=perf_counter()
    deadline=t0+float(timeout_seconds)
    src_dir=datasets_dir if datasets_dir is not None else DATASETS_DIR

    def _progress(frac:float,msg:str)->None:
        if progress_cb is not None:
            progress_cb(max(0.0,min(1.0,frac)),msg)

    _progress(0.05,"Scanning data/datasets/ for CSV files...")
    csv_files=sorted(src_dir.glob("*.csv")) if src_dir.is_dir() else []

    matched:list[tuple[Path,dict[str,str|None],str]]=[]
    skipped:list[dict[str,str]]=[]
    for path in csv_files:
        _check_abort(cancel_event,deadline)
        if path.name.lower()=="assistment2012.csv":
            skipped.append({"file":path.name,"reason":"Skipped assistment2012.csv per policy"})
            continue
        if path.stat().st_size>MAX_FILE_BYTES:
            skipped.append({"file":path.name,"reason":"Skipped file exceeding 200 MB limit"})
            continue
        try:
            headers,enc=_read_header(path)
            schema=detect_dataset_schema(headers)
            if schema is None:
                skipped.append({"file":path.name,"reason":"Header does not match ASSISTments 2009/2015 or Statics2011"})
            else:
                matched.append((path,schema,enc))
        except Exception as exc:
            skipped.append({"file":path.name,"reason":str(exc)})

    statics_dirs:list[Path]=[]
    if src_dir.is_dir():
        for sub in sorted(src_dir.iterdir()):
            if sub.is_dir() and (sub/"STATICS_train.csv").is_file() and (sub/"STATICS_test.csv").is_file():
                statics_dirs.append(sub)

    evaluated_internal:list[dict[str,Any]]=[]
    total=max(1,len(matched)+len(statics_dirs))
    for idx,(path,schema,enc) in enumerate(matched):
        _check_abort(cancel_event,deadline)
        _progress(0.1+0.7*(idx/total),f"Evaluating {path.name} ({schema['label']})...")
        prep=preprocess_dataset(path,schema,encoding=enc,seed=seed)
        ev=evaluate_preprocessed_dataset(
            path.name,
            schema,
            prep,
            seed=seed,
            cancel_event=cancel_event,
            deadline=deadline,
        )
        med_d=ev["median_params"]
        med_params=BktParams(**med_d)
        mv_id=_record_inactive_model_version(path.name,med_params,ev["models"]["bkt"],db_path=db_path)
        ev["model_version_id"]=mv_id
        evaluated_internal.append(ev)

    for s_idx,sub_dir in enumerate(statics_dirs):
        _check_abort(cancel_event,deadline)
        step_i=len(matched)+s_idx
        _progress(0.1+0.7*(step_i/total),f"Evaluating {sub_dir.name} (Statics 2011 3-line)...")
        statics_schema:dict[str,str|None]={
            "schema":"statics_2011_3line",
            "label":"Statics 2011 (3-line)",
            "user_col":"user_id",
            "skill_col":"skill_name",
            "correct_col":"correct",
            "order_col":"order_id",
        }
        prep=preprocess_statics_3line(sub_dir,seed=seed)
        ds_name=f"{sub_dir.name} (train+test)"
        ev=evaluate_preprocessed_dataset(
            ds_name,
            statics_schema,
            prep,
            seed=seed,
            cancel_event=cancel_event,
            deadline=deadline,
        )
        med_params=BktParams(**ev["median_params"])
        mv_id=_record_inactive_model_version(ds_name,med_params,ev["models"]["bkt"],db_path=db_path)
        ev["model_version_id"]=mv_id
        evaluated_internal.append(ev)

    cross_results:list[dict[str,Any]]=[]
    if len(evaluated_internal)>=2:
        _progress(0.85,"Running cross-dataset transfer evaluation...")
        for src in evaluated_internal:
            _check_abort(cancel_event,deadline)
            src_params=BktParams(**src["median_params"])
            for tgt in evaluated_internal:
                if src["name"]==tgt["name"]:
                    continue
                cross_results.append(evaluate_cross_dataset(src["name"],src_params,tgt))

    datasets_out:list[dict[str,Any]]=[]
    for ev in evaluated_internal:
        clean_ev={k:v for k,v in ev.items() if k!="_test_by_skill"}
        datasets_out.append(clean_ev)

    elapsed=round(perf_counter()-t0,3)
    result:dict[str,Any]={
        "seed":seed,
        "generated_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runtime_seconds":elapsed,
        "datasets":datasets_out,
        "cross_dataset":cross_results,
        "skipped":skipped,
    }

    target=report_path if report_path is not None else REAL_DATA_REPORT_PATH
    if report_path is None:
        ensure_dirs()
    else:
        target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(dumps(result,indent=2),encoding="utf-8")
    _progress(1.0,"Real-data evaluation complete.")
    return result
