from argparse import ArgumentParser
from config import APP_DESCRIPTION,BACKUPS_DIR,close_logging,DATA_DIR,ensure_dirs,get_logger,ICON_PATH,LOGS_DIR,MODELS_DIR,REPORTS_DIR,set_log_dir,SETTINGS_PATH
from customtkinter import CTkButton,CTkEntry
from pathlib import Path
from presentation.app import StudyPilotApp
from presentation.components.dialog import AboutSheet,ChangePasswordSheet,ConfirmSheet,DeleteAccountSheet,ForgotPasswordSheet,RecoveryCodeSheet,SettingsSheet,ShortcutsSheet
from presentation.navigation import NAV_ITEMS
from presentation.theme import audit_contrast,pick,RAISED,SCRIM,SURFACE,validate_tokens
from repository.bank_loader import validate_all_templates
from repository.database import get_connection,init_database,list_tables
from repository.schema import REQUIRED_TABLES
from service.auth import AuthService
from service.curriculum import CurriculumService
from service.practice import PracticeService
from sqlite3 import IntegrityError
from sys import exit,path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from tkinter import Misc
from traceback import format_exc
from typing import Any,cast
from warnings import catch_warnings,simplefilter

ROOT_DIR=Path(__file__).resolve().parent
if str(ROOT_DIR) not in path:
    path.insert(0,str(ROOT_DIR))

def _verify_events_immutable():
    # Verifying UPDATE & DELETE on events raise IntegrityError via SQLite triggers
    with TemporaryDirectory() as tmp_dir:
        tmp_db=Path(tmp_dir)/"selftest_check.db"
        init_database(tmp_db)
        with get_connection(tmp_db) as conn:
            conn.execute("INSERT INTO users(username,display_name,salt,password_hash,created_at) VALUES(?,?,?,?,?)",("check","Check User","s","h","2026-01-01T00:00:00+00:00"))
            uid=int(conn.execute("SELECT id FROM users WHERE username='check'").fetchone()["id"])
            conn.execute("INSERT INTO courses(user_id,code,name,exam_date,created_at) VALUES(?,?,?,?,?)",(uid,"CS272","AI","2026-12-30","2026-01-01T00:00:00+00:00"))
            cid=int(conn.execute("SELECT id FROM courses WHERE code='CS272'").fetchone()["id"])
            conn.execute("INSERT INTO topics(course_id,parent_id,name,weight,sort_order) VALUES(?,?,?,?,?)",(cid,None,"Search",1.0,0))
            tid=int(conn.execute("SELECT id FROM topics WHERE name='Search'").fetchone()["id"])
            conn.execute("INSERT INTO events(user_id,topic_id,question_id,correct,confidence,response_ms,ts) VALUES(?,?,?,?,?,?,?)",(uid,tid,None,1,0.8,1200,"2026-01-01T00:01:00+00:00"))
            eid=int(conn.execute("SELECT id FROM events LIMIT 1").fetchone()["id"])
            try:
                conn.execute("UPDATE events SET correct=0 WHERE id=?",(eid))
                raise AssertionError("events UPDATE trigger did not fire")
            except IntegrityError:
                pass
            try:
                conn.execute("DELETE FROM events WHERE id=?",(eid))
                raise AssertionError("events DELETE trigger did not fire")
            except IntegrityError:
                pass

def _verify_services_and_bank():
    # Verifying auth, all 6 Course Library templates, seeding & one practice round
    bank_ok,bank_msg=validate_all_templates()
    if not bank_ok:
        raise AssertionError(f"Question bank invalid: {bank_msg}")

    with TemporaryDirectory() as tmp_dir:
        tmp_db=Path(tmp_dir)/"selftest_services.db"
        init_database(tmp_db)
        auth=AuthService(db_path=tmp_db)
        user=auth.register("selftest_user","Selftest User","Study1234")
        signed=auth.login("selftest_user","Study1234")
        if signed.id!=user.id:
            raise AssertionError("Auth login mismatch")

        curr=CurriculumService(db_path=tmp_db)
        course_id=curr.add_from_template(user.id,"Artificial Intelligence")
        if len(curr.list_topics(course_id))!=18:
            raise AssertionError("Artificial Intelligence template topic count mismatch")

        prac=PracticeService(db_path=tmp_db)
        prompt=prac.next_question(user.id,course_id,seed=1)
        if prompt is None:
            raise AssertionError("Practice next_question returned None")
        res=prac.submit_answer(user.id,prompt.id,prompt.correct_index,confidence=0.8,response_ms=1500)
        if not res.correct or res.new_mastery<=res.old_mastery:
            raise AssertionError("Practice submit_answer did not raise mastery")

def run_selftest():
    # Running headless checks for directories, database schema, triggers, theme & icon
    logger=get_logger("selftest")
    try:
        ensure_dirs()
        for folder in (DATA_DIR,BACKUPS_DIR,LOGS_DIR,MODELS_DIR,REPORTS_DIR):
            if not folder.is_dir():
                raise AssertionError(f"Missing directory: {folder.name}")

        init_database()
        tables=list_tables()
        missing=set(REQUIRED_TABLES)-tables
        if missing:
            raise AssertionError(f"Missing tables: {','.join(sorted(missing))}")

        _verify_events_immutable()
        _verify_services_and_bank()

        tokens_ok,token_msg=validate_tokens()
        if not tokens_ok:
            raise AssertionError(f"Theme tokens invalid: {token_msg}")

        if not ICON_PATH.is_file():
            raise AssertionError(f"Icon missing: {ICON_PATH}")

        logger.info("Selftest passed")
        print("OK")
        return 0
    except Exception as exc:
        logger.error("Selftest failed: %s\n%s",exc,format_exc())
        print(f"FAIL: {exc}")
        return 1
    finally:
        close_logging()

