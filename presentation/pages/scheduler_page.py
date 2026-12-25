"""Smart Scheduler page driving CSP study plan generation, agenda checklist, and CSV export."""

from collections.abc import Callable
from csv import writer as csv_writer
from customtkinter import CTkCheckBox,CTkEntry,CTkFrame,CTkLabel,CTkProgressBar,CTkScrollableFrame,CTkSlider,DoubleVar,StringVar
from datetime import date,datetime,timezone
from presentation.clock import format_date,format_short_date
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dialog import ConfirmSheet
from presentation.components.interaction import bind_click,resync_hover
from presentation.components.scroll_frame import CanvasScrollFrame
from presentation.pages.base_page import BasePage
from presentation.theme import ACCENT,ACCENT2,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_SOFT,BG,BORDER,BORDER_STRONG,DANGER,FONTS,GOLD,HOVER,icon,icon_font,MUTED,PRESSED,RADIUS_LG,RADIUS_MD,RADIUS_PILL,RAISED,SUCCESS,SURFACE,TEXT,WARNING,WARNING_SOFT
from re import match as re_match
from tkinter import TclError
from tkinter.filedialog import asksaveasfilename
from typing import Any

_SLOT_COLORS=(ACCENT,ACCENT2,GOLD,SUCCESS)

class SchedulerPage(BasePage):
    """CSP weekly study planner with day strip, slot explanations, checkboxes, and CSV export."""

    def __init__(self,master:Any,on_navigate:Callable[[str],None])->None:
        """Create the Smart Scheduler page."""
        super().__init__(master,page_key="scheduler")
        self._on_navigate=on_navigate

        self._items:list[dict[str,Any]]=[]
        self._by_day:dict[str,list[dict[str,Any]]]={}
        self._days:list[str]=[]
        self._selected_day:str|None=None
        self._selected_slot_id:int|None=None
        self._explanations_by_topic:dict[int,str]={}
        self._relaxed_msg=""
        self._day_btns:dict[str,HoverButton]={}
        self._dirty_data=True
        self._unsubs:list[Callable[[],None]]=[]

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(2,weight=1)

        self._build_controls()
        self._build_relaxed_banner()
        self._build_agenda_host()

        sess=self._session()
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._mark_stale()),
                sess.subscribe("course_changed",lambda _c:self._mark_stale()),
                sess.subscribe("data_changed",lambda _d:self._mark_stale()),
            ]

    def _app(self)->Any:
        return self.winfo_toplevel()

    def _session(self)->Any:
        return getattr(self._app(),"session",None)

    def _sheets(self)->Any:
        return getattr(self._app(),"sheet_manager",None)

    def _toast(self,msg:str,kind:str="info")->None:
        toast=getattr(self._app(),"toast",None)
        if toast is not None:
            toast.show(msg,kind=kind)

    def _build_controls(self)->None:
        """Build top control bar with exam date, daily minutes slider, Generate, and Export CSV."""
        bar=Card(self)
        bar.grid(row=0,column=0,sticky="ew",padx=22,pady=(16,10))
        bar.grid_columnconfigure(2,weight=1)

        date_wrap=CTkFrame(bar,fg_color="transparent")
        date_wrap.grid(row=0,column=0,padx=(16,14),pady=12)
        CTkLabel(date_wrap,text="Exam Date",font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(row=0,column=0,sticky="w")
        self._exam_var=StringVar(value="")
        self.exam_entry=CTkEntry(
            date_wrap,
            textvariable=self._exam_var,
            placeholder_text="YYYY-MM-DD",
            width=126,
            height=32,
            fg_color=RAISED,
            border_color=BORDER,
            text_color=TEXT,
            font=FONTS["small"],
        )
        self.exam_entry.grid(row=1,column=0,pady=(3,0))

        slider_wrap=CTkFrame(bar,fg_color="transparent")
        slider_wrap.grid(row=0,column=1,padx=(0,14),pady=12)
        self._mins_var=DoubleVar(value=120.0)
        head_s=CTkFrame(slider_wrap,fg_color="transparent")
        head_s.grid(row=0,column=0,sticky="ew")
        head_s.grid_columnconfigure(0,weight=1)
        CTkLabel(head_s,text="Daily Budget",font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(row=0,column=0,sticky="w")
        self._mins_lbl=CTkLabel(head_s,text="120 min/day",font=FONTS["caption_bold"],text_color=ACCENT,anchor="e")
        self._mins_lbl.grid(row=0,column=1,sticky="e",padx=(10,0))
        self.minutes_slider=CTkSlider(
            slider_wrap,
            from_=30,
            to=480,
            number_of_steps=30,
            variable=self._mins_var,
            command=self._on_minutes_changed,
            width=210,
            progress_color=ACCENT,
            button_color=ACCENT,
            fg_color=RAISED,
        )
        self.minutes_slider.grid(row=1,column=0,pady=(6,0))

        prog_wrap=CTkFrame(bar,fg_color="transparent")
        prog_wrap.grid(row=0,column=2,sticky="ew",padx=(0,14),pady=12)
        prog_wrap.grid_columnconfigure(0,weight=1)
        self._prog_lbl=CTkLabel(prog_wrap,text="0 / 0 slots completed",font=FONTS["caption_bold"],text_color=MUTED,anchor="w")
        self._prog_lbl.grid(row=0,column=0,sticky="w")
        self._prog_bar=CTkProgressBar(prog_wrap,height=8,corner_radius=4,fg_color=RAISED,progress_color=SUCCESS)
        self._prog_bar.set(0.0)
        self._prog_bar.grid(row=1,column=0,sticky="ew",pady=(6,0))

        btns=CTkFrame(bar,fg_color="transparent")
        btns.grid(row=0,column=3,padx=(0,16),pady=12)
        self.generate_btn=HoverButton(
            btns,
            text="Generate Plan",
            command=self.request_generate,
            variant="accent",
            width=128,
            height=34,
            font=FONTS["small_bold"],
        )
        self.generate_btn.grid(row=0,column=0,padx=(0,8))
        self.export_btn=HoverButton(
            btns,
            text="Export CSV",
            command=self.export_csv,
            variant="secondary",
            width=102,
            height=34,
            font=FONTS["small_bold"],
        )
        self.export_btn.grid(row=0,column=1)

    def _build_relaxed_banner(self)->None:
        """Build warning banner displayed when CSP solver relaxed constraints."""
        self._relaxed_banner=CTkFrame(
            self,
            fg_color=WARNING_SOFT,
            border_color=WARNING,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        self._relaxed_banner.grid_columnconfigure(1,weight=1)
        CTkLabel(self._relaxed_banner,text=icon("bolt"),font=icon_font(15),text_color=WARNING).grid(
            row=0,column=0,padx=(12,8),pady=8
        )
        self._relaxed_lbl=CTkLabel(
            self._relaxed_banner,
            text="",
            font=FONTS["small_bold"],
            text_color=WARNING,
            anchor="w",
            justify="left",
        )
        self._relaxed_lbl.grid(row=0,column=1,sticky="ew",padx=(0,12),pady=8)

    def _build_agenda_host(self)->None:
        """Build horizontal day strip, slot card list, explanation panel, and empty state."""
        self._agenda_host=CTkFrame(self,fg_color="transparent")
        self._agenda_host.grid_columnconfigure(0,weight=3)
        self._agenda_host.grid_columnconfigure(1,weight=2)
        self._agenda_host.grid_rowconfigure(1,weight=1)

        strip_card=Card(self._agenda_host)
        strip_card.grid(row=0,column=0,columnspan=2,sticky="ew",padx=22,pady=(0,10))
        strip_card.grid_columnconfigure(0,weight=1)
        self._day_strip=CTkScrollableFrame(strip_card,orientation="horizontal",height=48,fg_color="transparent",corner_radius=0)
        self._day_strip.grid(row=0,column=0,sticky="ew",padx=10,pady=6)

        slots_card=Card(self._agenda_host)
        slots_card.grid(row=1,column=0,sticky="nsew",padx=(22,8),pady=(0,18))
        slots_card.grid_columnconfigure(0,weight=1)
        slots_card.grid_rowconfigure(1,weight=1)
        self._day_title_lbl=CTkLabel(slots_card,text="Day Agenda",font=FONTS["subheading"],text_color=TEXT,anchor="w")
        self._day_title_lbl.grid(row=0,column=0,sticky="w",padx=16,pady=(12,6))
        self._slots_scroll_frame=CanvasScrollFrame(slots_card,bg_token=SURFACE,fill_viewport=True)
        self._slots_scroll_frame.grid(row=1,column=0,sticky="nsew",padx=12,pady=(0,12))
        self._slots_scroll=self._slots_scroll_frame.content
        self._slots_scroll.grid_columnconfigure(0,weight=1)

        expl_card=Card(self._agenda_host)
        expl_card.grid(row=1,column=1,sticky="nsew",padx=(8,22),pady=(0,18))
        expl_card.grid_columnconfigure(0,weight=1)
        CTkLabel(expl_card,text="Why Scheduled Here",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=18,pady=(14,6)
        )
        self._expl_topic_lbl=CTkLabel(expl_card,text="Select a study slot",font=FONTS["body_semi"],text_color=ACCENT,anchor="w")
        self._expl_topic_lbl.grid(row=1,column=0,sticky="w",padx=18,pady=(0,6))
        self._expl_body_lbl=CTkLabel(
            expl_card,
            text="Click any slot card on the left to inspect its CSP prerequisite and mastery rationale.",
            font=FONTS["body"],
            text_color=MUTED,
            anchor="nw",
            justify="left",
            wraplength=320,
        )
        self._expl_body_lbl.grid(row=2,column=0,sticky="new",padx=18,pady=(0,18))

        self._empty_card=Card(self)
        self._empty_card.grid_columnconfigure(0,weight=1)
        self._empty_card.grid_rowconfigure(0,weight=1)
        emp_in=CTkFrame(self._empty_card,fg_color="transparent")
        emp_in.grid(row=0,column=0,padx=28,pady=28)
        CTkLabel(emp_in,text=icon("scheduler"),font=icon_font(34),text_color=ACCENT).pack(pady=(0,8))
        self._empty_title=CTkLabel(emp_in,text="No Study Plan Yet",font=FONTS["h1"],text_color=TEXT)
        self._empty_title.pack()
        self._empty_desc=CTkLabel(
            emp_in,
            text="Generate a conflict-free CSP study schedule tailored to your exam date and mastery gaps.",
            font=FONTS["body"],
            text_color=MUTED,
            justify="center",
            wraplength=440,
        )
        self._empty_desc.pack(pady=(6,16))
        self.empty_cta_btn=HoverButton(
            emp_in,
            text="Generate Plan",
            command=self.request_generate,
            variant="accent",
            width=164,
            height=38,
            font=FONTS["body_semi"],
        )
        self.empty_cta_btn.pack()

    def _on_minutes_changed(self,value:float)->None:
        """Update displayed daily budget label snapped to 15-minute steps."""
        snapped=max(30,min(480,int(round(float(value)/15.0)*15)))
        self._mins_var.set(float(snapped))
        self._mins_lbl.configure(text=f"{snapped} min/day")

    def _mark_stale(self)->None:
        """Mark schedule stale and reload immediately if visible."""
        self._dirty_data=True
        try:
            if self.winfo_exists() and self.winfo_ismapped():
                self.refresh()
        except TclError:
            pass

    def _parse_days_until_exam(self)->int|None:
        """Validate YYYY-MM-DD exam date entry and return days remaining or None on error."""
        raw=self._exam_var.get().strip()
        if not raw:
            return 14
        if not re_match(r"^\d{4}-\d{2}-\d{2}$",raw):
            self._toast("Exam date must use YYYY-MM-DD format.","error")
            return None
        try:
            target=date.fromisoformat(raw)
        except ValueError:
            self._toast("Invalid calendar exam date.","error")
            return None
        today=datetime.now(timezone.utc).date()
        return max(0,(target-today).days)

    def request_generate(self)->None:
        """Confirm overwrite when pending slots already exist, else generate immediately."""
        sess=self._session()
        if sess is None or sess.current_user is None or sess.current_course_id is None:
            self._on_navigate("curriculum")
            return
        if self._items and self._sheets() is not None:
            ConfirmSheet(
                self._sheets(),
                title="Regenerate study plan?",
                message="Replace existing pending schedule items with a fresh CSP plan?",
                ok_text="Regenerate",
                cancel_text="Cancel",
                danger=False,
                on_ok=self.generate_plan,
            )
            return
        self.generate_plan()

    def generate_plan(self,daily_minutes:int|None=None)->Any:
        """Run PlannerService.build_plan and refresh agenda and relaxed banner."""
        sess=self._session()
        if sess is None or sess.current_user is None or sess.current_course_id is None:
            return None
        days_until=self._parse_days_until_exam()
        if days_until is None:
            return None
        mins=int(daily_minutes if daily_minutes is not None else round(self._mins_var.get()))
        self._mins_var.set(float(mins))
        self._mins_lbl.configure(text=f"{mins} min/day")

        plan=sess.planner.build_plan(
            sess.current_user.id,
            sess.current_course_id,
            daily_minutes=mins,
            days_until_exam=days_until,
        )
        self._explanations_by_topic={
            int(slot.topic_id):str(expl)
            for slot,expl in zip(plan.slots,plan.explanations)
        }
        if plan.relaxed:
            extra=f" {len(plan.unscheduled)} topic(s) unscheduled." if plan.unscheduled else ""
            self._relaxed_msg=f"Plan relaxed to fit {mins} min/day capacity.{extra}"
        else:
            self._relaxed_msg=""
        self._selected_day=None
        self._selected_slot_id=None
        sess.notify_data_changed()
        self.refresh()
        self._toast("Generated CSP study schedule.","warning" if plan.relaxed else "success")
        return plan

    def _toggle_slot_done(self,item_id:int)->None:
        """Mark scheduled item done via PlannerService and refresh progress."""
        sess=self._session()
        if sess is None:
            return
        if sess.planner.mark_done(item_id):
            sess.notify_data_changed()
            self.refresh()

    def _select_day(self,day_key:str)->None:
        """Display slots belonging to day_key."""
        self._selected_day=day_key
        for key,btn in self._day_btns.items():
            btn.set_variant("accent" if key==day_key else "surface")
        self._render_day_slots()

    def _select_slot(self,item:dict[str,Any])->None:
        """Show plain-language scheduling rationale for the clicked slot."""
        tid=int(item["topic_id"])
        self._selected_slot_id=int(item["id"])
        self._expl_topic_lbl.configure(text=f"{item['topic_name']} ({int(item['minutes'])} min)")
        rationale=self._explanations_by_topic.get(tid)
        if not rationale:
            rationale=f"Scheduled on {format_date(item['plan_date'])} for {int(item['minutes'])} min based on mastery gap and prerequisite ordering."
        self._expl_body_lbl.configure(text=rationale)

    def _render_day_slots(self)->None:
        """Render slot cards for the currently selected day."""
        for child in self._slots_scroll.winfo_children():
            child.destroy()
        if self._selected_day is None or self._selected_day not in self._by_day:
            self._day_title_lbl.configure(text="Day Agenda")
            return

        day_items=self._by_day[self._selected_day]
        total_m=sum(int(it["minutes"]) for it in day_items)
        self._day_title_lbl.configure(text=f"{format_date(self._selected_day)}  •  {total_m} min total")

        for idx,it in enumerate(day_items):
            item_id=int(it["id"])
            is_done=(str(it["status"])=="done")
            accent=_SLOT_COLORS[idx%len(_SLOT_COLORS)]
            card=CTkFrame(
                self._slots_scroll,
                fg_color=RAISED,
                border_color=ACCENT if item_id==self._selected_slot_id else BORDER,
                border_width=2 if item_id==self._selected_slot_id else 1,
                corner_radius=RADIUS_MD,
            )
            card.grid(row=idx,column=0,sticky="ew",pady=(0,8))
            card.grid_columnconfigure(1,weight=1)

            CTkFrame(card,width=5,height=44,fg_color=SUCCESS if is_done else accent,corner_radius=3).grid(
                row=0,column=0,padx=(8,10),pady=8
            )
            info=CTkFrame(card,fg_color="transparent")
            info.grid(row=0,column=1,sticky="ew",pady=8)
            CTkLabel(info,text=str(it["topic_name"]),font=FONTS["body_semi"],text_color=TEXT,anchor="w").pack(anchor="w")
            CTkLabel(
                info,
                text=f"{int(it['minutes'])} minutes  •  {'Completed' if is_done else 'Pending'}",
                font=FONTS["caption"],
                text_color=SUCCESS if is_done else MUTED,
                anchor="w",
            ).pack(anchor="w")

            cb=CTkCheckBox(
                card,
                text="Done",
                command=lambda iid=item_id:self._toggle_slot_done(iid),
                fg_color=SUCCESS,
                border_color=BORDER_STRONG,
                font=FONTS["caption_bold"],
                width=72,
            )
            if is_done:
                cb.select()
                cb.configure(state="disabled")
            cb.grid(row=0,column=2,padx=(8,12))

            bind_click(
                info,
                command=lambda row_data=it:self._select_slot(row_data),
                on_hover=lambda h,c=card:c.configure(fg_color=HOVER if h else RAISED),
                on_press=lambda p,c=card:c.configure(fg_color=PRESSED if p else HOVER),
                cursor="hand2",
                tooltip_text="Inspect why scheduled here",
            )
        resync_hover(self)

    def export_csv(self)->bool:
        """Export current persisted study plan to CSV via file dialog."""
        if not self._items:
            self._toast("Generate a plan before exporting CSV.","warning")
            return False
        path=asksaveasfilename(
            title="Export Study Plan CSV",
            defaultextension=".csv",
            filetypes=[("CSV files","*.csv")],
            initialfile="studypilot_plan.csv",
        )
        if not path:
            return False
        with open(path,"w",newline="",encoding="utf-8") as handle:
            w=csv_writer(handle)
            w.writerow(["plan_date","topic","minutes","status","explanation"])
            for it in self._items:
                tid=int(it["topic_id"])
                w.writerow([
                    it["plan_date"],
                    it["topic_name"],
                    it["minutes"],
                    it["status"],
                    self._explanations_by_topic.get(tid,""),
                ])
        self._toast("Exported study plan CSV.","success")
        return True

    def refresh(self)->None:
        """Load course exam date and persisted schedule_items from Session."""
        self._dirty_data=False
        sess=self._session()
        user=sess.current_user if sess is not None else None
        course=sess.current_course() if sess is not None else None

        if user is None or course is None:
            self._relaxed_banner.grid_forget()
            self._agenda_host.grid_forget()
            self._empty_title.configure(text="No Course Selected")
            self._empty_desc.configure(text="Create a course or load the CS-272 template in Curriculum first.")
            self.empty_cta_btn.configure(text="Go to Curriculum",command=lambda:self._on_navigate("curriculum"))
            self._empty_card.grid(row=2,column=0,sticky="nsew",padx=22,pady=(0,18))
            self.export_btn.configure(state="disabled")
            return

        if not self._exam_var.get().strip():
            self._exam_var.set(str(course.get("exam_date") or ""))

        self._items=sess.planner.list_schedule(user.id,course_id=int(course["id"]))
        done_cnt=sum(1 for it in self._items if str(it["status"])=="done")
        total_cnt=len(self._items)
        self._prog_lbl.configure(text=f"{done_cnt} / {total_cnt} slots completed")
        self._prog_bar.set(done_cnt/max(1,total_cnt) if total_cnt>0 else 0.0)
        self.export_btn.configure(state="normal" if self._items else "disabled")

        if self._relaxed_msg:
            self._relaxed_lbl.configure(text=self._relaxed_msg)
            self._relaxed_banner.grid(row=1,column=0,sticky="ew",padx=22,pady=(0,10))
        else:
            self._relaxed_banner.grid_forget()

        if not self._items:
            self._agenda_host.grid_forget()
            self._empty_title.configure(text="No Study Plan Yet")
            self._empty_desc.configure(text="Click Generate Plan to compute a conflict-free CSP schedule.")
            self.empty_cta_btn.configure(text="Generate Plan",command=self.request_generate)
            self._empty_card.grid(row=2,column=0,sticky="nsew",padx=22,pady=(0,18))
            return

        self._empty_card.grid_forget()
        self._agenda_host.grid(row=2,column=0,sticky="nsew")

        self._by_day={}
        for it in self._items:
            d_key=str(it["plan_date"])[:10]
            self._by_day.setdefault(d_key,[]).append(it)
        self._days=sorted(self._by_day.keys())

        for child in self._day_strip.winfo_children():
            child.destroy()
        self._day_btns.clear()
        if self._selected_day not in self._by_day:
            self._selected_day=self._days[0]

        for idx,d_key in enumerate(self._days):
            day_mins=sum(int(x["minutes"]) for x in self._by_day[d_key])
            btn=HoverButton(
                self._day_strip,
                text=f"Day {idx+1} ({format_short_date(d_key)}) • {day_mins}m",
                command=lambda dk=d_key:self._select_day(dk),
                variant="accent" if d_key==self._selected_day else "surface",
                height=34,
                width=148,
                font=FONTS["caption_bold"],
            )
            btn.grid(row=0,column=idx,padx=(0,6),pady=4)
            self._day_btns[d_key]=btn

        self._render_day_slots()
        if self._selected_slot_id is None and self._selected_day in self._by_day:
            self._select_slot(self._by_day[self._selected_day][0])

    def on_show(self)->None:
        """Refresh agenda when SchedulerPage becomes visible."""
        if self._dirty_data:
            self.refresh()

    def dispose(self)->None:
        """Unsubscribe session observers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._slots_scroll_frame.dispose()
