"""Live Dashboard page with KPI cards, Readiness ring, Matplotlib charts, heatmap, and weakest topics."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from datetime import datetime,timedelta,timezone
from matplotlib.figure import Figure
from presentation.clock import format_short_date
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dash_charts import ThemedChartCard
from presentation.components.interaction import bind_click,resync_hover
from presentation.pages.base_page import BasePage
from presentation.theme import ACCENT,ACCENT2,ACCENT2_TEXT,ACCENT_GLOW,BG,BORDER,BORDER_STRONG,FONTS,GOLD,HEATMAP_EMPTY,HEATMAP_L1,HEATMAP_L2,HEATMAP_L3,HEATMAP_L4,HOVER,icon,icon_font,MUTED,pick,PRESSED,RADIUS_LG,RADIUS_MD,RAISED,register_theme_listener,resolve_mode,SUCCESS,SURFACE,TEXT,unregister_theme_listener,WARNING
from tkinter import Canvas,TclError
from typing import Any

class DashboardPage(BasePage):
    """Real-time analytics dashboard backed by AnalyticsService and Session events."""

    def __init__(self,master:Any,on_navigate:Callable[[str],None])->None:
        """Create the Aurora Study Dashboard page."""
        super().__init__(master,page_key="dashboard")
        self._on_navigate=on_navigate

        self._readiness_pct=0.0
        self._streak=0
        self._answers_total=0
        self._weakest_tid:int|None=None
        self._mastery_rows:list[dict[str,Any]]=[]
        self._accuracy_rows:list[dict[str,Any]]=[]
        self._weak_rows:list[dict[str,Any]]=[]

        self._ring_last_key:tuple[str,float]|None=None
        self._heat_last_key:tuple[int,str,int,int]|None=None
        self._heat_size=0
        self._heat_resize_job:str|None=None
        self._dirty_data=True
        self._unsubs:list[Callable[[],None]]=[]

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._dash_host=CTkFrame(self,fg_color="transparent")
        self._dash_host.grid_columnconfigure(0,weight=1)
        self._dash_host.grid_rowconfigure(1,weight=1)
        self._dash_host.grid_rowconfigure(2,weight=1)

        self._build_kpi_row()
        self._build_charts_row()
        self._build_bottom_row()
        self._build_empty_state()

        sess=self._session()
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._mark_stale()),
                sess.subscribe("course_changed",lambda _c:self._mark_stale()),
                sess.subscribe("data_changed",lambda _d:self._mark_stale()),
            ]
        register_theme_listener(self._on_theme_changed)
        self.refresh()

    def _app(self)->Any:
        return self.winfo_toplevel()

    def _session(self)->Any:
        return getattr(self._app(),"session",None)

    def _app_state(self)->Any:
        return getattr(self._app(),"app_state",None)

    def _scheduler(self)->Any:
        return getattr(self._app(),"_scheduler",None)

    def _build_kpi_row(self)->None:
        """Build 4 clickable KPI cards at the top of Dashboard."""
        row=CTkFrame(self._dash_host,fg_color="transparent")
        row.grid(row=0,column=0,sticky="ew",padx=22,pady=(14,10))
        for col in range(4):
            row.grid_columnconfigure(col,weight=1,uniform="dkpi")

        def _make_kpi(col:int,title:str,glyph:str,accent:Any,cmd:Callable[[],None],tip:str)->tuple[Card,CTkLabel]:
            c=Card(row)
            c.grid(row=0,column=col,sticky="nsew",padx=(0 if col==0 else 6,0 if col==3 else 6))
            c.grid_columnconfigure(0,weight=1)
            CTkLabel(c,text=title,font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(
                row=0,column=0,sticky="w",padx=16,pady=(12,2)
            )
            CTkLabel(c,text=icon(glyph),font=icon_font(15),text_color=accent).grid(
                row=0,column=1,sticky="e",padx=16,pady=(12,2)
            )
            val_lbl=CTkLabel(c,text="-",font=FONTS["h1"],text_color=TEXT,anchor="w")
            val_lbl.grid(row=1,column=0,columnspan=2,sticky="w",padx=16,pady=(0,12))
            bind_click(
                c,
                command=cmd,
                on_hover=lambda h,card=c:card.configure(fg_color=HOVER if h else SURFACE,border_color=BORDER_STRONG if h else BORDER),
                on_press=lambda p,card=c:card.configure(fg_color=PRESSED if p else HOVER),
                cursor="hand2",
                tooltip_text=tip,
            )
            return c,val_lbl

        self.kpi_readiness_card,self._kpi_readiness_val=_make_kpi(
            0,"Readiness","analytics",ACCENT,lambda:self._on_navigate("analytics"),"Open Performance Analytics"
        )
        self.kpi_streak_card,self._kpi_streak_val=_make_kpi(
            1,"Study Streak","flame",GOLD,lambda:self._on_navigate("practice"),"Practice to extend streak"
        )
        self.kpi_answers_card,self._kpi_answers_val=_make_kpi(
            2,"Questions Answered","practice",ACCENT2_TEXT,lambda:self._on_navigate("practice"),"Start a practice quiz"
        )
        self.kpi_weak_card,self._kpi_weak_val=_make_kpi(
            3,"Weakest Topic","target",WARNING,self._practice_weakest,"Practice weakest topic"
        )

    def _build_charts_row(self)->None:
        """Build Readiness ring + Mastery Bar Chart + Accuracy Line Chart."""
        mid=CTkFrame(self._dash_host,fg_color="transparent")
        mid.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,10))
        mid.grid_columnconfigure(0,weight=2,uniform="dmid")
        mid.grid_columnconfigure(1,weight=3,uniform="dmid")
        mid.grid_columnconfigure(2,weight=3,uniform="dmid")
        mid.grid_rowconfigure(0,weight=1)

        ring_card=Card(mid)
        ring_card.grid(row=0,column=0,sticky="nsew",padx=(0,6))
        ring_card.grid_columnconfigure(0,weight=1)
        ring_card.grid_rowconfigure(1,weight=1)
        CTkLabel(ring_card,text="Readiness Ring",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(12,2)
        )
        self._ring_canvas=Canvas(ring_card,width=150,height=150,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._ring_canvas.grid(row=1,column=0,pady=4)
        self._ring_sub=CTkLabel(ring_card,text="Weighted mastery",font=FONTS["caption"],text_color=MUTED)
        self._ring_sub.grid(row=2,column=0,pady=(0,12))

        self.mastery_chart=ThemedChartCard(
            mid,
            title="Mastery by Topic",
            subtitle="Effective mastery across topics",
            draw_fn=self._draw_mastery_chart,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
        )
        self.mastery_chart.grid(row=0,column=1,sticky="nsew",padx=6)

        self.accuracy_chart=ThemedChartCard(
            mid,
            title="Accuracy Over Time",
            subtitle="Daily quiz accuracy",
            draw_fn=self._draw_accuracy_chart,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
        )
        self.accuracy_chart.grid(row=0,column=2,sticky="nsew",padx=(6,0))

    def _build_bottom_row(self)->None:
        """Build 14-day Topic Mastery Heatmap and Weakest Topics action list."""
        bot=CTkFrame(self._dash_host,fg_color="transparent")
        bot.grid(row=2,column=0,sticky="nsew",padx=22,pady=(0,16))
        bot.grid_columnconfigure(0,weight=3,uniform="dbot")
        bot.grid_columnconfigure(1,weight=2,uniform="dbot")
        bot.grid_rowconfigure(0,weight=1)

        heat_card=Card(bot)
        heat_card.grid(row=0,column=0,sticky="nsew",padx=(0,6))
        heat_card.grid_columnconfigure(0,weight=1)
        heat_card.grid_rowconfigure(1,weight=1)
        CTkLabel(heat_card,text="14-Day Topic Mastery Heatmap",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(12,4)
        )
        self._heat_canvas=Canvas(heat_card,height=150,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._heat_canvas.grid(row=1,column=0,sticky="nsew",padx=16,pady=(2,12))
        self._heat_canvas.bind("<Configure>",self._on_heat_resize,add="+")

        weak_card=Card(bot)
        weak_card.grid(row=0,column=1,sticky="nsew",padx=(6,0))
        weak_card.grid_columnconfigure(0,weight=1)
        CTkLabel(weak_card,text="Weakest Topics",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(12,6)
        )
        self._weak_list=CTkFrame(weak_card,fg_color="transparent")
        self._weak_list.grid(row=1,column=0,sticky="nsew",padx=16,pady=(0,12))
        self._weak_list.grid_columnconfigure(0,weight=1)

    def _build_empty_state(self)->None:
        """Build friendly empty state shown before any quiz attempts exist."""
        self._empty_card=Card(self)
        self._empty_card.grid_columnconfigure(0,weight=1)
        self._empty_card.grid_rowconfigure(0,weight=1)
        inner=CTkFrame(self._empty_card,fg_color="transparent")
        inner.grid(row=0,column=0,padx=28,pady=28)
        CTkLabel(inner,text=icon("dashboard"),font=icon_font(34),text_color=ACCENT).pack(pady=(0,8))
        CTkLabel(inner,text="No Practice Data Yet",font=FONTS["h1"],text_color=TEXT).pack()
        CTkLabel(
            inner,
            text="Complete your first adaptive quiz or load the 14-day CS-272 demo history to populate live charts.",
            font=FONTS["body"],
            text_color=MUTED,
            justify="center",
            wraplength=440,
        ).pack(pady=(6,18))
        btns=CTkFrame(inner,fg_color="transparent")
        btns.pack()
        self.empty_quiz_btn=HoverButton(
            btns,
            text="Take your first quiz",
            command=lambda:self._on_navigate("practice"),
            variant="accent",
            width=172,
            height=38,
            font=FONTS["body_semi"],
        )
        self.empty_quiz_btn.grid(row=0,column=0,padx=(0,10))
        self.empty_demo_btn=HoverButton(
            btns,
            text="Load demo data",
            command=self._load_demo_data,
            variant="secondary",
            width=156,
            height=38,
            font=FONTS["body_semi"],
        )
        self.empty_demo_btn.grid(row=0,column=1)

    def _load_demo_data(self)->None:
        """Sign in as demo student to populate 14 days of CS-272 history."""
        sess=self._session()
        if sess is not None:
            sess.login_demo()

    def _practice_weakest(self)->None:
        """Jump to Practice with the weakest topic pre-selected."""
        self._practice_topic(self._weakest_tid)

    def _practice_topic(self,topic_id:int|None)->None:
        """Navigate to Practice and filter to topic_id."""
        self._on_navigate("practice")
        router=getattr(self._app(),"router",None)
        if router is not None:
            page=router.get_page("practice")
            if page is not None and hasattr(page,"select_topic"):
                page.select_topic(topic_id)

    def _mark_stale(self)->None:
        """Flag dashboard stale and refresh immediately if visible."""
        self._dirty_data=True
        try:
            if self.winfo_exists() and self.winfo_ismapped():
                self.refresh()
        except TclError:
            pass

    def _draw_readiness_ring(self)->None:
        """Render cached theme-aware Readiness Ring gauge."""
        try:
            if not self._ring_canvas.winfo_exists():
                return
            mode=resolve_mode()
            key=(mode,round(self._readiness_pct,1))
            if key==self._ring_last_key:
                return
            self._ring_last_key=key
            cv=self._ring_canvas
            cv.configure(bg=pick(SURFACE,mode))
            cv.delete("all")
            pad=14
            size=150
            cv.create_oval(pad,pad,size-pad,size-pad,outline=pick(BORDER,mode),width=13)
            cv.create_oval(pad+1,pad+1,size-pad-1,size-pad-1,outline=pick(RAISED,mode),width=9)
            if self._readiness_pct>0:
                extent=-360.0*(min(100.0,self._readiness_pct)/100.0)
                cv.create_arc(pad,pad,size-pad,size-pad,start=90,extent=extent,style="arc",outline=pick(ACCENT_GLOW,mode),width=11)
            cv.create_text(size//2,size//2-8,text=f"{int(round(self._readiness_pct))}%",fill=pick(TEXT,mode),font=("Segoe UI",24,"bold"))
            cv.create_text(size//2,size//2+18,text="Readiness",fill=pick(MUTED,mode),font=("Segoe UI",9,"normal"))
        except TclError:
            pass

    def _draw_mastery_chart(self,fig:Figure,mode:str)->None:
        """Plot horizontal Mastery by Topic bar chart styled from theme tokens."""
        ax=fig.add_subplot(111)
        surf=pick(SURFACE,mode)
        txt=pick(TEXT,mode)
        muted=pick(MUTED,mode)
        border=pick(BORDER,mode)
        bar_c=pick(ACCENT,mode)
        ax.set_facecolor(surf)
        rows=sorted(self._mastery_rows,key=lambda r:float(r["effective_mastery"]))[:8]
        if not rows:
            ax.text(0.5,0.5,"No topic mastery yet",ha="center",va="center",color=muted,fontsize=9)
            ax.set_axis_off()
            return
        names=[str(r["name"])[:16] for r in rows]
        vals=[float(r["effective_mastery"])*100.0 for r in rows]
        ax.barh(names,vals,color=bar_c,height=0.62)
        ax.set_xlim(0,100)
        ax.tick_params(colors=txt,labelsize=7)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(axis="x",color=border,linestyle="--",linewidth=0.5,alpha=0.6)
        fig.subplots_adjust(left=0.38,right=0.96,top=0.95,bottom=0.14)

    def _draw_accuracy_chart(self,fig:Figure,mode:str)->None:
        """Plot Accuracy Over Time line chart styled from theme tokens."""
        ax=fig.add_subplot(111)
        surf=pick(SURFACE,mode)
        txt=pick(TEXT,mode)
        muted=pick(MUTED,mode)
        border=pick(BORDER,mode)
        line_c=pick(ACCENT2,mode)
        ax.set_facecolor(surf)
        rows=self._accuracy_rows[-14:]
        if not rows:
            ax.text(0.5,0.5,"No quiz history yet",ha="center",va="center",color=muted,fontsize=9)
            ax.set_axis_off()
            return
        dates=[format_short_date(r["date"]) for r in rows]
        accs=[float(r["accuracy"])*100.0 for r in rows]
        ax.plot(dates,accs,color=line_c,marker="o",linewidth=2.0,markersize=4)
        ax.fill_between(range(len(dates)),accs,0,color=line_c,alpha=0.12)
        ax.set_ylim(0,105)
        ax.tick_params(colors=txt,labelsize=7)
        if len(dates)>6:
            ax.set_xticks(range(0,len(dates),2))
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(axis="y",color=border,linestyle="--",linewidth=0.5,alpha=0.6)
        fig.subplots_adjust(left=0.13,right=0.96,top=0.94,bottom=0.20)

    def _on_heat_resize(self,event:Any)->None:
        """Debounce heatmap canvas redraw on >= 8 px width change."""
        w=max(240,int(getattr(event,"width",0)))
        if abs(w-self._heat_size)<8:
            return
        self._heat_size=w
        app_st=self._app_state()
        if app_st is not None and app_st.resizing:
            return
        sched=self._scheduler()
        if sched is not None:
            if self._heat_resize_job is not None:
                sched.cancel(self._heat_resize_job)
            self._heat_resize_job=sched.schedule(200,self._draw_heatmap)
        else:
            self._draw_heatmap()

    def _draw_heatmap(self)->None:
        """Render topics x last 14 days mastery heatmap on Canvas."""
        self._heat_resize_job=None
        try:
            if not self._heat_canvas.winfo_exists():
                return
            w=max(280,self._heat_size or self._heat_canvas.winfo_width())
            mode=resolve_mode()
            key=(w,mode,len(self._mastery_rows),self._answers_total)
            if key==self._heat_last_key:
                return
            self._heat_last_key=key
            cv=self._heat_canvas
            cv.configure(bg=pick(SURFACE,mode))
            cv.delete("all")

            rows=self._mastery_rows[:6]
            cols=14
            label_w=120
            gap=4
            cell_w=max(10,(w-label_w-16-(cols-1)*gap)//cols)
            cell_h=18
            today=datetime.now(timezone.utc).date()
            day_keys=[(today-timedelta(days=13-i)).isoformat() for i in range(cols)]
            palette=(
                pick(HEATMAP_EMPTY,mode),
                pick(HEATMAP_L1,mode),
                pick(HEATMAP_L2,mode),
                pick(HEATMAP_L3,mode),
                pick(HEATMAP_L4,mode),
            )
            border_c=pick(BORDER,mode)
            txt_c=pick(MUTED,mode)

            for r_idx,trow in enumerate(rows):
                y1=6+r_idx*(cell_h+gap)
                name=str(trow["name"])
                short=name if len(name)<=16 else f"{name[:14]}.."
                cv.create_text(2,y1+cell_h//2,text=short,fill=txt_c,font=("Segoe UI",8),anchor="w")
                eff=float(trow["effective_mastery"])
                seen_day=str(trow["last_seen"] or "")[:10]
                att=int(trow["attempts"])
                for c_idx,d_str in enumerate(day_keys):
                    x1=label_w+c_idx*(cell_w+gap)
                    if att==0 or (seen_day and d_str>seen_day):
                        lvl=0
                    elif seen_day==d_str or (att>0 and eff>=0.75):
                        lvl=4 if eff>=0.75 else (3 if eff>=0.5 else 2)
                    elif att>0:
                        lvl=2 if eff>=0.45 else 1
                    else:
                        lvl=0
                    cv.create_rectangle(x1,y1,x1+cell_w,y1+cell_h,fill=palette[lvl],outline=border_c,width=1)
        except TclError:
            pass

    def _on_theme_changed(self,_mode:str)->None:
        """Repaint ring, heatmap, and Matplotlib charts on theme switch."""
        self._ring_last_key=None
        self._heat_last_key=None
        self._draw_readiness_ring()
        self._draw_heatmap()
        self.mastery_chart.mark_dirty_and_redraw()
        self.accuracy_chart.mark_dirty_and_redraw()

    def refresh(self)->None:
        """Reload all dashboard KPIs, charts, heatmap, and weakest topics from AnalyticsService."""
        self._dirty_data=False
        sess=self._session()
        user=sess.current_user if sess is not None else None
        cid=sess.current_course_id if sess is not None else None

        if user is None or cid is None:
            self._dash_host.grid_forget()
            self._empty_card.grid(row=0,column=0,sticky="nsew",padx=22,pady=18)
            return

        self._accuracy_rows=sess.analytics.accuracy_over_time(user.id,course_id=cid)
        self._answers_total=sum(int(r["attempts"]) for r in self._accuracy_rows)
        if self._answers_total==0:
            self._dash_host.grid_forget()
            self._empty_card.grid(row=0,column=0,sticky="nsew",padx=22,pady=18)
            return

        self._empty_card.grid_forget()
        self._dash_host.grid(row=0,column=0,sticky="nsew")

        self._readiness_pct=sess.analytics.readiness(user.id,cid)*100.0
        self._streak=sess.analytics.streak_days(user.id)
        self._mastery_rows=sess.analytics.mastery_by_topic(user.id,cid)
        self._weak_rows=sess.analytics.weakest_topics(user.id,cid,n=5)
        self._weakest_tid=int(self._weak_rows[0]["topic_id"]) if self._weak_rows else None

        self._kpi_readiness_val.configure(text=f"{int(round(self._readiness_pct))}%")
        self._kpi_streak_val.configure(text=f"{self._streak} days")
        self._kpi_answers_val.configure(text=str(self._answers_total))
        weak_name=str(self._weak_rows[0]["name"]) if self._weak_rows else "None"
        self._kpi_weak_val.configure(text=weak_name if len(weak_name)<=15 else f"{weak_name[:13]}..")

        for child in self._weak_list.winfo_children():
            child.destroy()
        for idx,row in enumerate(self._weak_rows):
            tid=int(row["topic_id"])
            item=CTkFrame(self._weak_list,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
            item.grid(row=idx,column=0,sticky="ew",pady=(0,6))
            item.grid_columnconfigure(0,weight=1)
            eff_pct=int(round(float(row["effective_mastery"])*100.0))
            CTkLabel(item,text=str(row["name"]),font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(
                row=0,column=0,sticky="w",padx=(10,6),pady=6
            )
            CTkLabel(item,text=f"{eff_pct}%",font=FONTS["caption_bold"],text_color=WARNING).grid(
                row=0,column=1,padx=6,pady=6
            )
            HoverButton(
                item,
                text="Practice this",
                command=lambda target=tid:self._practice_topic(target),
                variant="accent",
                width=94,
                height=26,
                corner_radius=8,
                font=FONTS["caption_bold"],
            ).grid(row=0,column=2,padx=(4,8),pady=5)

        self._ring_last_key=None
        self._heat_last_key=None
        self._draw_readiness_ring()
        self._draw_heatmap()
        self.mastery_chart.mark_dirty_and_redraw()
        self.accuracy_chart.mark_dirty_and_redraw()
        resync_hover(self)

    def on_show(self)->None:
        """Refresh stale data and flush any deferred chart redraws on page display."""
        if self._dirty_data:
            self.refresh()
        elif self._dash_host.winfo_manager():
            self.mastery_chart.redraw_if_dirty()
            self.accuracy_chart.redraw_if_dirty()

    def dispose(self)->None:
        """Unsubscribe listeners and cancel chart/heatmap timers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        unregister_theme_listener(self._on_theme_changed)
        sched=self._scheduler()
        if self._heat_resize_job is not None and sched is not None:
            sched.cancel(self._heat_resize_job)
            self._heat_resize_job=None
        self.mastery_chart.dispose()
        self.accuracy_chart.dispose()
