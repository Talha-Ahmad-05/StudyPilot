"""Adaptive Practice workspace with Thompson topic selection, BKT updates, and session summary."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel,CTkOptionMenu,CTkProgressBar,StringVar
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.interaction import resync_hover
from presentation.components.practice_widgets import OptionTile
from presentation.pages.base_page import BasePage
from presentation.theme import ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_SOFT,BG,BORDER,DANGER,DANGER_SOFT,FONTS,icon,icon_font,MUTED,RADIUS_LG,RADIUS_MD,RADIUS_PILL,RAISED,SUCCESS,SUCCESS_SOFT,SURFACE,TEXT,WARNING,WARNING_SOFT
from time import monotonic
from tkinter import TclError
from typing import Any

_CONFIDENCE_CHOICES=(("Guess",0.25),("Fairly sure",0.60),("Sure",0.90))

def _diff_badge(val:float)->tuple[str,Any,Any]:
    """Map numeric difficulty to display label and color tokens."""
    if val<=0.35:
        return ("Easy",SUCCESS,SUCCESS_SOFT)
    if val<=0.65:
        return ("Medium",WARNING,WARNING_SOFT)
    return ("Hard",DANGER,DANGER_SOFT)

def _format_secs(seconds:float)->str:
    """Format elapsed seconds as MM:SS."""
    total=max(0,int(seconds))
    mins,secs=divmod(total,60)
    return f"{mins:02d}:{secs:02d}"

class PracticePage(BasePage):
    """Timed adaptive practice quiz page wired to PracticeService and Session."""

    def __init__(self,master:Any,on_navigate:Callable[[str],None])->None:
        """Create the Adaptive Practice page."""
        super().__init__(master,page_key="practice")
        self._on_navigate=on_navigate

        self._session_len=10
        self._topic_filter_id:int|None=None
        self._diff_filter="Adaptive"
        self._topic_name_to_id:dict[str,int|None]={"All Topics":None}
        self._confidence_val=0.60
        self._selected_idx:int|None=None
        self._submitted=False
        self._prompt:Any=None
        self._why_text=""

        self._answered_count=0
        self._correct_count=0
        self._session_total_secs=0.0
        self._q_start_ts=0.0
        self._topic_start_mastery:dict[str,float]={}
        self._topic_end_mastery:dict[str,float]={}
        self._timer_job:str|None=None
        self._bar_tween:int|None=None
        self._filters_dirty=True
        self._unsubs:list[Callable[[],None]]=[]
        self._key_binds:list[tuple[str,str]]=[]

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        self._build_top_bar()
        self._build_main_host()
        self._bind_session_and_keys()
        self._show_view("empty")

    def _app(self)->Any:
        """Return root StudyPilotApp instance safely."""
        try:
            return self.winfo_toplevel()
        except TclError:
            return None

    def _session(self)->Any:
        """Return active Session from root app."""
        return getattr(self._app(),"session",None)

    def _scheduler(self)->Any:
        """Return root AfterScheduler."""
        return getattr(self._app(),"_scheduler",None)

    def _ticker(self)->Any:
        """Return root Ticker."""
        return getattr(self._app(),"ticker",None)

    def _build_top_bar(self)->None:
        """Build course/topic filter bar, 5/10/20 count selector, progress bar, and timer."""
        top=Card(self)
        top.grid(row=0,column=0,sticky="ew",padx=22,pady=(16,10))
        top.grid_columnconfigure(3,weight=1)

        self._course_chip=CTkLabel(
            top,
            text="No course",
            font=FONTS["caption_bold"],
            text_color=ACCENT,
            fg_color=ACCENT_SOFT,
            corner_radius=RADIUS_PILL,
            padx=12,
            pady=5,
        )
        self._course_chip.grid(row=0,column=0,padx=(16,8),pady=12)

        self._topic_var=StringVar(value="All Topics")
        self.topic_menu=CTkOptionMenu(
            top,
            variable=self._topic_var,
            values=["All Topics"],
            command=self._on_topic_filter_selected,
            fg_color=RAISED,
            button_color=ACCENT,
            text_color=TEXT,
            height=30,
            width=210,
            font=FONTS["small"],
        )
        self.topic_menu.grid(row=0,column=1,padx=(0,8),pady=12)

        self._diff_var=StringVar(value="Adaptive")
        self.diff_menu=CTkOptionMenu(
            top,
            variable=self._diff_var,
            values=["Adaptive","Easy","Medium","Hard"],
            command=self._on_diff_filter_selected,
            fg_color=RAISED,
            button_color=ACCENT,
            text_color=TEXT,
            height=30,
            width=116,
            font=FONTS["small"],
        )
        self.diff_menu.grid(row=0,column=2,padx=(0,12),pady=12)

        prog_wrap=CTkFrame(top,fg_color="transparent")
        prog_wrap.grid(row=0,column=3,sticky="ew",padx=8,pady=12)
        prog_wrap.grid_columnconfigure(0,weight=1)
        self._prog_lbl=CTkLabel(prog_wrap,text="Question 0 / 10",font=FONTS["caption_bold"],text_color=MUTED,anchor="w")
        self._prog_lbl.grid(row=0,column=0,sticky="w")
        self._prog_bar=CTkProgressBar(prog_wrap,height=8,corner_radius=4,fg_color=RAISED,progress_color=ACCENT)
        self._prog_bar.set(0.0)
        self._prog_bar.grid(row=1,column=0,sticky="ew",pady=(4,0))

        len_wrap=CTkFrame(top,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        len_wrap.grid(row=0,column=4,padx=(8,10),pady=12)
        self.len_btns:dict[int,HoverButton]={}
        for idx,cnt in enumerate((5,10,20)):
            btn=HoverButton(
                len_wrap,
                text=str(cnt),
                command=lambda n=cnt:self.set_session_length(n),
                variant="accent" if cnt==10 else "ghost",
                width=36,
                height=28,
                corner_radius=8,
                font=FONTS["caption_bold"],
                tooltip_text=f"{cnt}-question session",
            )
            btn.grid(row=0,column=idx,padx=2,pady=2)
            self.len_btns[cnt]=btn

        timer_chip=CTkFrame(top,fg_color=ACCENT2_SOFT,border_color=BORDER,border_width=1,corner_radius=RADIUS_PILL)
        timer_chip.grid(row=0,column=5,padx=(0,16),pady=12)
        CTkLabel(timer_chip,text=icon("clock"),font=icon_font(12),text_color=ACCENT2_TEXT).grid(row=0,column=0,padx=(10,4),pady=5)
        self._timer_lbl=CTkLabel(timer_chip,text="00:00",font=FONTS["mono_small"],text_color=ACCENT2_TEXT)
        self._timer_lbl.grid(row=0,column=1,padx=(0,10),pady=5)

    def _build_main_host(self)->None:
        """Build main content container switching between quiz card, summary, and empty state."""
        self._host=CTkFrame(self,fg_color="transparent")
        self._host.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,18))
        self._host.grid_columnconfigure(0,weight=1)
        self._host.grid_rowconfigure(0,weight=1)

        # 1. Question Card
        self._quiz_card=Card(self._host)
        self._quiz_card.grid_columnconfigure(0,weight=1)
        self._quiz_card.grid_rowconfigure(3,weight=1)

        meta=CTkFrame(self._quiz_card,fg_color="transparent")
        meta.grid(row=0,column=0,sticky="ew",padx=24,pady=(18,6))
        meta.grid_columnconfigure(2,weight=1)
        self._q_topic_lbl=CTkLabel(
            meta,
            text="Topic",
            font=FONTS["caption_bold"],
            text_color=ACCENT,
            fg_color=ACCENT_SOFT,
            corner_radius=RADIUS_PILL,
            padx=10,
            pady=3,
        )
        self._q_topic_lbl.grid(row=0,column=0,padx=(0,8))
        self._q_diff_lbl=CTkLabel(
            meta,
            text="Medium",
            font=FONTS["caption_bold"],
            text_color=WARNING,
            fg_color=WARNING_SOFT,
            corner_radius=RADIUS_PILL,
            padx=10,
            pady=3,
        )
        self._q_diff_lbl.grid(row=0,column=1)
        self._why_top_lbl=CTkLabel(meta,text="",font=FONTS["caption"],text_color=MUTED,anchor="e")
        self._why_top_lbl.grid(row=0,column=2,sticky="e",padx=(12,0))

        self._stem_lbl=CTkLabel(
            self._quiz_card,
            text="",
            font=FONTS["h2"],
            text_color=TEXT,
            anchor="w",
            justify="left",
            wraplength=880,
        )
        self._stem_lbl.grid(row=1,column=0,sticky="ew",padx=24,pady=(4,12))

        opts_wrap=CTkFrame(self._quiz_card,fg_color="transparent")
        opts_wrap.grid(row=2,column=0,sticky="ew",padx=24)
        opts_wrap.grid_columnconfigure(0,weight=1)
        self.option_tiles:list[OptionTile]=[]
        for idx,letter in enumerate(("A","B","C","D")):
            tile=OptionTile(opts_wrap,letter=letter,command=lambda i=idx:self.select_option(i))
            tile.grid(row=idx,column=0,sticky="ew",pady=(0,8))
            self.option_tiles.append(tile)

        # Result panel (hidden until submitted)
        self._result_panel=CTkFrame(
            self._quiz_card,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        self._result_panel.grid_columnconfigure(0,weight=1)
        self._res_title_lbl=CTkLabel(self._result_panel,text="",font=FONTS["body_semi"],text_color=TEXT,anchor="w")
        self._res_title_lbl.grid(row=0,column=0,sticky="w",padx=16,pady=(10,2))
        self._res_expl_lbl=CTkLabel(self._result_panel,text="",font=FONTS["small"],text_color=TEXT,anchor="w",justify="left",wraplength=820)
        self._res_expl_lbl.grid(row=1,column=0,sticky="ew",padx=16,pady=(0,6))

        delta_row=CTkFrame(self._result_panel,fg_color="transparent")
        delta_row.grid(row=2,column=0,sticky="ew",padx=16,pady=(0,4))
        delta_row.grid_columnconfigure(1,weight=1)
        self._res_delta_lbl=CTkLabel(delta_row,text="",font=FONTS["caption_bold"],text_color=ACCENT,anchor="w")
        self._res_delta_lbl.grid(row=0,column=0,padx=(0,12))
        self._res_mastery_bar=CTkProgressBar(delta_row,height=8,width=180,corner_radius=4,fg_color=SURFACE,progress_color=ACCENT)
        self._res_mastery_bar.set(0.0)
        self._res_mastery_bar.grid(row=0,column=1,sticky="w")
        self._res_why_lbl=CTkLabel(self._result_panel,text="",font=FONTS["caption"],text_color=MUTED,anchor="w",justify="left",wraplength=820)
        self._res_why_lbl.grid(row=3,column=0,sticky="ew",padx=16,pady=(0,10))

        # Bottom controls: confidence + Submit / Next
        foot=CTkFrame(self._quiz_card,fg_color="transparent")
        foot.grid(row=4,column=0,sticky="ew",padx=24,pady=(10,18))
        foot.grid_columnconfigure(1,weight=1)

        conf_wrap=CTkFrame(foot,fg_color="transparent")
        conf_wrap.grid(row=0,column=0,sticky="w")
        CTkLabel(conf_wrap,text="Confidence:",font=FONTS["small_bold"],text_color=MUTED).grid(row=0,column=0,padx=(0,8))
        self.conf_btns:dict[float,HoverButton]={}
        for idx,(label,val) in enumerate(_CONFIDENCE_CHOICES,start=1):
            btn=HoverButton(
                conf_wrap,
                text=label,
                command=lambda v=val:self._set_confidence(v),
                variant="accent" if abs(val-0.60)<1e-6 else "surface",
                height=32,
                width=94,
                corner_radius=RADIUS_MD,
                font=FONTS["caption_bold"],
            )
            btn.grid(row=0,column=idx,padx=(0,6))
            self.conf_btns[val]=btn

        btn_right=CTkFrame(foot,fg_color="transparent")
        btn_right.grid(row=0,column=2,sticky="e")
        self.submit_btn=HoverButton(
            btn_right,
            text="Submit Answer",
            command=self.submit_current,
            variant="accent",
            height=38,
            width=148,
            font=FONTS["body_semi"],
            state="disabled",
            tooltip_text="Select an option (A-D) first",
        )
        self.submit_btn.grid(row=0,column=0)

        self.next_btn=HoverButton(
            btn_right,
            text="Next Question",
            command=self.next_question,
            variant="accent",
            height=38,
            width=148,
            font=FONTS["body_semi"],
        )

        # 2. Summary Card
        self._summary_card=Card(self._host)
        self._summary_card.grid_columnconfigure(0,weight=1)
        self._sum_body=CTkFrame(self._summary_card,fg_color="transparent")
        self._sum_body.grid(row=0,column=0,padx=32,pady=28)
        CTkLabel(self._sum_body,text=icon("check"),font=icon_font(32),text_color=SUCCESS).pack(pady=(0,6))
        CTkLabel(self._sum_body,text="Session Complete",font=FONTS["h1"],text_color=TEXT).pack()
        self._sum_stats_lbl=CTkLabel(self._sum_body,text="",font=FONTS["body_semi"],text_color=ACCENT,pady=6)
        self._sum_stats_lbl.pack()
        self._sum_improved_lbl=CTkLabel(self._sum_body,text="",font=FONTS["small"],text_color=SUCCESS,wraplength=560)
        self._sum_improved_lbl.pack(pady=(4,2))
        self._sum_weak_lbl=CTkLabel(self._sum_body,text="",font=FONTS["small"],text_color=WARNING,wraplength=560)
        self._sum_weak_lbl.pack(pady=(2,16))

        sum_btns=CTkFrame(self._sum_body,fg_color="transparent")
        sum_btns.pack()
        self.practice_again_btn=HoverButton(
            sum_btns,
            text="Practice again",
            command=self.restart_session,
            variant="accent",
            width=146,
            height=38,
            font=FONTS["body_semi"],
        )
        self.practice_again_btn.grid(row=0,column=0,padx=(0,10))
        self.go_dash_btn=HoverButton(
            sum_btns,
            text="Go to Dashboard",
            command=lambda:self._on_navigate("dashboard"),
            variant="secondary",
            width=154,
            height=38,
            font=FONTS["body_semi"],
        )
        self.go_dash_btn.grid(row=0,column=1)

        # 3. Empty State Card
        self._empty_card=Card(self._host)
        self._empty_card.grid_columnconfigure(0,weight=1)
        self._empty_card.grid_rowconfigure(0,weight=1)
        emp_in=CTkFrame(self._empty_card,fg_color="transparent")
        emp_in.grid(row=0,column=0,padx=28,pady=28)
        CTkLabel(emp_in,text=icon("practice"),font=icon_font(32),text_color=ACCENT).pack(pady=(0,8))
        CTkLabel(emp_in,text="No Practice Questions Ready",font=FONTS["h2"],text_color=TEXT).pack()
        CTkLabel(
            emp_in,
            text="Add a course or load the CS-272 template in Curriculum to start adaptive practice.",
            font=FONTS["small"],
            text_color=MUTED,
            justify="center",
            wraplength=400,
        ).pack(pady=(4,14))
        self.empty_cta_btn=HoverButton(
            emp_in,
            text="Go to Curriculum",
            command=lambda:self._on_navigate("curriculum"),
            variant="accent",
            width=164,
            height=38,
            font=FONTS["body_semi"],
        )
        self.empty_cta_btn.pack()

    def _bind_session_and_keys(self)->None:
        """Subscribe to session events and bind 1-4 / Enter shortcuts on root."""
        sess=self._session()
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._on_context_reset()),
                sess.subscribe("course_changed",lambda _c:self._on_context_reset()),
                sess.subscribe("data_changed",lambda _d:setattr(self,"_filters_dirty",True)),
                sess.subscribe("logout",lambda _p:self.discard()),
            ]
        top=self._app()
        for digit in ("1","2","3","4"):
            bid=top.bind(f"<Key-{digit}>",lambda _e,i=int(digit)-1:self._on_digit_key(i),add="+")
            self._key_binds.append((f"<Key-{digit}>",bid))
        bid_ret=top.bind("<Return>",self._on_enter_key,add="+")
        self._key_binds.append(("<Return>",bid_ret))

    def _hotkey_active(self)->bool:
        """Return True when PracticePage is active and no modal overlay blocks input."""
        app=self._app()
        if getattr(app,"current_page_key","")!="practice":
            return False
        if getattr(app,"active_palette",None) is not None:
            return False
        sm=getattr(app,"sheet_manager",None)
        if sm is not None and sm.has_open_sheet:
            return False
        sess=self._session()
        return bool(sess is not None and sess.current_user is not None)

    def _on_digit_key(self,idx:int)->None:
        """Select option A-D via keys 1-4."""
        if self._hotkey_active() and not self._submitted and self._prompt is not None:
            self.select_option(idx)

    def _on_enter_key(self,_event:Any=None)->None:
        """Submit selected option or advance to next question on Enter."""
        if not self._hotkey_active() or self._prompt is None:
            return
        if self._submitted:
            self.next_question()
        elif self._selected_idx is not None:
            self.submit_current()

    def _set_confidence(self,val:float)->None:
        """Select confidence weight for the upcoming submission."""
        self._confidence_val=val
        for k,btn in self.conf_btns.items():
            btn.set_variant("accent" if abs(k-val)<1e-6 else "surface")

    def set_session_length(self,count:int)->None:
        """Update target session length (5/10/20) and refresh progress label."""
        self._session_len=count
        for k,btn in self.len_btns.items():
            btn.set_variant("accent" if k==count else "ghost")
        self._update_progress_ui()

    def _on_topic_filter_selected(self,choice:str)->None:
        """Filter next questions by selected topic chip/menu entry."""
        self._topic_filter_id=self._topic_name_to_id.get(choice)
        if not self._submitted and self._prompt is not None:
            self._load_next_prompt()

    def select_topic(self,topic_id:int|None)->None:
        """Select a specific topic filter (used by Dashboard 'Practice this')."""
        self._topic_filter_id=topic_id
        for label,tid in self._topic_name_to_id.items():
            if tid==topic_id:
                self._topic_var.set(label)
                break
        if self._answered_count>=self._session_len:
            self.restart_session()
        else:
            self._load_next_prompt()

    def _on_context_reset(self)->None:
        """Reset session state cleanly when user or course changes."""
        self._stop_timer()
        self._answered_count=0
        self._correct_count=0
        self._session_total_secs=0.0
        self._topic_start_mastery.clear()
        self._topic_end_mastery.clear()
        self._selected_idx=None
        self._submitted=False
        self._prompt=None
        self._filters_dirty=True
        self._refresh_course_filters()

    def _refresh_course_filters(self)->None:
        """Populate course badge and topic filter dropdown from Session when dirty."""
        if not self._filters_dirty:
            return
        sess=self._session()
        if sess is None or sess.current_user is None:
            return
        self._filters_dirty=False
        course=sess.current_course()
        if course is None:
            self._course_chip.configure(text="No course")
            self._topic_name_to_id={"All Topics":None}
            self.topic_menu.configure(values=["All Topics"])
            self._topic_var.set("All Topics")
            self._topic_filter_id=None
            return
        self._course_chip.configure(text=str(course["code"]))
        topics=sess.curriculum.list_topics(int(course["id"]))
        self._topic_name_to_id={"All Topics":None}
        values=["All Topics"]
        for t in topics:
            name=str(t["name"])
            self._topic_name_to_id[name]=int(t["id"])
            values.append(name)
        self.topic_menu.configure(values=values)
        if self._topic_filter_id is None:
            self._topic_var.set("All Topics")

    def _on_diff_filter_selected(self,choice:str)->None:
        """Switch difficulty filter (Adaptive/Easy/Medium/Hard) and load a matching prompt."""
        self._diff_filter=choice
        if not self._submitted:
            self._load_next_prompt()

    def _matches_filters(self,prompt:Any)->bool:
        """Return True when prompt satisfies active topic and difficulty filters."""
        if self._topic_filter_id is not None and prompt.topic_id!=self._topic_filter_id:
            return False
        if self._diff_filter!="Adaptive":
            d_label,_fg,_bg=_diff_badge(prompt.difficulty)
            if d_label!=self._diff_filter:
                return False
        return True

    def _show_view(self,which:str)->None:
        """Display quiz card, summary card, or empty state."""
        for frame in (self._quiz_card,self._summary_card,self._empty_card):
            frame.grid_forget()
        if which=="quiz":
            self._quiz_card.grid(row=0,column=0,sticky="nsew")
        elif which=="summary":
            self._summary_card.grid(row=0,column=0,sticky="nsew")
        else:
            self._empty_card.grid(row=0,column=0,sticky="nsew")

    def _update_progress_ui(self)->None:
        """Synchronize question counter and progress bar."""
        shown=min(self._session_len,self._answered_count+(0 if self._submitted else (1 if self._prompt else 0)))
        self._prog_lbl.configure(text=f"Question {shown} / {self._session_len}")
        self._prog_bar.set(min(1.0,self._answered_count/max(1,self._session_len)))

    def _start_timer(self)->None:
        """Start 1-second question elapsed timer."""
        self._stop_timer()
        self._q_start_ts=monotonic()
        self._timer_lbl.configure(text="00:00")
        self._schedule_next_tick()

    def _schedule_next_tick(self)->None:
        """Schedule the next 1-second timer tick aligned to elapsed second boundary."""
        sched=self._scheduler()
        if sched is None:
            return
        elapsed=max(0.0,monotonic()-self._q_start_ts)
        delay_ms=max(100,int((int(elapsed)+1.0-elapsed)*1000.0)+15)
        self._timer_job=sched.schedule(delay_ms,self._tick_timer)

    def _tick_timer(self)->None:
        """Refresh elapsed time display every second."""
        if self._submitted or self._prompt is None:
            self._timer_job=None
            return
        self._timer_lbl.configure(text=_format_secs(monotonic()-self._q_start_ts))
        self._schedule_next_tick()

    def _stop_timer(self)->None:
        """Cancel active question timer."""
        sched=self._scheduler()
        if self._timer_job is not None and sched is not None:
            sched.cancel(self._timer_job)
        self._timer_job=None

    def _pick_prompt_for_filter(self)->Any:
        """Fetch next adaptive question from PracticeService, honoring optional topic filter."""
        sess=self._session()
        if sess is None or sess.current_user is None or sess.current_course_id is None:
            return None
        uid=sess.current_user.id
        cid=sess.current_course_id
        if self._topic_filter_id is None and self._diff_filter=="Adaptive":
            return sess.practice.next_question(uid,cid)
        first=sess.practice.next_question(uid,cid,seed=1)
        if first is None or self._matches_filters(first):
            return first
        for seed in range(2,32):
            cand=sess.practice.next_question(uid,cid,seed=seed)
            if cand is not None and self._matches_filters(cand):
                return cand
        return first

    def _load_next_prompt(self)->None:
        """Load next question into the quiz card or show empty state."""
        sess=self._session()
        if sess is None or sess.current_user is None or sess.current_course_id is None:
            self._show_view("empty")
            return

        prompt=self._pick_prompt_for_filter()
        if prompt is None:
            self._prompt=None
            self._show_view("empty")
            return

        self._prompt=prompt
        self._selected_idx=None
        self._submitted=False

        # Compute plain-language Thompson/BKT rationale from AnalyticsService
        uid=sess.current_user.id
        cid=sess.current_course_id
        topic_row=next((r for r in sess.analytics.mastery_by_topic(uid,cid) if int(r["topic_id"])==prompt.topic_id),None)
        eff=float(topic_row["effective_mastery"]) if topic_row else 0.20
        weight=float(topic_row["weight"]) if topic_row else 1.0
        self._why_text=f"Selected because '{prompt.topic_name}' is unlocked with mastery {eff:.2f} (exam weight {weight:g})."

        d_label,d_fg,d_bg=_diff_badge(prompt.difficulty)
        self._q_topic_lbl.configure(text=prompt.topic_name)
        self._q_diff_lbl.configure(text=d_label,text_color=d_fg,fg_color=d_bg)
        self._why_top_lbl.configure(text=f"Effective mastery {eff:.0%}")
        self._stem_lbl.configure(text=prompt.stem)

        for idx,tile in enumerate(self.option_tiles):
            tile.set_text(prompt.options[idx] if idx<len(prompt.options) else "")
            tile.set_state(selected=False,enabled=True,outcome=None)

        self._result_panel.grid_forget()
        self.next_btn.grid_forget()
        self.submit_btn.grid(row=0,column=0)
        self.submit_btn.configure(state="disabled")
        self._show_view("quiz")
        self._update_progress_ui()
        self._start_timer()
        resync_hover(self)

    def select_option(self,index:int)->None:
        """Select one of options A-D before submission."""
        if self._submitted or self._prompt is None or not 0<=index<4:
            return
        self._selected_idx=index
        for idx,tile in enumerate(self.option_tiles):
            tile.set_state(selected=(idx==index),enabled=True,outcome=None)
        self.submit_btn.configure(state="normal")
        resync_hover(self)

    def submit_current(self)->None:
        """Submit selected answer atomically through PracticeService and animate mastery delta."""
        if self._submitted or self._prompt is None or self._selected_idx is None:
            return
        sess=self._session()
        if sess is None or sess.current_user is None:
            return

        self._stop_timer()
        elapsed_secs=max(0.1,monotonic()-self._q_start_ts)
        self._session_total_secs+=elapsed_secs
        resp_ms=int(round(elapsed_secs*1000.0))

        res=sess.practice.submit_answer(
            user_id=sess.current_user.id,
            question_id=self._prompt.id,
            choice=self._selected_idx,
            confidence=self._confidence_val,
            response_ms=resp_ms,
        )
        self._submitted=True
        self._answered_count+=1
        if res.correct:
            self._correct_count+=1

        t_name=self._prompt.topic_name
        if t_name not in self._topic_start_mastery:
            self._topic_start_mastery[t_name]=res.old_mastery
        self._topic_end_mastery[t_name]=res.new_mastery

        for idx,tile in enumerate(self.option_tiles):
            if idx==res.correct_index:
                outcome="correct"
            elif idx==self._selected_idx and not res.correct:
                outcome="wrong"
            else:
                outcome=None
            tile.set_state(selected=False,enabled=False,outcome=outcome)

        self._res_title_lbl.configure(
            text="Correct!" if res.correct else "Incorrect",
            text_color=SUCCESS if res.correct else DANGER,
        )
        self._result_panel.configure(
            fg_color=SUCCESS_SOFT if res.correct else DANGER_SOFT,
            border_color=SUCCESS if res.correct else DANGER,
        )
        self._res_expl_lbl.configure(text=res.explanation)
        self._res_delta_lbl.configure(
            text=f"Mastery of {t_name}: {res.old_mastery:.2f} -> {res.new_mastery:.2f}"
        )
        d_label,_fg,_bg=_diff_badge(self._prompt.difficulty)
        self._res_why_lbl.configure(text=f"{d_label} question  •  Why this question? {self._why_text}")
        self._result_panel.grid(row=3,column=0,sticky="ew",padx=24,pady=(6,4))

        ticker=self._ticker()
        if ticker is not None:
            self._bar_tween=ticker.start(
                res.old_mastery,
                res.new_mastery,
                220,
                on_step=lambda v:self._res_mastery_bar.set(max(0.0,min(1.0,v))),
                replace_handle=self._bar_tween,
            )
        else:
            self._res_mastery_bar.set(max(0.0,min(1.0,res.new_mastery)))

        self.submit_btn.grid_forget()
        self.next_btn.configure(
            text="Finish Session" if self._answered_count>=self._session_len else "Next Question"
        )
        self.next_btn.grid(row=0,column=0)
        self._update_progress_ui()
        sess.notify_data_changed()
        resync_hover(self)

    def next_question(self)->None:
        """Advance to next question or show end-of-session summary."""
        if self._answered_count>=self._session_len:
            self._show_summary()
        else:
            self._load_next_prompt()

    def _show_summary(self)->None:
        """Render end-of-session accuracy, time, improved topics, and weak topics."""
        acc=(self._correct_count/max(1,self._answered_count))*100.0
        self._sum_stats_lbl.configure(
            text=f"Accuracy: {self._correct_count}/{self._answered_count} ({acc:.0f}%)   •   Time: {_format_secs(self._session_total_secs)}"
        )
        improved=[
            f"{name} ({self._topic_start_mastery[name]:.2f} -> {end_v:.2f})"
            for name,end_v in self._topic_end_mastery.items()
            if end_v>self._topic_start_mastery.get(name,end_v)+1e-4
        ]
        weak=[
            f"{name} ({end_v:.2f})"
            for name,end_v in self._topic_end_mastery.items()
            if end_v<0.60
        ]
        self._sum_improved_lbl.configure(
            text="Topics improved: "+(", ".join(improved) if improved else "Keep practicing to raise mastery")
        )
        self._sum_weak_lbl.configure(
            text="Topics still weak: "+(", ".join(weak) if weak else "None in this session")
        )
        self._prompt=None
        self._selected_idx=None
        self._submitted=False
        self._show_view("summary")
        resync_hover(self)

    def restart_session(self)->None:
        """Start a fresh practice session."""
        self._on_context_reset()
        self._load_next_prompt()

    def is_dirty(self)->bool:
        """Protect unsubmitted selections or active in-progress quiz sessions."""
        if self._prompt is not None and not self._submitted and self._selected_idx is not None:
            return True
        return 0<self._answered_count<self._session_len

    def discard(self)->None:
        """Abandon active practice session when user confirms discard."""
        self._stop_timer()
        self._answered_count=0
        self._correct_count=0
        self._session_total_secs=0.0
        self._selected_idx=None
        self._submitted=False
        self._prompt=None

    def on_show(self)->None:
        """Load filters and active question when PracticePage becomes visible."""
        self._refresh_course_filters()
        if self._prompt is None and self._answered_count==0:
            self._load_next_prompt()
        elif self._prompt is not None and not self._submitted and self._timer_job is None:
            self._timer_lbl.configure(text=_format_secs(monotonic()-self._q_start_ts))
            self._schedule_next_tick()

    def on_hide(self)->None:
        """Cancel question timer when leaving PracticePage."""
        self._stop_timer()

    def dispose(self)->None:
        """Unsubscribe session observers, unbind root hotkeys, and cancel timers."""
        self._stop_timer()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        top=self._app()
        if top is not None:
            for seq,bid in self._key_binds:
                try:
                    top.unbind(seq,bid)
                except TclError:
                    pass
        self._key_binds.clear()
