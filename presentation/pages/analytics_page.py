"""Performance Analytics page with 4 Matplotlib charts, forgetting curve, and CSV export."""

from collections.abc import Callable
from csv import writer as csv_writer
from customtkinter import CTkFrame,CTkLabel,CTkOptionMenu,StringVar
from engine.forgetting import effective_mastery,retention
from math import log2
from matplotlib.figure import Figure
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dash_charts import ThemedChartCard
from presentation.pages.base_page import BasePage
from presentation.theme import ACCENT,ACCENT2,ACCENT2_TEXT,BG,BORDER,DANGER,FONTS,GOLD,icon,icon_font,MUTED,pick,RADIUS_MD,RAISED,register_theme_listener,SUCCESS,SURFACE,TEXT,unregister_theme_listener,WARNING
from tkinter import TclError
from tkinter.filedialog import asksaveasfilename
from typing import Any

class AnalyticsPage(BasePage):
    """Multi-chart learning analytics and 30-day forgetting-curve projection view."""

    def __init__(self,master:Any,on_navigate:Callable[[str],None])->None:
        """Create the Performance Analytics page."""
        super().__init__(master,page_key="analytics")
        self._on_navigate=on_navigate

        self._accuracy_rows:list[dict[str,Any]]=[]
        self._minutes_rows:list[dict[str,Any]]=[]
        self._mastery_rows:list[dict[str,Any]]=[]
        self._selected_topic_name=""
        self._dirty_data=True
        self._unsubs:list[Callable[[],None]]=[]

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        self._build_top_bar()
        self._build_charts_grid()
        self._build_empty_state()

        sess=self._session()
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._mark_stale()),
                sess.subscribe("course_changed",lambda _c:self._mark_stale()),
                sess.subscribe("data_changed",lambda _d:self._mark_stale()),
            ]
        register_theme_listener(self._on_theme_changed)

    def _app(self)->Any:
        return self.winfo_toplevel()

    def _session(self)->Any:
        return getattr(self._app(),"session",None)

    def _app_state(self)->Any:
        return getattr(self._app(),"app_state",None)

    def _scheduler(self)->Any:
        return getattr(self._app(),"_scheduler",None)

    def _toast(self,msg:str,kind:str="info")->None:
        toast=getattr(self._app(),"toast",None)
        if toast is not None:
            toast.show(msg,kind=kind)

    def _build_top_bar(self)->None:
        """Build 4 summary KPI tiles, topic selector, and CSV export button."""
        top=CTkFrame(self,fg_color="transparent")
        top.grid(row=0,column=0,sticky="ew",padx=22,pady=(14,10))
        for col in range(4):
            top.grid_columnconfigure(col,weight=1,uniform="akpi")

        def _tile(col:int,title:str,color:Any)->CTkLabel:
            c=Card(top)
            c.grid(row=0,column=col,sticky="nsew",padx=(0 if col==0 else 6,6))
            c.grid_columnconfigure(0,weight=1)
            CTkLabel(c,text=title,font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(
                row=0,column=0,sticky="w",padx=14,pady=(10,2)
            )
            lbl=CTkLabel(c,text="-",font=FONTS["h2"],text_color=color,anchor="w")
            lbl.grid(row=1,column=0,sticky="w",padx=14,pady=(0,10))
            return lbl

        self._sum_answers_lbl=_tile(0,"Total Answers",TEXT)
        self._sum_acc_lbl=_tile(1,"Overall Accuracy",ACCENT2_TEXT)
        self._sum_best_lbl=_tile(2,"Best Topic",SUCCESS)
        self._sum_weak_lbl=_tile(3,"Weakest Topic",WARNING)

        ctrl=Card(top)
        ctrl.grid(row=0,column=4,sticky="nsew",padx=(6,0))
        ctrl.grid_columnconfigure(0,weight=1)
        CTkLabel(ctrl,text="Focus Topic",font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(
            row=0,column=0,sticky="w",padx=12,pady=(8,2)
        )
        row_c=CTkFrame(ctrl,fg_color="transparent")
        row_c.grid(row=1,column=0,sticky="ew",padx=12,pady=(0,8))
        self._topic_var=StringVar(value="No topics")
        self.topic_menu=CTkOptionMenu(
            row_c,
            variable=self._topic_var,
            values=["No topics"],
            command=self._on_topic_changed,
            fg_color=RAISED,
            button_color=ACCENT,
            text_color=TEXT,
            width=180,
            height=30,
            font=FONTS["small"],
        )
        self.topic_menu.grid(row=0,column=0,padx=(0,8))
        self.export_btn=HoverButton(
            row_c,
            text="Export CSV",
            command=self.export_csv,
            variant="secondary",
            width=96,
            height=30,
            font=FONTS["caption_bold"],
        )
        self.export_btn.grid(row=0,column=1)

    def _build_charts_grid(self)->None:
        """Build 2x2 Matplotlib chart grid."""
        self._grid_host=CTkFrame(self,fg_color="transparent")
        self._grid_host.grid_columnconfigure(0,weight=1,uniform="ac")
        self._grid_host.grid_columnconfigure(1,weight=1,uniform="ac")
        self._grid_host.grid_rowconfigure(0,weight=1,uniform="ar")
        self._grid_host.grid_rowconfigure(1,weight=1,uniform="ar")

        app_st=self._app_state()
        sched=self._scheduler()

        self.acc_chart=ThemedChartCard(
            self._grid_host,
            title="Accuracy Over Time",
            subtitle="Daily correct answer rate",
            draw_fn=self._draw_accuracy,
            app_state=app_st,
            scheduler=sched,
        )
        self.acc_chart.grid(row=0,column=0,sticky="nsew",padx=(0,6),pady=(0,6))

        self.mins_chart=ThemedChartCard(
            self._grid_host,
            title="Study Minutes by Day",
            subtitle="Scheduled vs. practiced minutes",
            draw_fn=self._draw_minutes,
            app_state=app_st,
            scheduler=sched,
        )
        self.mins_chart.grid(row=0,column=1,sticky="nsew",padx=(6,0),pady=(0,6))

        self.trend_chart=ThemedChartCard(
            self._grid_host,
            title="Topic Mastery Projection",
            subtitle="Current BKT mastery vs. retention decay",
            draw_fn=self._draw_topic_trend,
            app_state=app_st,
            scheduler=sched,
        )
        self.trend_chart.grid(row=1,column=0,sticky="nsew",padx=(0,6),pady=(6,0))

        self.forget_chart=ThemedChartCard(
            self._grid_host,
            title="30-Day Forgetting Curve",
            subtitle="Predicted retention and optimal review date",
            draw_fn=self._draw_forgetting,
            app_state=app_st,
            scheduler=sched,
        )
        self.forget_chart.grid(row=1,column=1,sticky="nsew",padx=(6,0),pady=(6,0))

    def _build_empty_state(self)->None:
        """Build empty state card when no quiz events exist."""
        self._empty_card=Card(self)
        self._empty_card.grid_columnconfigure(0,weight=1)
        self._empty_card.grid_rowconfigure(0,weight=1)
        inner=CTkFrame(self._empty_card,fg_color="transparent")
        inner.grid(row=0,column=0,padx=28,pady=28)
        CTkLabel(inner,text=icon("analytics"),font=icon_font(34),text_color=ACCENT).pack(pady=(0,8))
        CTkLabel(inner,text="No Analytics Data Yet",font=FONTS["h1"],text_color=TEXT).pack()
        CTkLabel(
            inner,
            text="Complete practice quizzes to unlock accuracy curves, study minute breakdowns, and forgetting projections.",
            font=FONTS["body"],
            text_color=MUTED,
            justify="center",
            wraplength=440,
        ).pack(pady=(6,16))
        self.empty_cta_btn=HoverButton(
            inner,
            text="Start Practice",
            command=lambda:self._on_navigate("practice"),
            variant="accent",
            width=156,
            height=38,
            font=FONTS["body_semi"],
        )
        self.empty_cta_btn.pack()

    def _selected_topic_row(self)->dict[str,Any]|None:
        """Return mastery row matching currently selected topic name."""
        for r in self._mastery_rows:
            if str(r["name"])==self._selected_topic_name:
                return r
        return self._mastery_rows[0] if self._mastery_rows else None

    def _on_topic_changed(self,choice:str)->None:
        """Redraw topic-specific mastery and forgetting charts on topic switch."""
        self._selected_topic_name=choice
        self.trend_chart.mark_dirty_and_redraw()
        self.forget_chart.mark_dirty_and_redraw()

    def _mark_stale(self)->None:
        """Flag analytics stale and refresh immediately if visible."""
        self._dirty_data=True
        try:
            if self.winfo_exists() and self.winfo_ismapped():
                self.refresh()
        except TclError:
            pass

    def _style_axes(self,ax:Any,mode:str)->None:
        """Apply consistent Aurora theme styling to Matplotlib axes."""
        ax.set_facecolor(pick(SURFACE,mode))
        ax.tick_params(colors=pick(TEXT,mode),labelsize=7)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(color=border,linestyle="--",linewidth=0.5,alpha=0.55)

    def _draw_accuracy(self,fig:Figure,mode:str)->None:
        """Plot daily accuracy line chart."""
        ax=fig.add_subplot(111)
        self._style_axes(ax,mode)
        rows=self._accuracy_rows[-14:]
        if not rows:
            ax.text(0.5,0.5,"No events recorded",ha="center",va="center",color=pick(MUTED,mode),fontsize=9)
            ax.set_axis_off()
            return
        dates=[str(r["date"])[5:] for r in rows]
        accs=[float(r["accuracy"])*100.0 for r in rows]
        col=pick(ACCENT2,mode)
        ax.plot(dates,accs,color=col,marker="o",linewidth=2.0,markersize=4)
        ax.set_ylim(0,105)
        if len(dates)>6:
            ax.set_xticks(range(0,len(dates),2))
        fig.subplots_adjust(left=0.12,right=0.96,top=0.93,bottom=0.20)

    def _draw_minutes(self,fig:Figure,mode:str)->None:
        """Plot scheduled vs. practiced study minutes per day."""
        ax=fig.add_subplot(111)
        self._style_axes(ax,mode)
        rows=self._minutes_rows[-10:]
        if not rows:
            ax.text(0.5,0.5,"No study minutes yet",ha="center",va="center",color=pick(MUTED,mode),fontsize=9)
            ax.set_axis_off()
            return
        dates=[str(r["date"])[5:] for r in rows]
        sched=[float(r["scheduled_minutes"]) for r in rows]
        prac=[float(r["practiced_minutes"]) for r in rows]
        xs=list(range(len(dates)))
        ax.bar([x-0.18 for x in xs],sched,width=0.36,color=pick(ACCENT,mode),label="Scheduled")
        ax.bar([x+0.18 for x in xs],prac,width=0.36,color=pick(ACCENT2,mode),label="Practiced")
        ax.set_xticks(xs)
        ax.set_xticklabels(dates)
        ax.legend(frameon=False,fontsize=7,labelcolor=pick(TEXT,mode))
        fig.subplots_adjust(left=0.12,right=0.96,top=0.92,bottom=0.20)

    def _draw_topic_trend(self,fig:Figure,mode:str)->None:
        """Plot selected topic mastery and effective mastery comparison across attempts."""
        ax=fig.add_subplot(111)
        self._style_axes(ax,mode)
        row=self._selected_topic_row()
        if row is None:
            ax.text(0.5,0.5,"Select a topic",ha="center",va="center",color=pick(MUTED,mode),fontsize=9)
            ax.set_axis_off()
            return
        p_known=float(row["p_known"])
        eff=float(row["effective_mastery"])
        att=max(1,int(row["attempts"]))
        steps=list(range(att+1))
        traj=[0.2+(p_known-0.2)*(i/att) for i in steps]
        ax.plot(steps,traj,color=pick(ACCENT,mode),marker="o",linewidth=2.0,markersize=3.5,label="BKT p_known")
        ax.axhline(eff,color=pick(SUCCESS,mode),linestyle="--",linewidth=1.5,label=f"Effective {eff:.2f}")
        ax.set_ylim(0,1.05)
        ax.set_xlabel("Attempts",color=pick(MUTED,mode),fontsize=7)
        ax.legend(frameon=False,fontsize=7,labelcolor=pick(TEXT,mode))
        fig.subplots_adjust(left=0.13,right=0.96,top=0.93,bottom=0.22)

    def _draw_forgetting(self,fig:Figure,mode:str)->None:
        """Plot 30-day retention decay using engine.forgetting with suggested review marker."""
        ax=fig.add_subplot(111)
        self._style_axes(ax,mode)
        row=self._selected_topic_row()
        if row is None:
            ax.text(0.5,0.5,"Select a topic",ha="center",va="center",color=pick(MUTED,mode),fontsize=9)
            ax.set_axis_off()
            return
        hl=max(0.5,float(row["half_life_days"]))
        p_k=float(row["p_known"])
        days=list(range(31))
        rets=[retention(float(d),hl) for d in days]
        effs=[effective_mastery(p_k,float(d),hl) for d in days]
        ax.plot(days,rets,color=pick(ACCENT2,mode),linewidth=2.0,label=f"Retention (t1/2={hl:.1f}d)")
        ax.plot(days,effs,color=pick(ACCENT,mode),linewidth=1.5,linestyle=":",label="Effective mastery")

        review_day=min(30.0,max(0.5,hl*log2(1.0/0.70)))
        review_ret=retention(review_day,hl)
        warn_c=pick(WARNING,mode)
        ax.axvline(review_day,color=warn_c,linestyle="--",linewidth=1.3)
        ax.scatter([review_day],[review_ret],color=warn_c,zorder=5,s=28)
        ax.annotate(
            f"Review d+{review_day:.1f}",
            xy=(review_day,review_ret),
            xytext=(min(23.0,review_day+1.2),min(0.95,review_ret+0.12)),
            color=warn_c,
            fontsize=7,
        )
        ax.set_ylim(0,1.05)
        ax.set_xlabel("Days ahead",color=pick(MUTED,mode),fontsize=7)
        ax.legend(frameon=False,fontsize=7,labelcolor=pick(TEXT,mode))
        fig.subplots_adjust(left=0.13,right=0.96,top=0.93,bottom=0.22)

    def _on_theme_changed(self,_mode:str)->None:
        """Redraw all 4 Matplotlib charts on Dark/Light switch."""
        for chart in (self.acc_chart,self.mins_chart,self.trend_chart,self.forget_chart):
            chart.mark_dirty_and_redraw()

    def export_csv(self)->bool:
        """Export daily accuracy and topic mastery summary to CSV."""
        if not self._accuracy_rows:
            self._toast("No practice events to export yet.","warning")
            return False
        path=asksaveasfilename(
            title="Export Analytics CSV",
            defaultextension=".csv",
            filetypes=[("CSV files","*.csv")],
            initialfile="studypilot_analytics.csv",
        )
        if not path:
            return False
        with open(path,"w",newline="",encoding="utf-8") as handle:
            w=csv_writer(handle)
            w.writerow(["section","key","metric_1","metric_2","metric_3"])
            for r in self._accuracy_rows:
                w.writerow(["daily_accuracy",r["date"],r["attempts"],r["correct"],round(float(r["accuracy"]),4)])
            for r in self._mastery_rows:
                w.writerow(["topic_mastery",r["name"],round(float(r["p_known"]),4),round(float(r["effective_mastery"]),4),r["half_life_days"]])
        self._toast("Exported analytics CSV.","success")
        return True

    def refresh(self)->None:
        """Reload summary KPIs and chart datasets from AnalyticsService."""
        self._dirty_data=False
        sess=self._session()
        user=sess.current_user if sess is not None else None
        cid=sess.current_course_id if sess is not None else None

        if user is None or cid is None:
            self._grid_host.grid_forget()
            self._empty_card.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,18))
            self.export_btn.configure(state="disabled")
            return

        self._accuracy_rows=sess.analytics.accuracy_over_time(user.id,course_id=cid)
        self._minutes_rows=sess.analytics.study_minutes_by_day(user.id,course_id=cid)
        self._mastery_rows=sess.analytics.mastery_by_topic(user.id,cid)

        total_att=sum(int(r["attempts"]) for r in self._accuracy_rows)
        total_corr=sum(int(r["correct"]) for r in self._accuracy_rows)
        acc_pct=(total_corr/max(1,total_att))*100.0 if total_att>0 else 0.0

        self._sum_answers_lbl.configure(text=str(total_att))
        self._sum_acc_lbl.configure(text=f"{acc_pct:.0f}%" if total_att>0 else "-")

        if self._mastery_rows:
            best=max(self._mastery_rows,key=lambda r:float(r["effective_mastery"]))
            weak=min(self._mastery_rows,key=lambda r:float(r["effective_mastery"]))
            b_name=str(best["name"])
            w_name=str(weak["name"])
            self._sum_best_lbl.configure(text=b_name if len(b_name)<=16 else f"{b_name[:14]}..")
            self._sum_weak_lbl.configure(text=w_name if len(w_name)<=16 else f"{w_name[:14]}..")
            names=[str(r["name"]) for r in self._mastery_rows]
            self.topic_menu.configure(values=names)
            if self._selected_topic_name not in names:
                self._selected_topic_name=names[0]
            self._topic_var.set(self._selected_topic_name)
        else:
            self._sum_best_lbl.configure(text="-")
            self._sum_weak_lbl.configure(text="-")

        if total_att==0:
            self._grid_host.grid_forget()
            self._empty_card.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,18))
            self.export_btn.configure(state="disabled")
            return

        self._empty_card.grid_forget()
        self._grid_host.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,18))
        self.export_btn.configure(state="normal")
        for chart in (self.acc_chart,self.mins_chart,self.trend_chart,self.forget_chart):
            chart.mark_dirty_and_redraw()

    def on_show(self)->None:
        """Refresh stale data and flush deferred chart redraws on page display."""
        if self._dirty_data:
            self.refresh()
        else:
            for chart in (self.acc_chart,self.mins_chart,self.trend_chart,self.forget_chart):
                chart.redraw_if_dirty()

    def dispose(self)->None:
        """Unsubscribe observers and dispose chart resize timers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        unregister_theme_listener(self._on_theme_changed)
        for chart in (self.acc_chart,self.mins_chart,self.trend_chart,self.forget_chart):
            chart.dispose()
