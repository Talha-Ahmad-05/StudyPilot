"""Question bank JSON loader, validator, and idempotent SQLite seeder."""

from collections import Counter,deque
from collections.abc import Collection
from config import DATA_DIR
from hashlib import blake2b
from json import dumps,JSONDecodeError,load
from pathlib import Path
from repository.database import get_connection
from sqlite3 import Connection
from typing import Any

QUESTION_BANK_DIR=DATA_DIR/"question_bank"
DEFAULT_TEMPLATE_PATH=QUESTION_BANK_DIR/"Artificial Intelligence.json"
DIFFICULTY_SCALE={1:0.25,2:0.55,3:0.85}

def list_template_paths(bank_dir:Path|None=None)->list[Path]:
    """Return sorted paths to all course template JSON files."""
    target=bank_dir if bank_dir is not None else QUESTION_BANK_DIR
    if not target.is_dir():
        return []
    return sorted(target.glob("*.json"))

def load_template_json(json_path:Path)->dict[str,Any]:
    """Read and structurally validate a course template JSON file."""
    try:
        with json_path.open("r",encoding="utf-8") as handle:
            raw=load(handle)
    except (OSError,JSONDecodeError,UnicodeDecodeError) as exc:
        raise ValueError(f"Malformed template '{json_path.name}': {exc}") from exc

    if not isinstance(raw,dict):
        raise ValueError(f"Malformed template '{json_path.name}': root must be a JSON object")
    course=raw.get("course")
    topics=raw.get("topics")
    questions=raw.get("questions")
    if not isinstance(course,dict) or not str(course.get("name","")).strip() or not str(course.get("code","")).strip():
        raise ValueError(f"Malformed template '{json_path.name}': missing course name or code")
    if not isinstance(topics,list) or not topics:
        raise ValueError(f"Malformed template '{json_path.name}': topics must be a non-empty list")
    if not isinstance(questions,list):
        raise ValueError(f"Malformed template '{json_path.name}': questions must be a list")

    topic_names:set[str]=set()
    for idx,t in enumerate(topics):
        if not isinstance(t,dict):
            raise ValueError(f"Malformed template '{json_path.name}': topic {idx} is not an object")
        tname=str(t.get("name","")).strip()
        if not tname:
            raise ValueError(f"Malformed template '{json_path.name}': topic {idx} has empty name")
        if tname in topic_names:
            raise ValueError(f"Malformed template '{json_path.name}': duplicate topic '{tname}'")
        weight=t.get("weight",1)
        if not isinstance(weight,(int,float)) or float(weight)<=0.0:
            raise ValueError(f"Malformed template '{json_path.name}': topic '{tname}' has non-positive weight")
        prereqs=t.get("prerequisites",[])
        if not isinstance(prereqs,list):
            raise ValueError(f"Malformed template '{json_path.name}': topic '{tname}' prerequisites must be a list")
        topic_names.add(tname)

    for t in topics:
        tname=str(t["name"]).strip()
        for pre in t.get("prerequisites",[]):
            pname=str(pre).strip()
            if pname not in topic_names:
                raise ValueError(f"Malformed template '{json_path.name}': topic '{tname}' references unknown prerequisite '{pname}'")
            if pname==tname:
                raise ValueError(f"Malformed template '{json_path.name}': self-prerequisite on '{tname}'")

    return raw

def load_question_bank_json(json_path:Path|None=None)->list[dict[str,Any]]:
    """Read question entries from a template JSON file."""
    target=json_path if json_path is not None else DEFAULT_TEMPLATE_PATH
    raw=load_template_json(target)
    return list(raw["questions"])

def _check_acyclic(topics:list[dict[str,Any]])->tuple[bool,str]:
    """Verify topic prerequisites form a DAG using Kahn topological sort."""
    indeg:dict[str,int]={}
    children:dict[str,list[str]]={}
    for t in topics:
        name=str(t["name"]).strip()
        indeg[name]=0
        children[name]=[]
    for t in topics:
        name=str(t["name"]).strip()
        for pre in t.get("prerequisites",[]):
            pname=str(pre).strip()
            children[pname].append(name)
            indeg[name]+=1
    q=deque(sorted(n for n,d in indeg.items() if d==0))
    visited=0
    while q:
        cur=q.popleft()
        visited+=1
        for nxt in sorted(children[cur]):
            indeg[nxt]-=1
            if indeg[nxt]==0:
                q.append(nxt)
    if visited!=len(topics):
        return (False,"Prerequisite cycle detected")
    return (True,"")