def _audit_reserved_widget_attrs(root_widget:object):
    # Failing if any widget shadows _root or corrupts tkinter internal attributes

    def _walk(node:Misc):
        if "_root" in getattr(node,"__dict__",{}) or not callable(getattr(node,"_root",None)):
            raise AssertionError(f"Widget shadows _root: {node}")
        if not isinstance(getattr(node,"_w",None),str) or not isinstance(getattr(node,"children",None),dict):
            raise AssertionError(f"Widget corrupts tkinter internals: {node}")
        for child in node.winfo_children():
            _walk(child)

    _walk(cast(Misc,root_widget))

def _audit_clickable_controls(root_widget:object):
    # Failing if any CTkButton or bind_click widget lacks a command without disabled+tooltip

    def _walk(node:Misc):
        for child in node.winfo_children():
            if isinstance(child,CTkButton):
                cmd=getattr(child,"_command",None)
                state=str(child.cget("state"))
                tip=getattr(child,"_tooltip_text",None)
                if cmd is None and not (state=="disabled" and tip):
                    raise AssertionError(f"Dead button without command/tooltip: {child}")
            elif getattr(child,"_is_bind_click",False):
                cmd=getattr(child,"_bind_click_command",None)
                en_fn=getattr(child,"_bind_click_enabled",None)
                tip=getattr(child,"_tooltip_text",None)
                disabled=(en_fn is not None and not en_fn())
                if cmd is None and not (disabled and tip):
                    raise AssertionError(f"Dead bind_click widget without command/tooltip: {child}")
            _walk(child)

    _walk(cast(Misc,root_widget))

