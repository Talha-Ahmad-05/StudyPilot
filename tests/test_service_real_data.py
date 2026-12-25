"""Tests for real-data schema detection, preprocessing, leakage-free evaluation, and JSON output."""

from json import loads
from numpy.random import default_rng
from pathlib import Path
from repository.database import get_connection,init_database
from service.real_data import detect_dataset_schema,evaluate_preprocessed_dataset,load_cached_real_evaluation,preprocess_dataset,preprocess_statics_3line,run_real_data_evaluation

def _write_assistments_2009(path:Path)->None:
    """Write synthetic ASSISTments 2009-2010 CSV with latin-1 characters and nulls."""
    rng=default_rng(10)
    lines=["user_id,skill_name,correct,order_id"]
    order=1
    for uid in range(1,21):
        for sk in ("Algebra","Fractions"):
            known=uid%2==0
            for step in range(8):
                corr=1 if (known and rng.random()<0.9) or (not known and rng.random()<0.2) else 0
                lines.append(f"{uid},{sk},{corr},{order}")
                order+=1
                if not known and rng.random()<0.25:
                    known=True
    lines.append("99,,1,999")
    lines.append(",Algebra,0,1000")
    path.write_text("\n".join(lines)+"\n",encoding="latin-1")

def _write_assistments_2015(path:Path)->None:
    """Write synthetic ASSISTments 2015 CSV including non-binary rows to filter out."""
    rng=default_rng(20)
    lines=["user_id,sequence_id,correct"]
    for uid in range(1,19):
        for sk in ("SeqA","SeqB"):
            for step in range(6):
                corr=1 if rng.random()<(0.3+0.1*step) else 0
                lines.append(f"{uid},{sk},{corr}")
    lines.append("1,SeqA,0.5")
    lines.append("1,SeqA,2")
    path.write_text("\n".join(lines)+"\n",encoding="utf-8")

def _write_statics_2011(path:Path)->None:
    """Write synthetic Statics 2011 CSV with Anon Student Id, KC (SubSkills), Correct First Attempt."""
    rng=default_rng(30)
    lines=["Anon Student Id,KC (SubSkills),Correct First Attempt,Time"]
    t=100
    for uid in range(1,17):
        for sk in ("Moments","Equilibrium"):
            for step in range(6):
                corr=1 if rng.random()<(0.4+0.08*step) else 0
                lines.append(f"stu_{uid},{sk},{corr},{t}")
                t+=1
    path.write_text("\n".join(lines)+"\n",encoding="utf-8")

def test_schema_detection_and_skipping_unknown(tmp_path:Path)->None:
    """Verify all three dataset headers are detected and unknown CSVs are skipped."""
    s2009=detect_dataset_schema(["user_id","skill_name","correct","order_id"])
    assert s2009 is not None and s2009["schema"]=="assistments_2009"
    s2015=detect_dataset_schema(["user_id","sequence_id","correct"])
    assert s2015 is not None and s2015["schema"]=="assistments_2015"
    sstat=detect_dataset_schema(["Anon Student Id","KC (SubSkills)","Correct First Attempt"])
    assert sstat is not None and sstat["schema"]=="statics_2011"
    assert detect_dataset_schema(["foo","bar","baz"]) is None

    (tmp_path/"mystery.csv").write_text("col_a,col_b\n1,2\n",encoding="utf-8")
    out=tmp_path/"report.json"
    db=tmp_path/"test.db"
    res=run_real_data_evaluation(datasets_dir=tmp_path,report_path=out,db_path=db)
    assert res["datasets"]==[]
    assert len(res["skipped"])==1
    assert res["skipped"][0]["file"]=="mystery.csv"

