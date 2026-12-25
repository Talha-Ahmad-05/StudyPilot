"""Course, topic DAG, prerequisite validation, and Course Library template seeding service."""

from collections import Counter
from config import get_logger
from datetime import datetime,timedelta,timezone
from engine.graph import PrereqGraph
from pathlib import Path
from repository.bank_loader import list_template_paths,load_template_json,seed_question_bank
from repository.store import add_prerequisite_edge,add_topic,create_course,delete_course,find_course_by_code,get_topic,list_courses,list_prerequisite_edges,list_topics
from service.exceptions import ValidationError
from typing import Any

_logger=get_logger("curriculum")

class CurriculumService:
    """Manages courses, weighted topics, acyclic prerequisite edges, and Course Library templates."""

    def __init__(self,db_path:Path|None=None,bank_dir:Path|None=None)->None:
        """Bind curriculum service to SQLite database and optional template directory."""
        self._db_path=db_path
        self._bank_dir=bank_dir

    def create_course(
        self,
        user_id:int,
        code:str,
        name:str,
        exam_date:str|None=None,
    )->int:
        """Create a course after validating code and name."""
        clean_code=code.strip()
        clean_name=name.strip()
        if not clean_code or not clean_name:
            raise ValidationError("Course code and name are required.")
        return create_course(user_id,clean_code,clean_name,exam_date,db_path=self._db_path)

    def add_topic(
        self,
        course_id:int,
        name:str,
        weight:float=1.0,
        parent_id:int|None=None,
        sort_order:int=0,
    )->int:
        """Add a weighted topic to a course."""
        clean_name=name.strip()
        if not clean_name:
            raise ValidationError("Topic name cannot be empty.")
        if weight<=0.0:
            raise ValidationError("Topic weight must be positive.")
        return add_topic(course_id,clean_name,weight,parent_id,sort_order,db_path=self._db_path)

    def add_prerequisite(self,topic_id:int,prereq_id:int)->None:
        """Add prerequisite prereq_id -> topic_id after rejecting any cycle via PrereqGraph."""
        topic_row=get_topic(topic_id,db_path=self._db_path)
        prereq_row=get_topic(prereq_id,db_path=self._db_path)
        if topic_row is None or prereq_row is None:
            raise ValidationError("Both topic and prerequisite must exist.")
        if int(topic_row["course_id"])!=int(prereq_row["course_id"]):
            raise ValidationError("Prerequisites must belong to the same course.")
        if topic_id==prereq_id:
            raise ValidationError(f"Prerequisite cycle detected: {topic_id} -> {topic_id}")

        course_id=int(topic_row["course_id"])
        graph=PrereqGraph()
        for t in list_topics(course_id,db_path=self._db_path):
            graph.add_topic(int(t["id"]))
        for p_id,t_id in list_prerequisite_edges(course_id,db_path=self._db_path):
            graph.add_edge(p_id,t_id)
        try:
            graph.add_edge(prereq_id,topic_id)
            graph.topological_order()
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        add_prerequisite_edge(topic_id,prereq_id,db_path=self._db_path)

    def list_courses(self,user_id:int)->list[dict[str,Any]]:
        """List all courses belonging to user_id."""
        return list_courses(user_id,db_path=self._db_path)

    def list_topics(self,course_id:int)->list[dict[str,Any]]:
        """List topics belonging to course_id."""
        return list_topics(course_id,db_path=self._db_path)

    def topic_tree(self,course_id:int)->list[dict[str,Any]]:
        """Return topics in topological order enriched with prerequisites and dependents."""
        topics=list_topics(course_id,db_path=self._db_path)
        if not topics:
            return []
        by_id={int(t["id"]):dict(t) for t in topics}
        graph=PrereqGraph()
        for tid in by_id:
            graph.add_topic(tid)
        for p_id,t_id in list_prerequisite_edges(course_id,db_path=self._db_path):
            if p_id in by_id and t_id in by_id:
                graph.add_edge(p_id,t_id)

        order=graph.topological_order()
        tree:list[dict[str,Any]]=[]
        for tid in order:
            node=by_id[tid]
            node["prerequisites"]=list(graph.prerequisites(tid))
            node["dependents"]=list(graph.direct_dependents(tid))
            tree.append(node)
        return tree

    def delete_course(self,course_id:int)->bool:
        """Delete course_id and cascade across topics, events, mastery, and schedules."""
        return delete_course(course_id,db_path=self._db_path)

    def list_templates(self)->list[dict[str,Any]]:
        """Read valid Course Library JSON templates from data/question_bank/."""
        out:list[dict[str,Any]]=[]
        for path in list_template_paths(self._bank_dir):
            try:
                raw=load_template_json(path)
                diffs=Counter(int(q.get("difficulty",2)) for q in raw["questions"])
                out.append(
                    {
                        "name":str(raw["course"]["name"]).strip(),
                        "code":str(raw["course"]["code"]).strip(),
                        "stem":path.stem,
                        "path":path,
                        "topic_count":len(raw["topics"]),
                        "question_count":len(raw["questions"]),
                        "difficulty_counts":{1:diffs.get(1,0),2:diffs.get(2,0),3:diffs.get(3,0)},
                    }
                )
            except ValueError as exc:
                _logger.warning("Skipping malformed template %s: %s",path.name,exc)
        return out

    def _resolve_template_path(self,name:str)->Path:
        """Locate template JSON path by course name or file stem."""
        needle=name.strip().lower()
        for path in list_template_paths(self._bank_dir):
            if path.stem.lower()==needle:
                return path
            try:
                raw=load_template_json(path)
                if str(raw["course"]["name"]).strip().lower()==needle:
                    return path
            except ValueError:
                continue
        raise ValidationError(f"Course template '{name}' not found.")

    def add_from_template(self,user_id:int,name:str,exam_date:str|None=None)->int:
        """Create course, weighted topics, prerequisites (cycle-checked), and questions from a template."""
        tpl_path=self._resolve_template_path(name)
        try:
            raw=load_template_json(tpl_path)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        code=str(raw["course"]["code"]).strip()
        course_name=str(raw["course"]["name"]).strip()
        if find_course_by_code(user_id,code,db_path=self._db_path) is not None:
            raise ValidationError(f"Course '{code}' ({course_name}) is already in your courses.")

        topics_spec:list[dict[str,Any]]=raw["topics"]
        graph=PrereqGraph()
        name_to_idx:dict[str,int]={}
        for idx,t in enumerate(topics_spec):
            tname=str(t["name"]).strip()
            name_to_idx[tname]=idx
            graph.add_topic(idx)
        for t in topics_spec:
            tname=str(t["name"]).strip()
            for pre in t.get("prerequisites",[]):
                pname=str(pre).strip()
                graph.add_edge(name_to_idx[pname],name_to_idx[tname])
        try:
            graph.topological_order()
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        target_date=exam_date or (datetime.now(timezone.utc).date()+timedelta(days=21)).isoformat()
        course_id=self.create_course(user_id,code,course_name,exam_date=target_date)

        topic_ids:dict[str,int]={}
        for idx,t in enumerate(topics_spec):
            tname=str(t["name"]).strip()
            tid=self.add_topic(course_id,tname,weight=float(t.get("weight",1.0)),sort_order=idx)
            topic_ids[tname]=tid

        for t in topics_spec:
            tid=topic_ids[str(t["name"]).strip()]
            for pre in t.get("prerequisites",[]):
                pid=topic_ids[str(pre).strip()]
                add_prerequisite_edge(tid,pid,db_path=self._db_path)

        seed_question_bank(db_path=self._db_path,course_code=code,course_id=course_id,json_path=tpl_path)
        return course_id