def run_smoke():
    # Verifying real clicks, heartbeat <200ms, dead-button audit, Light mode, sheets & exit
    prior_settings=SETTINGS_PATH.read_text(encoding="utf-8") if SETTINGS_PATH.is_file() else None
    if SETTINGS_PATH.is_file():
        SETTINGS_PATH.unlink()
    app=None
    app2=None
    smoke_dir=TemporaryDirectory()
    set_log_dir(Path(smoke_dir.name)/"logs")
    logger=get_logger("smoke")
    smoke_db=Path(smoke_dir.name)/"smoke.db"
    try:
        with catch_warnings(record=True) as caught:
            simplefilter("always")
            
            contrast_ok,contrast_msg=audit_contrast(4.5)
            if not contrast_ok:
                raise AssertionError(f"Contrast audit failed: {contrast_msg}")

            ensure_dirs()
            init_database()

            app=StudyPilotApp(show_splash=True,splash_duration_ms=100,start_maximized=True,db_path=smoke_db)
            if app.theme_mode!="Dark" or (app._splash is not None and app._splash._canvas.cget("bg")!=pick(SURFACE,"Dark")):
                raise AssertionError("Startup theme did not default to Dark on first frame")
            cold_gaps:list[tuple[str,float]]=[]
            warm_gaps:list[tuple[str,float]]=[]
            cold_max=[0.0]
            warm_max=[0.0]
            last_hb=[perf_counter()]
            hb_job=[""]
            hb_paused=[True]
            hb_is_cold=[True]
            hb_phase=["init"]

            def _heartbeat():
                now=perf_counter()
                if not hb_paused[0]:
                    dt=(now-last_hb[0])*1000.0
                    if hb_is_cold[0]:
                        cold_max[0]=max(cold_max[0],dt)
                        if dt>350.0:
                            cold_gaps.append((hb_phase[0],round(dt,1)))
                    else:
                        warm_max[0]=max(warm_max[0],dt)
                        if dt>200.0:
                            warm_gaps.append((hb_phase[0],round(dt,1)))
                last_hb[0]=now
                if app is not None and not app._shutting_down and app.winfo_exists():
                    hb_job[0]=app.after(50,_heartbeat)

            def _pump(target:StudyPilotApp,ms:int=40):
                deadline=perf_counter()+(ms/1000.0)
                while perf_counter()<deadline:
                    if target._shutting_down or not target.winfo_exists():
                        return
                    target.update()
                    sleep(0.01)

            def _click(target:StudyPilotApp,widget:object):
                leaf:Any=getattr(widget,"_canvas",widget)
                cx=max(2,leaf.winfo_width()//2)
                cy=max(2,leaf.winfo_height()//2)
                leaf.event_generate("<Enter>",x=cx,y=cy)
                leaf.event_generate("<ButtonPress-1>",x=cx,y=cy)
                target.update()
                t_start=perf_counter()
                leaf.event_generate("<ButtonRelease-1>",x=cx,y=cy)
                dt_click=(perf_counter()-t_start)*1000.0
                target.update()
                _pump(target,15)
                return dt_click

            splash_deadline=perf_counter()+3.0
            while perf_counter()<splash_deadline:
                if app._splash is None and app.winfo_ismapped():
                    break
                app.update()
                sleep(0.01)
            _pump(app,220) # allowing initial paint before lazy queue
            hb_paused[0]=False
            hb_is_cold[0]=False
            last_hb[0]=perf_counter()

            # Waiting for background after(30) lazy builder to cache pages & palette
            lazy_deadline=perf_counter()+6.0
            while (app._lazy_queue or app._palette_cache is None) and perf_counter()<lazy_deadline:
                _pump(app,30)
            if app._lazy_queue:
                raise AssertionError(f"Lazy page builder left unbuilt pages: {app._lazy_queue}")
            last_hb[0]=perf_counter()
            hb_job[0]=app.after(50,_heartbeat)
            if app.theme_mode!="Dark":
                raise AssertionError(f"Expected Dark startup theme, got {app.theme_mode}")
            if app.auth_page._username_var.get()!="" or app.auth_page._password_var.get()!="":
                raise AssertionError("AuthPage fields were not blank on initial show")
            _audit_clickable_controls(app.auth_page)
            _audit_reserved_widget_attrs(app.auth_page)

            _click(app,app.auth_page.exit_btn)
            if not isinstance(app.active_sheet,ConfirmSheet):
                raise AssertionError("AuthPage Exit button did not open ConfirmSheet")
            app._on_escape()
            _pump(app,20)
            last_hb[0]=perf_counter()

            for _ in range(100):
                _click(app,app.auth_page.toggle_pw_btn)
            vis=app.auth_page._pw_visible
            shw=str(app.auth_page.password_entry.cget("show"))
            txt=str(app.auth_page.toggle_pw_btn.cget("text"))
            if not ((not vis and shw=="*" and txt=="Show") or (vis and shw=="" and txt=="Hide")):
                raise AssertionError(f"Show/Hide password state inconsistent after 100 rapid clicks: vis={vis} show={shw!r} text={txt!r}")

            # Auth flow: Unknown user -> Register + Recovery -> Change Password -> Chips x50 -> Sign Out -> Wrong PW -> Forgot PW -> Login
            hb_paused[0]=True
            app.auth_page._username_var.set("nobody_xyz")
            app.auth_page._password_var.set("Study1234")
            _click(app,app.auth_page.submit_btn)
            _pump(app,40)
            if "No account found for 'nobody_xyz'." not in str(app.auth_page._error_lbl.cget("text")):
                raise AssertionError("Unregistered login did not show friendly message")
            _click(app,app.auth_page.create_one_btn)
            if app.auth_page._username_var.get()!="nobody_xyz":
                raise AssertionError("Create one link did not prefill username")

            app.auth_page._username_var.set("smoke_user")
            app.auth_page._display_var.set("Smoke Tester")
            app.auth_page._password_var.set("Study1234")
            _click(app,app.auth_page.submit_btn)
            _pump(app,180)
            if not isinstance(app.active_sheet,RecoveryCodeSheet):
                raise AssertionError("Sign up did not open RecoveryCodeSheet")
            _audit_reserved_widget_attrs(app.active_sheet.card)
            rec_code=app.active_sheet._code
            app.active_sheet.saved_check.select()
            app.active_sheet._on_check_changed()
            _click(app,app.active_sheet.continue_btn)
            _pump(app,100)
            if app.session.current_user is None or app.session.current_user.username!="smoke_user":
                raise AssertionError("RecoveryCodeSheet Continue did not log user in")

            _click(app,app.header.profile_chip)
            if app._popover is None:
                raise AssertionError("Profile chip did not open popover")
            _audit_reserved_widget_attrs(app._popover)
            _click(app,app._popover.item_buttons[1])
            if not isinstance(app.active_sheet,ChangePasswordSheet):
                raise AssertionError("Change Password item did not open ChangePasswordSheet")
            _audit_reserved_widget_attrs(app.active_sheet.card)
            app.active_sheet._old_var.set("Study1234")
            app.active_sheet._new_var.set("Study5678")
            app.active_sheet._conf_var.set("Study5678")
            _click(app,app.active_sheet.save_btn)
            _pump(app,160)
            if app.active_sheet is not None:
                raise AssertionError("ChangePasswordSheet did not close on valid save")

            for mode in ("Dark","Light"):
                app.apply_appearance_mode(mode,persist=False)
                _pump(app,20)
                _click(app,app.header.profile_chip)
                if app._popover is None or len(app._popover.item_buttons)!=6:
                    raise AssertionError(f"Profile popover failed for course-less user in {mode}")
                app._on_escape()
                _pump(app,10)
                app.header.profile_chip.focus_force()
                app.update()
                app.header.profile_chip.event_generate("<Return>")
                _pump(app,15)
                if app._popover is None:
                    raise AssertionError(f"Profile popover did not open via Return in {mode}")
                app._on_escape()
                _pump(app,10)
                app.header.profile_chip.focus_force()
                app.update()
                app.header.profile_chip.event_generate("<space>")
                _pump(app,15)
                if app._popover is None:
                    raise AssertionError(f"Profile popover did not open via Space in {mode}")
                app._on_escape()
                _pump(app,10)
                for _ in range(20):
                    _click(app,app.header.course_chip)
                    if app._popover is not None:
                        _audit_reserved_widget_attrs(app._popover)
                        app._on_escape()
                        _pump(app,10)
                    _click(app,app.header.profile_chip)
                    if app._popover is not None:
                        _audit_reserved_widget_attrs(app._popover)
                        app._on_escape()
                        _pump(app,10)
            app.apply_appearance_mode("Dark",persist=False)
            _pump(app,20)

            # Sign Out via rail tile -> Cancel -> Sign Out via Profile popover -> OK
            _click(app,app.rail.sign_out_tile._icon_lbl._label)
            if not isinstance(app.active_sheet,ConfirmSheet):
                raise AssertionError("Rail Sign Out tile did not open ConfirmSheet")
            app._on_escape()
            _pump(app,20)
            _click(app,app.header.profile_chip)
            _click(app,app._popover.item_buttons[-2])
            if not isinstance(app.active_sheet,ConfirmSheet):
                raise AssertionError("Sign Out did not open ConfirmSheet")
            _click(app,app.active_sheet.ok_btn)
            _pump(app,40)
            if app.session.current_user is not None:
                raise AssertionError("Sign Out did not return to AuthPage")
            if app.auth_page._username_var.get()!="" or app.auth_page._password_var.get()!="":
                raise AssertionError("AuthPage fields were not blank after Sign Out")

            _click(app,app.auth_page.signin_tab_btn)
            app.auth_page._username_var.set("smoke_user")
            app.auth_page._password_var.set("WrongPass1")
            _click(app,app.auth_page.submit_btn)
            _pump(app,160)
            if "Incorrect password. 4 attempts left." not in str(app.auth_page._error_lbl.cget("text")):
                raise AssertionError("Wrong password did not show attempts left")

            _click(app,app.auth_page.forgot_btn)
            if not isinstance(app.active_sheet,ForgotPasswordSheet):
                raise AssertionError("Forgot password link did not open ForgotPasswordSheet")
            _audit_reserved_widget_attrs(app.active_sheet.card)
            app.active_sheet._user_var.set("smoke_user")
            app.active_sheet._code_var.set(rec_code)
            app.active_sheet._pw_var.set("Reset1234")
            app.active_sheet._confirm_var.set("Reset1234")
            _click(app,app.active_sheet.reset_btn)
            _pump(app,180)
            if not isinstance(app.active_sheet,RecoveryCodeSheet):
                raise AssertionError("ForgotPasswordSheet did not show rotated RecoveryCodeSheet")
            app.active_sheet.saved_check.select()
            app.active_sheet._on_check_changed()
            _click(app,app.active_sheet.continue_btn)
            _pump(app,40)

            app.auth_page._username_var.set("smoke_user")
            app.auth_page._password_var.set("Reset1234")
            _click(app,app.auth_page.submit_btn)
            _pump(app,180)
            if app.session.current_user is None or app.current_page_key!="home":
                raise AssertionError("Login after reset did not reveal Home shell")
            lazy_deadline=perf_counter()+2.5
            while (app._lazy_queue or app._palette_cache is None) and perf_counter()<lazy_deadline:
                _pump(app,40)
            _audit_clickable_controls(app)
            _audit_reserved_widget_attrs(app)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            # Testing real ButtonPress/Release across 1100x700 & Maximized in Dark & Light modes
            for mode in ("Dark","Light"):
                hb_paused[0]=True
                app.apply_appearance_mode(mode,persist=False)
                _pump(app,40)
                _audit_clickable_controls(app)
                hb_paused[0]=False
                last_hb[0]=perf_counter()
                for geom_mode in ("1100x700","maximized"):
                    hb_paused[0]=True
                    if geom_mode=="1100x700":
                        app.state("normal")
                        app.geometry("1100x700+20+20")
                    else:
                        app.state("zoomed")
                    _pump(app,450)
                    hb_is_cold[0]=(mode=="Dark" and geom_mode=="1100x700")
                    hb_paused[0]=False
                    last_hb[0]=perf_counter()
                    for item in NAV_ITEMS:
                        hb_phase[0]=f"nav:{mode}/{geom_mode}/{item.key}"
                        dt_ms=_click(app,app.rail.tiles[item.key]._icon_lbl._label)
                        if app.current_page_key!=item.key:
                            raise AssertionError(f"[{mode}/{geom_mode}] Rail {item.key} landed on {app.current_page_key}")
                        if dt_ms>1000.0:
                            raise AssertionError(f"[{mode}/{geom_mode}] Page switch {item.key} took {dt_ms:.1f}ms > 1000ms")
                        if app.rail.get_active_count()!=1 or not app.rail.tiles[item.key].indicator_visible:
                            raise AssertionError(f"[{mode}/{geom_mode}] Rail active/indicator invalid on {item.key}")
                        for k,t in app.rail.tiles.items():
                            if t.pressed:
                                raise AssertionError(f"Stuck pressed flag on rail tile {k}")

                    # Home quick tiles + hero CTAs via real clicks
                    hb_paused[0]=True
                    hb_phase[0]=f"home_tiles:{mode}/{geom_mode}"
                    _click(app,app.rail.tiles["home"]._pill)
                    home=app.router.current_page
                    assert home is not None
                    if mode=="Light":
                        if home._ring_canvas.cget("bg")!=pick(SURFACE,"Light") or home._heat_canvas.cget("bg")!=pick(SURFACE,"Light"):
                            raise AssertionError("Light mode did not repaint Home ring/heatmap canvases")
                    for tkey,expected in (("curriculum","curriculum"),("practice","practice"),("scheduler","scheduler"),("analytics","analytics"),("insights","insights")):
                        _click(app,home.quick_tiles[tkey])
                        if app.current_page_key!=expected:
                            raise AssertionError(f"[{mode}] Home tile {tkey} routed to {app.current_page_key}")
                        _click(app,app.rail.tiles["home"]._pill)
                    _click(app,home.start_btn)
                    if app.current_page_key!="practice":
                        raise AssertionError(f"[{mode}] Start Studying button failed")
                    _click(app,app.header.back_btn)
                    if app.current_page_key!="home":
                        raise AssertionError(f"[{mode}] Header Back button failed")
                    _click(app,app.header.forward_btn)
                    if app.current_page_key!="practice":
                        raise AssertionError(f"[{mode}] Header Forward button failed")
                    _click(app,app.rail.tiles["home"]._pill)
                    hb_is_cold[0]=False
                    hb_paused[0]=False
                    last_hb[0]=perf_counter()

            # Header help/theme buttons + Command Palette + Tooltip in Light mode
            hb_phase[0]="shortcuts"
            hb_paused[0]=True
            _click(app,app.header.help_btn)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            if not isinstance(app.active_sheet,ShortcutsSheet):
                raise AssertionError("Header help button did not open ShortcutsSheet")
            if app.active_sheet.scrim.cget("bg")!=pick(SCRIM,"Light"):
                raise AssertionError("Light mode scrim did not repaint")
            _audit_clickable_controls(app.active_sheet.card)
            hb_paused[0]=True
            app._on_escape()
            _pump(app,25)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            hb_phase[0]="tooltip"
            tip=app.rail.tiles["home"]._tooltip
            tip.show()
            _pump(app,15)
            if tip._win is None or tip._win.cget("bg")!=pick(RAISED,"Light"):
                raise AssertionError("Light mode tooltip failed to render with Light background")
            tip.hide()
            _pump(app,10)

            hb_phase[0]="palette"
            _click(app,app.header.search_pill)
            pal=app.active_palette
            if pal is None:
                raise AssertionError("Header search pill did not open CommandPalette")
            if pal._results.cget("bg")!=pick(SURFACE,"Light"):
                raise AssertionError("Light mode palette results did not repaint")
            _audit_clickable_controls(pal)
            pal.set_query("model")
            _pump(app,20)
            if not any(e.key=="insights" for e in pal.filtered_entries):
                raise AssertionError("Palette filter failed for 'model'")
            _click(app,pal._row_widgets[0])
            if app.current_page_key!="insights":
                raise AssertionError(f"Palette click landed on {app.current_page_key}")

            # Curriculum flow: Course Library -> Artificial Intelligence, create 2nd course, switch, add topic, cycle error, graph, delete
            hb_phase[0]="curriculum"
            hb_is_cold[0]=True
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            _click(app,app.rail.tiles["curriculum"]._pill)
            curr=app.router.current_page
            assert curr is not None
            _audit_clickable_controls(curr)
            hb_is_cold[0]=False
            hb_paused[0]=True
            _click(app,curr.library_btn)
            lib_sheet=app.active_sheet
            assert lib_sheet is not None
            _click(app,lib_sheet.add_btns["Artificial Intelligence"])
            _pump(app,120)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            if len(curr._tree_nodes)!=18:
                raise AssertionError(f"AI template expected 18 topics, got {len(curr._tree_nodes)}")

            hb_paused[0]=True
            _click(app,curr.new_course_btn)
            c_sheet=app.active_sheet
            assert c_sheet is not None
            c_sheet._code_var.set("CS-101")
            c_sheet._name_var.set("Intro CS")
            _click(app,c_sheet.two_weeks_btn)
            _click(app,c_sheet.save_btn)
            _pump(app,30)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            _click(app,app.header.course_chip)
            if app._popover is None:
                raise AssertionError("Course chip did not open course dropdown")
            _click(app,app._popover.item_buttons[0])
            _pump(app,25)
            if app.session.current_course() is None or (app.session.current_course() or {}).get("code")!="CS-272":
                raise AssertionError("Course switch via header dropdown failed")

            hb_paused[0]=True
            _click(app,curr.add_topic_btn)
            t_sheet=app.active_sheet
            assert t_sheet is not None
            t_sheet._name_var.set("Smoke Topic")
            _click(app,t_sheet.save_btn)
            _pump(app,25)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            if len(curr._tree_nodes)!=19:
                raise AssertionError(f"Add Topic expected 19 topics, got {len(curr._tree_nodes)}")

            hb_paused[0]=True
            _click(app,curr.add_prereq_btn)
            p_sheet=app.active_sheet
            assert p_sheet is not None
            p_sheet._pre_var.set("A* Search, Admissibility and Consistency")
            p_sheet._dep_var.set("AI Foundations, Rationality and Ethics")
            hb_paused[0]=True
            _click(app,p_sheet.save_btn)
            _pump(app,20)
            if "cycle" not in str(p_sheet._err_lbl.cget("text")).lower():
                raise AssertionError("Prerequisite cycle did not display friendly error")
            app._on_escape()
            _pump(app,20)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            hb_paused[0]=True
            _click(app,curr.graph_view_btn)
            _pump(app,30)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            if not curr._node_bboxes:
                raise AssertionError("Graph view did not render DAG nodes")
            hb_paused[0]=True
            _click(app,curr.tree_view_btn)
            _pump(app,20)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            hb_paused[0]=True
            _click(app,app.header.course_chip)
            assert app._popover is not None
            _click(app,app._popover.item_buttons[1])
            _pump(app,25)
            _click(app,curr.delete_course_btn)
            assert isinstance(app.active_sheet,ConfirmSheet)
            _click(app,app.active_sheet.ok_btn)
            _pump(app,60)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            last_hb[0]=perf_counter()
            if len(app.session.curriculum.list_courses(getattr(app.session.current_user,"id",0)))!=1:
                raise AssertionError("Delete course did not remove CS-101")

            # 20 rapid page switches + 10 simulated resizes
            hb_paused[0]=True
            app.state("normal")
            app.geometry("1200x740+20+20")
            _pump(app,200)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            hb_phase[0]="rapid_20"
            keys=[item.key for item in NAV_ITEMS]
            for i in range(20):
                app.navigate(keys[i%len(keys)])
                app.update()
            hb_paused[0]=True
            for i in range(10):
                app.geometry(f"{1100+(i%5)*50}x{700+(i%4)*30}+20+20")
                app.update()
            _pump(app,220)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            # Dark -> Light -> System -> Dark twice
            hb_paused[0]=True
            for _ in range(2):
                for mode in ("Dark","Light","System","Dark"):
                    app.apply_appearance_mode(mode,persist=False)
                    _pump(app,25)
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            # Stacked sheets + scrim click + Esc chain + dirty page
            if hb_job[0]:
                try: app.after_cancel(hb_job[0])
                except Exception: pass
                hb_job[0]=""
            if cold_gaps:
                raise AssertionError(f"Cold heartbeat gaps > 350ms detected: {cold_gaps}")
            if warm_gaps:
                raise AssertionError(f"Warm heartbeat gaps > 200ms detected: {warm_gaps}")
            logger.info("Smoke heartbeat max: cold=%.1fms warm=%.1fms",cold_max[0],warm_max[0])

            _click(app,app.rail.settings_tile._pill)
            if not isinstance(app.active_sheet,SettingsSheet):
                raise AssertionError("Settings rail tile did not open SettingsSheet")
            _audit_clickable_controls(app.active_sheet.card)
            _click(app,app.active_sheet.shortcuts_btn)
            if not isinstance(app.active_sheet,ShortcutsSheet) or app.sheet_manager.stack_depth!=2:
                raise AssertionError("Settings -> Shortcuts stack failed")
            hb_paused[0]=True
            app._on_escape()
            _pump(app,25)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            _click(app,app.active_sheet.about_btn)
            if not isinstance(app.active_sheet,AboutSheet) or app.sheet_manager.stack_depth!=2:
                raise AssertionError("Settings -> About stack failed")
            _audit_clickable_controls(app.active_sheet.card)
            app._on_escape()
            _pump(app,20)
            hb_paused[0]=True
            app._on_escape()
            _pump(app,25)
            hb_paused[0]=False
            last_hb[0]=perf_counter()
            if app.sheet_manager.has_open_sheet:
                raise AssertionError("Esc did not close SettingsSheet")

            app.open_shortcuts()
            _pump(app,25)
            top_sh=app.active_sheet
            assert isinstance(top_sh,ShortcutsSheet)
            scrim_target=getattr(top_sh.scrim,"_canvas",top_sh.scrim)
            scrim_target.event_generate("<ButtonRelease-1>",x=4,y=4)
            _pump(app,25)
            if app.sheet_manager.has_open_sheet:
                raise AssertionError("Scrim click did not close ShortcutsSheet")

            # Esc priority chain: entry text clear -> unfocus -> task confirm -> dirty page
            app.navigate("dashboard")
            _pump(app,25)
            dash_page=app.router.current_page
            assert dash_page is not None
            probe_entry=CTkEntry(dash_page)
            probe_entry.place(x=24,y=24)
            probe_entry.insert(0,"draft")
            _pump(app,20)
            probe_entry._entry.focus_force()
            _pump(app,20)
            app._on_escape()
            _pump(app,20)
            if probe_entry.get()!="":
                raise AssertionError("Esc did not clear focused entry text")
            app._on_escape()
            _pump(app,20)
            if app.focus_get() is probe_entry._entry:
                raise AssertionError("Second Esc did not remove focus from empty entry")
            probe_entry.destroy()

            dirty_state={"dirty":True,"discarded":False}
            orig_is_dirty=dash_page.is_dirty
            orig_discard=dash_page.discard
            setattr(dash_page,"is_dirty",lambda:dirty_state["dirty"])
            def _do_discard():
                dirty_state["dirty"]=False
                dirty_state["discarded"]=True
            setattr(dash_page,"discard",_do_discard)
            try:
                app._on_escape()
                _pump(app,25)
                if not isinstance(app.active_sheet,ConfirmSheet):
                    raise AssertionError("Esc on dirty page did not open Unsaved changes sheet")
                app._on_escape()
                _pump(app,25)
                if app.current_page_key!="dashboard" or not dirty_state["dirty"]:
                    raise AssertionError("Canceling dirty prompt did not stay on page")
                app._on_escape()
                _pump(app,25)
                assert isinstance(app.active_sheet,ConfirmSheet)
                _click(app,app.active_sheet.ok_btn)
                if not dirty_state["discarded"] or app.current_page_key=="dashboard":
                    raise AssertionError("OK on dirty prompt did not discard and navigate back")
            finally:
                setattr(dash_page,"is_dirty",orig_is_dirty)
                setattr(dash_page,"discard",orig_discard)

            # Saving settings (keep Dark), toggling session-only Light, restart app2 -> verify Dark startup + persisted prefs
            sh=app.open_settings()
            _pump(app,25)
            assert sh is not None
            sh._theme_var.set("Light")
            sh._handle_theme_preview("Light")
            _pump(app,20)
            if sh.scrim.cget("bg")!=pick(SCRIM,"Light"):
                raise AssertionError("SettingsSheet Light preview did not repaint scrim")
            sh._theme_var.set("Dark")
            sh._handle_theme_preview("Dark")
            sh._anim_var.set(False)
            sh._hours_var.set(5.5)
            sh._confirm_exit_var.set(True)
            _click(app,sh.save_btn)
            _click(app,app.header.theme_btn)
            _pump(app,20)
            if app.theme_mode!="Light":
                raise AssertionError("Header theme toggle did not switch session to Light")

            # Deleting smoke_user account from Profile popover -> DeleteAccountSheet -> re-register check
            hb_paused[0]=True
            _click(app,app.header.profile_chip)
            _click(app,app._popover.item_buttons[-1])
            if not isinstance(app.active_sheet,DeleteAccountSheet):
                raise AssertionError("Delete Account popover item did not open DeleteAccountSheet")
            _audit_reserved_widget_attrs(app.active_sheet.card)
            if str(app.active_sheet.delete_btn.cget("state"))!="disabled":
                raise AssertionError("Delete Permanently should start disabled")
            app.active_sheet._pw_var.set("Reset1234")
            app.active_sheet._user_var.set("smoke_user")
            _pump(app,10)
            app.active_sheet._pw_var.set("")
            app.active_sheet._user_var.set("")
            _pump(app,10)
            app.active_sheet._pw_var.set("Reset1234")
            app.active_sheet._user_var.set("smoke_user")
            _click(app,app.active_sheet.delete_btn)
            _pump(app,160)
            if app.session.current_user is not None:
                raise AssertionError("Delete Account did not return to AuthPage")
            if app.auth_page._username_var.get()!="" or app.auth_page._password_var.get()!="":
                raise AssertionError("AuthPage fields were not blank after Delete Account")
            hb_paused[0]=False
            last_hb[0]=perf_counter()

            if hb_job[0]:
                try: app.after_cancel(hb_job[0])
                except Exception: pass

            app.shutdown()
            app=None

            demo_db=Path(smoke_dir.name)/"demo_smoke.db"
            app2=StudyPilotApp(show_splash=False,start_maximized=False,db_path=demo_db)
            _pump(app2,60)
            if app2.theme_mode!="Dark" or abs(app2.daily_study_hours-5.5)>1e-6 or app2._animations_enabled is not False:
                raise AssertionError("Startup theme was not Dark or settings did not persist across restart")

            # Demo login via real click -> Home, Dashboard (Dark & Light charts), Practice (10 Qs + Esc) -> Exit < 2s
            _click(app2,app2.auth_page.demo_btn)
            demo_deadline=perf_counter()+6.0
            while app2.session.current_user is None and perf_counter()<demo_deadline:
                _pump(app2,30)
            if app2.session.current_user is None or app2.session.current_user.username!="demo":
                raise AssertionError("Demo Student login button did not sign in as demo")
            _pump(app2,80)

            home2:Any=app2.router.current_page
            assert home2 is not None
            if home2._readiness_pct<=0.0 or not home2._has_activity:
                raise AssertionError("Demo Home did not populate real readiness/heatmap")

            _click(app2,app2.rail.tiles["dashboard"]._pill)
            _pump(app2,60)
            dash:Any=app2.router.current_page
            assert dash is not None
            _audit_clickable_controls(dash)
            before_answers=int(dash._answers_total)
            if before_answers<150:
                raise AssertionError(f"Demo Dashboard expected >=150 answers, got {before_answers}")
            app2.apply_appearance_mode("Dark",persist=False)
            _pump(app2,40)
            app2.apply_appearance_mode("Light",persist=False)
            _pump(app2,40)

            _click(app2,app2.rail.tiles["practice"]._pill)
            _pump(app2,40)
            prac:Any=app2.router.current_page
            assert prac is not None
            _audit_clickable_controls(prac)

            for q_idx in range(10):
                if q_idx==5:
                    app2.apply_appearance_mode("Dark",persist=False)
                    _pump(app2,30)
                prompt=prac._prompt
                assert prompt is not None
                want_correct=(q_idx%2==0)
                choice=prompt.correct_index if want_correct else (prompt.correct_index+1)%4
                _click(app2,prac.option_tiles[choice])
                if q_idx==0:
                    app2._on_escape()
                    _pump(app2,25)
                    if not isinstance(app2.active_sheet,ConfirmSheet):
                        raise AssertionError("Esc on unsubmitted Practice answer did not open ConfirmSheet")
                    app2._on_escape()
                    _pump(app2,25)
                _click(app2,prac.submit_btn)
                _pump(app2,20)
                res_txt=str(prac._res_title_lbl.cget("text"))
                if want_correct and "Correct" not in res_txt:
                    raise AssertionError(f"Expected Correct result panel, got {res_txt}")
                if not want_correct and "Incorrect" not in res_txt:
                    raise AssertionError(f"Expected Incorrect result panel, got {res_txt}")
                _click(app2,prac.next_btn)
                _pump(app2,20)

            if not prac._summary_card.winfo_ismapped():
                raise AssertionError("Practice session summary card did not appear after 10 questions")

            _click(app2,prac.go_dash_btn)
            _pump(app2,50)
            after_answers=int(dash._answers_total)
            if after_answers!=before_answers+10:
                raise AssertionError(f"Dashboard did not refresh after 10 answers ({before_answers} -> {after_answers})")
            app2.apply_appearance_mode("Light",persist=False)
            _pump(app2,30)

            # Scheduler: generate feasible + infeasible (relaxed banner) plans, mark slot done
            _click(app2,app2.rail.tiles["scheduler"]._pill)
            _pump(app2,40)
            sched:Any=app2.router.current_page
            assert sched is not None
            _audit_clickable_controls(sched)
            sched.generate_plan(daily_minutes=180)
            _pump(app2,25)
            sched.generate_plan(daily_minutes=30)
            _pump(app2,25)
            if not sched._relaxed_banner.winfo_ismapped():
                raise AssertionError("Infeasible daily_minutes=30 did not show relaxed banner")
            sched.generate_plan(daily_minutes=120)
            _pump(app2,25)
            day_totals:dict[str,int]={}
            topic_dates:dict[int,list[str]]={}
            for slot in sched._items:
                d=str(slot["plan_date"])
                day_totals[d]=day_totals.get(d,0)+int(slot["minutes"])
                topic_dates.setdefault(int(slot["topic_id"]),[]).append(d)
            for d,total_m in day_totals.items():
                if total_m>120:
                    raise AssertionError(f"Demo plan exceeded 120 min on {d}: {total_m}")
            if app2.session.current_course_id is not None:
                for row in app2.session.curriculum.list_topics(app2.session.current_course_id):
                    tid=int(row["id"])
                    if tid not in topic_dates:
                        continue
                    for pid in row.get("prereq_ids",()):
                        if int(pid) in topic_dates and min(topic_dates[int(pid)])>max(topic_dates[tid]):
                            raise AssertionError(f"Demo plan violated prerequisite order: {pid} -> {tid}")
            if sched._items:
                sched._toggle_slot_done(int(sched._items[0]["id"]))
                _pump(app2,20)
                if not any(str(x["status"])=="done" for x in sched._items):
                    raise AssertionError("Marking slot done did not update schedule item")

            # Analytics: switch topics & themes
            _click(app2,app2.rail.tiles["analytics"]._pill)
            _pump(app2,50)
            ana:Any=app2.router.current_page
            assert ana is not None
            _audit_clickable_controls(ana)
            if len(ana._mastery_rows)>=2:
                ana._on_topic_changed(str(ana._mastery_rows[1]["name"]))
                _pump(app2,25)
            app2.apply_appearance_mode("Dark",persist=False)
            _pump(app2,30)

            # Model Insights: move every slider, toggle chip, test Forgetting & Thompson, switch theme twice
            _click(app2,app2.rail.tiles["insights"]._pill)
            _pump(app2,50)
            ins:Any=app2.router.current_page
            assert ins is not None
            _audit_clickable_controls(ins)
            for k,val in (("p_init",0.35),("p_learn",0.25),("p_guess",0.15),("p_slip",0.05)):
                ins.bkt_sliders[k].set(val)
                ins._on_bkt_slider(k)
            _click(app2,ins._seq_btns[1])
            _click(app2,ins.tab_btns["forgetting"])
            ins.hl_slider.set(8.5)
            ins._on_hl_changed(8.5)
            _click(app2,ins.sim_review_btn)
            _click(app2,ins.tab_btns["thompson"])
            _click(app2,ins.draw_sample_btn)
            if "Picked" not in str(ins._sample_lbl.cget("text")):
                raise AssertionError("Thompson Draw sample did not explain picked topic")
            _click(app2,ins.tab_btns["evaluation"])
            _pump(app2,30)
            _click(app2,ins.eval_tab.run_btn)
            eval_deadline=perf_counter()+8.0
            while ins.eval_tab._busy_overlay is not None and perf_counter()<eval_deadline:
                _pump(app2,40)
            if ins.eval_tab._data is None:
                raise AssertionError("Evaluation tab Run evaluation did not populate results")
            for _ in range(2):
                app2.apply_appearance_mode("Light",persist=False)
                _pump(app2,25)
                app2.apply_appearance_mode("Dark",persist=False)
                _pump(app2,25)

            # Scrolling audit across pages, EvaluationTab & SettingsSheet at 1100x700 & 1366x768
            for geom in ("1100x700+20+20","1366x768+20+20"):
                app2.geometry(geom)
                _pump(app2,30)
                for pg_key in ("home","dashboard","curriculum","practice","scheduler","analytics","insights"):
                    _click(app2,app2.rail.tiles[pg_key]._pill)
                    _pump(app2,30)
                    pg_obj:Any=app2.router.current_page
                    host=getattr(pg_obj,"_scroll_host",None)
                    assert host is not None
                    host._sync_geometry()
                    if abs(host._canvas.yview()[0])>1e-3:
                        raise AssertionError(f"Page {pg_key} did not reset scroll to top on navigation")
                    if host._can_scroll:
                        host.handle_key("Next")
                        host.handle_key("End")
                        if host._canvas.yview()[1]<0.99:
                            raise AssertionError(f"Page {pg_key} End key did not reach bottom at {geom}")
                        host.handle_key("Prior")
                        host.handle_key("Home")
                _click(app2,ins.tab_btns["evaluation"])
                _pump(app2,30)
                ins.eval_tab._scroll_frame._sync_geometry()
                if ins.eval_tab._scroll_frame._can_scroll:
                    ins.eval_tab._scroll_frame.handle_key("End")
                    if ins.eval_tab._scroll_frame._canvas.yview()[1]<0.99:
                        raise AssertionError(f"EvaluationTab End key did not reach bottom at {geom}")
                    ins.eval_tab._scroll_frame.handle_key("Home")
            sh_set=app2.open_settings()
            _pump(app2,30)
            assert sh_set is not None and hasattr(sh_set,"_body_scroll")
            sh_set._body_scroll._sync_geometry()
            sh_set.handle_scroll_key("End")
            sh_set.handle_scroll_key("Home")
            sh_set.close()
            _pump(app2,20)

            # Switch Account from demo -> register fresh user -> assert zero demo data leaks
            _click(app2,app2.header.profile_chip)
            assert app2._popover is not None
            _click(app2,app2._popover.item_buttons[3])
            if not isinstance(app2.active_sheet,ConfirmSheet):
                raise AssertionError("Switch Account did not open ConfirmSheet")
            _click(app2,app2.active_sheet.ok_btn)
            _pump(app2,40)
            if app2.session.current_user is not None:
                raise AssertionError("Switch Account did not sign out demo")
            _click(app2,app2.auth_page.signup_tab_btn)
            app2.auth_page._username_var.set("isolated_u")
            app2.auth_page._display_var.set("Isolated User")
            app2.auth_page._password_var.set("Isolate123")
            _click(app2,app2.auth_page.submit_btn)
            _pump(app2,180)
            assert isinstance(app2.active_sheet,RecoveryCodeSheet)
            app2.active_sheet.saved_check.select()
            app2.active_sheet._on_check_changed()
            _click(app2,app2.active_sheet.continue_btn)
            _pump(app2,100)
            if app2.session.current_course_id is not None:
                raise AssertionError("New user inherited previous user's course")
            home_iso:Any=app2.router.current_page
            assert home_iso is not None
            if home_iso._readiness_pct>0.0 or home_iso._has_activity:
                raise AssertionError("New user saw previous demo user's readiness/activity")

            # Clicking every rail tile 20x & verifying exactly 1 active tile
            for _ in range(20):
                for tile in app2.rail.tiles.values():
                    _click(app2,tile._pill)
                    if app2.rail.get_active_count()!=1:
                        raise AssertionError("Rail active count != 1 during 20x click stress")
            _click(app2,app2.rail.tiles["home"]._pill)
            _pump(app2,20)

            app2.apply_appearance_mode("Light",persist=False)
            _pump(app2,25)

            # Verifying Ctrl+Q and WM_DELETE_WINDOW open Exit ConfirmSheet, then exit via rail < 2s
            app2.event_generate("<Control-q>")
            _pump(app2,20)
            if not isinstance(app2.active_sheet,ConfirmSheet):
                raise AssertionError("Ctrl+Q did not open Exit ConfirmSheet")
            app2._on_escape()
            _pump(app2,15)
            app2.request_exit()
            if not isinstance(app2.active_sheet,ConfirmSheet):
                raise AssertionError("WM_DELETE_WINDOW / request_exit did not open Exit ConfirmSheet")
            app2._on_escape()
            _pump(app2,15)

            _click(app2,app2.rail.exit_tile._pill)
            if not isinstance(app2.active_sheet,ConfirmSheet):
                raise AssertionError("Exit rail tile did not open Exit ConfirmSheet")
            if app2.active_sheet.scrim.cget("bg")!=pick(SCRIM,"Light"):
                raise AssertionError("Light mode ConfirmSheet scrim did not repaint")
            _audit_clickable_controls(app2.active_sheet.card)
            exit_t0=perf_counter()
            _click(app2,app2.active_sheet.ok_btn)
            exit_elapsed=perf_counter()-exit_t0
            if exit_elapsed>=2.0:
                raise AssertionError(f"Exit shutdown took {exit_elapsed:.2f}s >= 2.0s")
            app2=None

        if caught:
            first=str(caught[0].message)
            raise AssertionError(f"Unexpected warning: {first}")

        logger.info("Smoke test passed")
        print("OK")
        return 0
    except Exception as exc:
        logger.error("Smoke test failed: %s\n%s",exc,format_exc())
        if app is not None:
            app.shutdown()
        if app2 is not None:
            app2.shutdown()
        print(f"FAIL: {exc}")
        return 1
    finally:
        try:
            if prior_settings is not None:
                SETTINGS_PATH.write_text(prior_settings,encoding="utf-8")
            elif SETTINGS_PATH.is_file():
                SETTINGS_PATH.unlink()
        except OSError:
            pass
        try:
            set_log_dir(None)
            close_logging()
        except Exception:
            pass
        try:
            smoke_dir.cleanup()
        except OSError:
            pass

def main():
    # Parsing CLI arguments & launch self-test, smoke test or desktop app
    parser=ArgumentParser(description=APP_DESCRIPTION)
    parser.add_argument("--selftest",action="store_true",help="Run headless foundation self-test")
    parser.add_argument("--smoke",action="store_true",help="Run GUI smoke test")
    args=parser.parse_args()

    if args.selftest:
        return run_selftest()
    if args.smoke:
        return run_smoke()

    ensure_dirs()
    
    app=StudyPilotApp()
    app.mainloop()
    
    return 0

if __name__=="__main__":
    exit(main())