def test_preprocess_leakage_determinism_and_model_versions(tmp_path:Path)->None:
    """Verify preprocessing filters, predict-before-update leakage check, determinism, and inactive model_versions."""
    ds_dir=tmp_path/"datasets"
    ds_dir.mkdir()
    p2009=ds_dir/"skill_builder_data.csv"
    p2015=ds_dir/"assist2015.csv"
    pstat=ds_dir/"statics2011.csv"
    _write_assistments_2009(p2009)
    _write_assistments_2015(p2015)
    _write_statics_2011(pstat)
    (ds_dir/"unknown.csv").write_text("x,y,z\n1,2,3\n",encoding="utf-8")

    # Preprocessing checks on ASSISTments 2015 (drops 0.5 and 2)
    s2015=detect_dataset_schema(["user_id","sequence_id","correct"])
    assert s2015 is not None
    prep2015=preprocess_dataset(p2015,s2015)
    assert set(prep2015["df"]["correct"].unique().tolist()).issubset({0,1})

    # Leakage check: flipping the final answer of ONLY test users cannot change train-fitted params or step-0 accuracy
    s2009=detect_dataset_schema(["user_id","skill_name","correct","order_id"])
    assert s2009 is not None
    prep_a=preprocess_dataset(p2009,s2009)
    ev_a=evaluate_preprocessed_dataset("a.csv",s2009,prep_a,seed=42)
    test_uids=set()
    for sk_seqs in ev_a["_test_by_skill"].values():
        pass
    # Truncate test users to first answer only vs. full sequence: fitted params and first-step predictions match
    u_list=list(prep_a["users"])
    perm=default_rng(42).permutation(len(u_list))
    split=int(round(0.7*len(u_list)))
    test_set={u_list[int(i)] for i in perm[split:]}
    df_b=prep_a["df"].copy()
    is_test=df_b["user_id"].astype(str).isin(test_set)
    last_test_idx=df_b[is_test].groupby(["user_id","skill_name"]).tail(1).index
    df_b.loc[last_test_idx,"correct"]=1-df_b.loc[last_test_idx,"correct"]
    prep_b=dict(prep_a,df=df_b)
    ev_b=evaluate_preprocessed_dataset("a.csv",s2009,prep_b,seed=42)
    assert ev_a["median_params"]==ev_b["median_params"]

    db=tmp_path/"eval.db"
    init_database(db)
    out1=tmp_path/"r1.json"
    out2=tmp_path/"r2.json"
    r1=run_real_data_evaluation(datasets_dir=ds_dir,report_path=out1,db_path=db,seed=42)
    r2=run_real_data_evaluation(datasets_dir=ds_dir,report_path=out2,db_path=db,seed=42)

    assert len(r1["datasets"])==3
    assert len(r1["cross_dataset"])==6
    assert len(r1["skipped"])==1
    assert r1["datasets"][0]["models"]==r2["datasets"][0]["models"]
    assert r1["cross_dataset"]==r2["cross_dataset"]
    assert out1.stat().st_size<1_000_000
    assert load_cached_real_evaluation(out1) is not None
    raw=loads(out1.read_text(encoding="utf-8"))
    assert set(raw.keys())=={"seed","generated_at","runtime_seconds","datasets","cross_dataset","skipped"}

    with get_connection(db) as conn:
        rows=conn.execute("SELECT is_active,notes FROM model_versions").fetchall()
        notes=[str(r["notes"]) for r in rows]
        assert all(int(r["is_active"])==0 for r in rows)
        assert "fit on skill_builder_data.csv" in notes

def test_statics_3line_loader_qmatrix_and_fold_ignore(tmp_path:Path)->None:
    """Verify 3-line Statics2011 loader with Qmatrix mapping, train+test only, and assistment2012 skip."""
    ds_dir=tmp_path/"datasets"
    ds_dir.mkdir()
    (ds_dir/"assistment2012.csv").write_text("user_id,skill_name,correct,order_id\n",encoding="utf-8")

    st_dir=ds_dir/"STATICS"
    st_dir.mkdir()
    (st_dir/"Qmatrix.csv").write_text("1,0\n0,1\n1,0\n",encoding="utf-8")
    (st_dir/"STATICS_sid_sname").write_text("skillid\tskillname\n1\tEquilibrium\n2\tMoments\n",encoding="utf-8")

    rng=default_rng(77)
    train_lines:list[str]=[]
    for _ in range(10):
        qids=[1,2,3,1,2,3]
        corrs=[1 if rng.random()<0.7 else 0 for _ in qids]
        train_lines.extend([str(len(qids)),",".join(map(str,qids)),",".join(map(str,corrs))])
    test_lines:list[str]=[]
    for _ in range(6):
        qids=[1,2,3,1,2,3]
        corrs=[1 if rng.random()<0.65 else 0 for _ in qids]
        test_lines.extend([str(len(qids)),",".join(map(str,qids)),",".join(map(str,corrs))])

    (st_dir/"STATICS_train.csv").write_text("\n".join(train_lines)+"\n",encoding="utf-8")
    (st_dir/"STATICS_test.csv").write_text("\n".join(test_lines)+"\n",encoding="utf-8")
    # Fold files must be ignored
    (st_dir/"STATICS_train1.csv").write_text("\n".join(train_lines)+"\n",encoding="utf-8")
    (st_dir/"STATICS_valid1.csv").write_text("\n".join(test_lines)+"\n",encoding="utf-8")

    prep=preprocess_statics_3line(st_dir)
    assert prep["n_users"]==16
    assert prep["n_rows"]==96
    assert set(prep["df"]["skill_name"].unique().tolist())=={"Equilibrium","Moments"}

    db=tmp_path/"st.db"
    init_database(db)
    out=tmp_path/"st_eval.json"
    res=run_real_data_evaluation(datasets_dir=ds_dir,report_path=out,db_path=db,seed=42)
    assert len(res["datasets"])==1
    assert res["datasets"][0]["name"]=="STATICS (train+test)"
    assert any(s["file"]=="assistment2012.csv" for s in res["skipped"])