def validate_question_bank(
    valid_topics:Collection[str]|None=None,
    json_path:Path|None=None,
    min_per_topic:int=8,
)->tuple[bool,str]:
    """Validate one template JSON file for topic coverage, options, balance, and DAG acyclicity."""
    target=json_path if json_path is not None else DEFAULT_TEMPLATE_PATH
    try:
        raw=load_template_json(target)
    except Exception as exc:
        return (False,f"{target.name}: {exc}")

    acyc_ok,acyc_msg=_check_acyclic(raw["topics"])
    if not acyc_ok:
        return (False,f"{target.name}: {acyc_msg}")

    allowed=set(valid_topics) if valid_topics is not None else {str(t["name"]).strip() for t in raw["topics"]}
    items=raw["questions"]
    seen_ids:set[str]=set()
    counts={t:0 for t in allowed}

    for idx,item in enumerate(items):
        if not isinstance(item,dict):
            return (False,f"{target.name} index {idx}: not an object")
        raw_id=item.get("id")
        qid=str(raw_id).strip() if raw_id is not None else ""
        if not qid or (isinstance(raw_id,int) and raw_id<=0):
            return (False,f"{target.name} index {idx}: invalid id {raw_id}")
        if qid in seen_ids:
            return (False,f"{target.name} id {qid}: duplicate id")
        seen_ids.add(qid)

        topic=str(item.get("topic","")).strip()
        if topic not in allowed:
            return (False,f"{target.name} id {qid}: unknown topic '{topic}'")

        stem=str(item.get("stem","")).strip()
        if not stem:
            return (False,f"{target.name} id {qid}: empty stem")

        options=item.get("options")
        if not isinstance(options,list) or len(options)!=4:
            return (False,f"{target.name} id {qid}: must have 4 options")
        cleaned_opts=[str(opt).strip() for opt in options]
        if any(not o for o in cleaned_opts) or len(set(cleaned_opts))!=4:
            return (False,f"{target.name} id {qid}: options must be 4 distinct non-empty strings")

        correct_idx=item.get("correct_index")
        if not isinstance(correct_idx,int) or not 0<=correct_idx<=3:
            return (False,f"{target.name} id {qid}: invalid correct_index {correct_idx}")

        diff=item.get("difficulty")
        if diff not in (1,2,3):
            return (False,f"{target.name} id {qid}: invalid difficulty {diff}")

        expl=str(item.get("explanation","")).strip()
        if not expl:
            return (False,f"{target.name} id {qid}: empty explanation")

        counts[topic]+=1

    for topic,cnt in sorted(counts.items()):
        if cnt<min_per_topic:
            return (False,f"{target.name}: topic '{topic}' has {cnt} questions (< {min_per_topic})")

    return (True,f"{target.name}: validated {len(items)} questions across {len(allowed)} topics")

def validate_all_templates(bank_dir:Path|None=None)->tuple[bool,str]:
    """Validate all 6 course template files: 200 Qs each, 60/80/60 diffs, balanced answers, unique IDs."""
    paths=list_template_paths(bank_dir)
    if len(paths)!=6:
        return (False,f"Expected 6 template files, found {len(paths)}")

    global_ids:dict[str,str]={}
    for path in paths:
        ok,msg=validate_question_bank(json_path=path,min_per_topic=8)
        if not ok:
            return (False,msg)
        items=load_question_bank_json(path)
        if len(items)!=200:
            return (False,f"{path.name}: expected 200 questions, found {len(items)}")
        diffs=Counter(int(q["difficulty"]) for q in items)
        if diffs[1]!=60 or diffs[2]!=80 or diffs[3]!=60:
            return (False,f"{path.name}: expected 60/80/60 difficulty counts, got {dict(diffs)}")
        idxs=Counter(int(q["correct_index"]) for q in items)
        if any(idxs[i]!=50 for i in (0,1,2,3)):
            return (False,f"{path.name}: unbalanced correct_index counts {dict(idxs)}")
        for q in items:
            qid=str(q["id"]).strip()
            if qid in global_ids:
                return (False,f"{path.name} id {qid}: duplicates id from {global_ids[qid]}")
            global_ids[qid]=path.name

    return (True,f"Validated {len(paths)} templates ({len(global_ids)} unique questions)")

def _stable_question_int_id(raw_id:Any)->int:
    """Convert string or integer question ID into a deterministic positive SQLite integer ID."""
    if isinstance(raw_id,int) and raw_id>0:
        return raw_id
    digest=blake2b(str(raw_id).strip().encode("utf-8"),digest_size=7).digest()
    val=int.from_bytes(digest,"big")
    return val if val>0 else 1

def seed_question_bank_conn(
    conn:Connection,
    course_code:str="CS-272",
    course_id:int|None=None,
    json_path:Path|None=None,
)->int:
    """Insert missing questions idempotently and link topic_id when course topics exist."""
    target=json_path if json_path is not None else DEFAULT_TEMPLATE_PATH
    items=load_question_bank_json(target)
    topic_map:dict[str,int]={}
    if course_id is not None:
        rows=conn.execute("SELECT id,name FROM topics WHERE course_id=?",(course_id,)).fetchall()
        topic_map={str(r["name"]):int(r["id"]) for r in rows}

    existing_ids={int(r["id"]) for r in conn.execute("SELECT id FROM questions").fetchall()}
    inserted=0
    for item in items:
        qid=_stable_question_int_id(item["id"])
        tlabel=str(item["topic"]).strip()
        tid=topic_map.get(tlabel)
        if qid in existing_ids:
            if tid is not None:
                conn.execute("UPDATE questions SET topic_id=? WHERE id=? AND topic_id IS NULL",(tid,qid))
            continue
        diff_raw=int(item.get("difficulty",2))
        diff_val=DIFFICULTY_SCALE.get(diff_raw,0.55)
        src=str(item.get("source") or target.stem).strip()
        conn.execute(
            """INSERT INTO questions(
                id,topic_id,course_code,topic_label,stem,options_json,correct_index,difficulty,explanation,source
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                qid,
                tid,
                course_code,
                tlabel,
                str(item["stem"]).strip(),
                dumps([str(o).strip() for o in item["options"]]),
                int(item["correct_index"]),
                diff_val,
                str(item["explanation"]).strip(),
                src,
            ),
        )
        inserted+=1
    return inserted

def seed_question_bank(
    db_path:Path|None=None,
    course_code:str="CS-272",
    course_id:int|None=None,
    json_path:Path|None=None,
)->int:
    """Insert missing question bank items idempotently into SQLite."""
    with get_connection(db_path) as conn:
        return seed_question_bank_conn(conn,course_code=course_code,course_id=course_id,json_path=json_path)
