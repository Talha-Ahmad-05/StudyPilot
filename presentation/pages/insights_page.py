"""Interactive Model Insights explainer page for BKT, Forgetting Curves, and Thompson Sampling."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel,CTkSlider,DoubleVar
from engine.bkt import update as bkt_update
from engine.forgetting import retention,update_half_life
from engine.models import BktParams
from engine.selector import ThompsonSelector
from math import exp,lgamma,log
from matplotlib.figure import Figure
from numpy import linspace
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dash_charts import ThemedChartCard
from presentation.components.ins_evaluation import EvaluationTab
from presentation.pages.base_page import BasePage
from presentation.theme import ACCENT,ACCENT2,ACCENT2_TEXT,BORDER,DANGER,FONTS,GOLD,MUTED,pick,RADIUS_MD,RAISED,register_theme_listener,SUCCESS,SURFACE,TEXT,unregister_theme_listener,WARNING
from service.practice import DEFAULT_BKT
from tkinter import TclError
from typing import Any

def _beta_pdf(xs:Any,alpha:float,beta:float)->list[float]:
    """Evaluate Beta(alpha,beta) density cleanly via log-gamma."""
    log_norm=lgamma(alpha+beta)-lgamma(alpha)-lgamma(beta)
    out:list[float]=[]
    for x in xs:
        xv=max(1e-4,min(1.0-1e-4,float(x)))
        val=exp(log_norm+(alpha-1.0)*log(xv)+(beta-1.0)*log(1.0-xv))
        out.append(val)
    return out

class InsightsPage(BasePage):
    """Interactive viva centerpiece explaining BKT, exponential decay, and Thompson sampling."""

    def __init__(self,master:Any,on_navigate:Callable[[str],None])->None:
        """Create the Model Insights interactive explainer page."""
        super().__init__(master,page_key="insights")
        self._on_navigate=on_navigate

        self._active_tab="bkt"
        self._seq=[True,False,True,True,False,True,True,True]
        self._seq_btns:list[HoverButton]=[]
        self._thompson_topics:list[dict[str,Any]]=[]
        self._last_sample_msg="Click 'Draw sample' to simulate one Thompson Sampling pick."
        self._sample_seed=42
        self._dirty_data=True
        self._unsubs:list[Callable[[],None]]=[]
        self._chart_init_job:str|None=None
        self._chart_init_queue:list[Any]=[]

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        self._build_header_tabs()
        self._bkt_frame:CTkFrame|None=None
        self._forget_frame:CTkFrame|None=None
        self._thompson_frame:CTkFrame|None=None
        self.forget_chart:ThemedChartCard|None=None
        self.thompson_chart:ThemedChartCard|None=None
        self.eval_tab:EvaluationTab|None=None
        self._tab_build_queue=["forgetting","thompson","evaluation"]
        self._tab_build_job:str|None=None
        self._build_bkt_tab()

        sess=self._session()
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._mark_stale()),
                sess.subscribe("course_changed",lambda _c:self._mark_stale()),
                sess.subscribe("data_changed",lambda _d:self._mark_stale()),
            ]
        register_theme_listener(self._on_theme_changed)
        self.set_tab("bkt")
        self._chart_init_queue=[self.bkt_chart]
        self._schedule_next_chart_init()
        self._schedule_next_tab_build()

    def _schedule_next_tab_build(self)->None:
        """Build remaining Insights tabs one per after_idle tick after first paint."""
        sched=self._scheduler()
        if sched is None or not self._tab_build_queue:
            self._tab_build_job=None
            return
        self._tab_build_job=sched.schedule_idle(self._build_next_lazy_tab)

    def _build_next_lazy_tab(self)->None:
        """Construct one queued tab and enqueue its charts."""
        self._tab_build_job=None
        if not self._tab_build_queue:
            return
        key=self._tab_build_queue.pop(0)
        try:
            if not self.winfo_exists():
                return
            self._ensure_tab(key)
        except TclError:
            return
        if self._tab_build_queue:
            self._schedule_next_tab_build()

    def _ensure_tab(self,tab_key:str)->None:
        """Lazily construct the requested tab if not yet built."""
        if tab_key=="bkt" and self._bkt_frame is None:
            self._build_bkt_tab()
            self._chart_init_queue.append(self.bkt_chart)
            self._schedule_next_chart_init()
        elif tab_key=="forgetting" and self._forget_frame is None:
            self._build_forgetting_tab()
            if self.forget_chart is not None:
                self._chart_init_queue.append(self.forget_chart)
                self._schedule_next_chart_init()
        elif tab_key=="thompson" and self._thompson_frame is None:
            self._build_thompson_tab()
            if self.thompson_chart is not None:
                self._chart_init_queue.append(self.thompson_chart)
                self._schedule_next_chart_init()
        elif tab_key=="evaluation" and self.eval_tab is None:
            self._build_eval_tab()
            if self.eval_tab is not None:
                self._chart_init_queue.extend(
                    (self.eval_tab.recovery_chart,self.eval_tab.adaptive_chart,self.eval_tab.real_chart)
                )
                self._schedule_next_chart_init()

    def _schedule_next_chart_init(self)->None:
        """Initialize one chart FigureCanvasTkAgg per after_idle tick."""
        sched=self._scheduler()
        if sched is None or not self._chart_init_queue:
            self._chart_init_job=None
            return
        self._chart_init_job=sched.schedule_idle(self._init_next_chart)

    def _init_next_chart(self)->None:
        """Build one queued chart canvas and schedule the next idle tick."""
        self._chart_init_job=None
        if not self._chart_init_queue:
            return
        chart=self._chart_init_queue.pop(0)
        try:
            if self.winfo_exists():
                chart.ensure_canvas()
        except TclError:
            return
        if self._chart_init_queue:
            self._schedule_next_chart_init()

    def _app(self)->Any:
        return self.winfo_toplevel()

    def _session(self)->Any:
        return getattr(self._app(),"session",None)

    def _app_state(self)->Any:
        return getattr(self._app(),"app_state",None)

    def _scheduler(self)->Any:
        return getattr(self._app(),"_scheduler",None)

    def _build_header_tabs(self)->None:
        """Build active BKT parameter strip and 3 segmented tab buttons."""
        top=Card(self)
        top.grid(row=0,column=0,sticky="ew",padx=22,pady=(16,10))
        top.grid_columnconfigure(0,weight=1)

        left=CTkFrame(top,fg_color="transparent")
        left.grid(row=0,column=0,sticky="w",padx=16,pady=10)
        CTkLabel(left,text="Model Insights",font=FONTS["h2"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self._active_params_lbl=CTkLabel(
            left,
            text=f"Active BKT: init={DEFAULT_BKT.p_init:.2f}, learn={DEFAULT_BKT.p_learn:.2f}, guess={DEFAULT_BKT.p_guess:.2f}, slip={DEFAULT_BKT.p_slip:.2f}",
            font=FONTS["mono_small"],
            text_color=ACCENT2_TEXT,
            anchor="w",
        )
        self._active_params_lbl.grid(row=1,column=0,sticky="w")

        tabs=CTkFrame(top,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        tabs.grid(row=0,column=1,sticky="e",padx=16,pady=10)
        self.tab_btns:dict[str,HoverButton]={}
        for idx,(key,label) in enumerate((("bkt","Knowledge Tracing"),("forgetting","Forgetting"),("thompson","Thompson Sampling"),("evaluation","Evaluation"))):
            btn=HoverButton(
                tabs,
                text=label,
                command=lambda k=key:self.set_tab(k),
                variant="accent" if key=="bkt" else "ghost",
                width=128,
                height=32,
                corner_radius=8,
                font=FONTS["caption_bold"],
            )
            btn.grid(row=0,column=idx,padx=3,pady=3)
            self.tab_btns[key]=btn

    def _build_bkt_tab(self)->None:
        """Build Knowledge Tracing interactive sliders, sequence chips, and live HMM curve."""
        self._bkt_frame=CTkFrame(self,fg_color="transparent")
        self._bkt_frame.grid_columnconfigure(0,weight=2,uniform="ins")
        self._bkt_frame.grid_columnconfigure(1,weight=3,uniform="ins")
        self._bkt_frame.grid_rowconfigure(0,weight=1)

        ctrl=Card(self._bkt_frame)
        ctrl.grid(row=0,column=0,sticky="nsew",padx=(22,8),pady=(0,18))
        ctrl.grid_columnconfigure(0,weight=1)
        CTkLabel(ctrl,text="2-State HMM Parameters",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(14,6)
        )

        self._p_init_var=DoubleVar(value=DEFAULT_BKT.p_init)
        self._p_learn_var=DoubleVar(value=DEFAULT_BKT.p_learn)
        self._p_guess_var=DoubleVar(value=DEFAULT_BKT.p_guess)
        self._p_slip_var=DoubleVar(value=DEFAULT_BKT.p_slip)
        self._bkt_val_labels:dict[str,CTkLabel]={}
        self.bkt_sliders:dict[str,CTkSlider]={}

        specs=(
            ("p_init","Initial knowledge (p_init)",self._p_init_var,0.05,0.80),
            ("p_learn","Learning rate (p_learn)",self._p_learn_var,0.05,0.50),
            ("p_guess","Guess rate (p_guess)",self._p_guess_var,0.05,0.30),
            ("p_slip","Slip rate (p_slip)",self._p_slip_var,0.05,0.30),
        )
        for idx,(key,title,var,lo,hi) in enumerate(specs,start=1):
            wrap=CTkFrame(ctrl,fg_color="transparent")
            wrap.grid(row=idx,column=0,sticky="ew",padx=16,pady=4)
            wrap.grid_columnconfigure(0,weight=1)
            CTkLabel(wrap,text=title,font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(row=0,column=0,sticky="w")
            v_lbl=CTkLabel(wrap,text=f"{var.get():.2f}",font=FONTS["mono_small"],text_color=ACCENT,anchor="e")
            v_lbl.grid(row=0,column=1,sticky="e")
            self._bkt_val_labels[key]=v_lbl
            sl=CTkSlider(
                wrap,
                from_=lo,
                to=hi,
                number_of_steps=15,
                variable=var,
                command=lambda _v,k=key:self._on_bkt_slider(k),
                progress_color=ACCENT,
                button_color=ACCENT,
                fg_color=RAISED,
            )
            sl.grid(row=1,column=0,columnspan=2,sticky="ew",pady=(2,0))
            self.bkt_sliders[key]=sl

        CTkLabel(ctrl,text="Answer Sequence (click to toggle)",font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(
            row=5,column=0,sticky="w",padx=16,pady=(10,4)
        )
        seq_row=CTkFrame(ctrl,fg_color="transparent")
        seq_row.grid(row=6,column=0,sticky="ew",padx=16,pady=(0,8))
        for idx,val in enumerate(self._seq):
            btn=HoverButton(
                seq_row,
                text="✓" if val else "✕",
                command=lambda i=idx:self._toggle_seq(i),
                variant="accent" if val else "danger",
                width=34,
                height=30,
                corner_radius=8,
                font=FONTS["small_bold"],
                tooltip_text=f"Toggle step {idx+1}",
            )
            btn.grid(row=0,column=idx,padx=(0,4))
            self._seq_btns.append(btn)

        formula_box=CTkFrame(ctrl,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        formula_box.grid(row=7,column=0,sticky="ew",padx=16,pady=(4,8))
        CTkLabel(
            formula_box,
            text="Bayes step: update belief from guess/slip, then add learning transition: P_next = P_post + (1 - P_post) * p_learn.",
            font=FONTS["caption"],
            text_color=TEXT,
            wraplength=340,
            justify="left",
            anchor="w",
        ).pack(padx=12,pady=8)

        CTkLabel(
            ctrl,
            text="What this means: Each right answer raises your hidden mastery estimate unless guess is high, while each mistake lowers it unless slip explains a careless error.",
            font=FONTS["caption"],
            text_color=MUTED,
            wraplength=350,
            justify="left",
            anchor="w",
        ).grid(row=8,column=0,sticky="ew",padx=16,pady=(0,14))

        self.bkt_chart=ThemedChartCard(
            self._bkt_frame,
            title="Live BKT Posterior Curve",
            subtitle="Step-by-step hidden mastery P(Learned) across the sequence",
            draw_fn=self._draw_bkt_chart,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
        )
        self.bkt_chart.grid(row=0,column=1,sticky="nsew",padx=(8,22),pady=(0,18))

    def _build_forgetting_tab(self)->None:
        """Build Forgetting Curve slider, review growth simulator, and retention plot."""
        self._forget_frame=CTkFrame(self,fg_color="transparent")
        self._forget_frame.grid_columnconfigure(0,weight=2,uniform="insf")
        self._forget_frame.grid_columnconfigure(1,weight=3,uniform="insf")
        self._forget_frame.grid_rowconfigure(0,weight=1)

        ctrl=Card(self._forget_frame)
        ctrl.grid(row=0,column=0,sticky="nsew",padx=(22,8),pady=(0,18))
        ctrl.grid_columnconfigure(0,weight=1)
        CTkLabel(ctrl,text="Memory Half-Life",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(14,8)
        )

        self._hl_var=DoubleVar(value=4.0)
        hl_head=CTkFrame(ctrl,fg_color="transparent")
        hl_head.grid(row=1,column=0,sticky="ew",padx=16)
        hl_head.grid_columnconfigure(0,weight=1)
        CTkLabel(hl_head,text="Half-life (days)",font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(row=0,column=0,sticky="w")
        self._hl_lbl=CTkLabel(hl_head,text="4.0 days",font=FONTS["mono_small"],text_color=ACCENT2_TEXT,anchor="e")
        self._hl_lbl.grid(row=0,column=1,sticky="e")

        self.hl_slider=CTkSlider(
            ctrl,
            from_=0.5,
            to=30.0,
            number_of_steps=59,
            variable=self._hl_var,
            command=self._on_hl_changed,
            progress_color=ACCENT2,
            button_color=ACCENT2,
            fg_color=RAISED,
        )
        self.hl_slider.grid(row=2,column=0,sticky="ew",padx=16,pady=(6,12))

        self.sim_review_btn=HoverButton(
            ctrl,
            text="Simulate Confident Correct Answer",
            command=self._simulate_correct_review,
            variant="accent",
            height=36,
            font=FONTS["small_bold"],
        )
        self.sim_review_btn.grid(row=3,column=0,sticky="ew",padx=16,pady=(0,10))

        self._hl_growth_lbl=CTkLabel(
            ctrl,
            text="After one confident recall: 4.0d -> 6.2d",
            font=FONTS["small_bold"],
            text_color=SUCCESS,
            anchor="w",
        )
        self._hl_growth_lbl.grid(row=4,column=0,sticky="w",padx=16,pady=(0,10))

        CTkLabel(
            ctrl,
            text="What this means: Retention decays as 0.5^(days / half_life). Reviewing right before retention drops below ~70% strengthens memory and stretches the next half-life.",
            font=FONTS["caption"],
            text_color=MUTED,
            wraplength=350,
            justify="left",
            anchor="w",
        ).grid(row=5,column=0,sticky="ew",padx=16,pady=(0,14))

        self.forget_chart=ThemedChartCard(
            self._forget_frame,
            title="Exponential Retention Decay",
            subtitle="Current half-life vs. extended half-life after a confident correct recall",
            draw_fn=self._draw_forget_chart,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
        )
        self.forget_chart.grid(row=0,column=1,sticky="nsew",padx=(8,22),pady=(0,18))

    def _build_thompson_tab(self)->None:
        """Build Thompson Sampling Beta curves and interactive sample draw."""
        self._thompson_frame=CTkFrame(self,fg_color="transparent")
        self._thompson_frame.grid_columnconfigure(0,weight=2,uniform="inst")
        self._thompson_frame.grid_columnconfigure(1,weight=3,uniform="inst")
        self._thompson_frame.grid_rowconfigure(0,weight=1)

        ctrl=Card(self._thompson_frame)
        ctrl.grid(row=0,column=0,sticky="nsew",padx=(22,8),pady=(0,18))
        ctrl.grid_columnconfigure(0,weight=1)
        CTkLabel(ctrl,text="Multi-Armed Bandit Exploration",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=16,pady=(14,8)
        )

        self.draw_sample_btn=HoverButton(
            ctrl,
            text="Draw sample",
            command=self._draw_thompson_sample,
            variant="accent",
            height=38,
            font=FONTS["body_semi"],
        )
        self.draw_sample_btn.grid(row=1,column=0,sticky="ew",padx=16,pady=(0,10))

        box=CTkFrame(ctrl,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        box.grid(row=2,column=0,sticky="ew",padx=16,pady=(0,12))
        self._sample_lbl=CTkLabel(
            box,
            text=self._last_sample_msg,
            font=FONTS["small"],
            text_color=TEXT,
            wraplength=336,
            justify="left",
            anchor="w",
        )
        self._sample_lbl.pack(padx=12,pady=10)

        CTkLabel(
            ctrl,
            text="What this means: Each topic has a Beta(1+misses, 1+hits) weakness curve. Topics with few attempts have wide curves so the planner explores them alongside clearly weak topics.",
            font=FONTS["caption"],
            text_color=MUTED,
            wraplength=350,
            justify="left",
            anchor="w",
        ).grid(row=3,column=0,sticky="ew",padx=16,pady=(0,14))

        self.thompson_chart=ThemedChartCard(
            self._thompson_frame,
            title="Topic Beta Weakness Distributions",
            subtitle="Probability density of topic weakness Beta(1+misses, 1+hits)",
            draw_fn=self._draw_thompson_chart,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
        )
        self.thompson_chart.grid(row=0,column=1,sticky="nsew",padx=(8,22),pady=(0,18))

    def _build_eval_tab(self)->None:
        """Build Evaluation benchmark tab."""
        toast_cb=getattr(self._app(),"toast",None)
        show_toast=toast_cb.show if toast_cb is not None else None
        self.eval_tab=EvaluationTab(
            self,
            app_state=self._app_state(),
            scheduler=self._scheduler(),
            on_toast=show_toast,
        )

    def set_tab(self,tab_key:str)->None:
        """Switch active Insights explainer tab."""
        self._ensure_tab(tab_key)
        self._active_tab=tab_key
        for k,btn in self.tab_btns.items():
            btn.set_variant("accent" if k==tab_key else "ghost")
        for frame in (self._bkt_frame,self._forget_frame,self._thompson_frame,self.eval_tab):
            if frame is not None:
                frame.grid_forget()
        if tab_key=="bkt" and self._bkt_frame is not None:
            self._bkt_frame.grid(row=1,column=0,sticky="nsew")
            self.bkt_chart.mark_dirty_and_redraw()
        elif tab_key=="forgetting" and self._forget_frame is not None and self.forget_chart is not None:
            self._forget_frame.grid(row=1,column=0,sticky="nsew")
            self.forget_chart.mark_dirty_and_redraw()
        elif tab_key=="thompson" and self._thompson_frame is not None and self.thompson_chart is not None:
            self._thompson_frame.grid(row=1,column=0,sticky="nsew")
            self.thompson_chart.mark_dirty_and_redraw()
        elif self.eval_tab is not None:
            self.eval_tab.grid(row=1,column=0,sticky="nsew")
            self.eval_tab.mark_dirty_and_redraw()

    def _on_bkt_slider(self,key:str)->None:
        """Update BKT slider readout and live posterior curve."""
        mapping={
            "p_init":self._p_init_var,
            "p_learn":self._p_learn_var,
            "p_guess":self._p_guess_var,
            "p_slip":self._p_slip_var,
        }
        self._bkt_val_labels[key].configure(text=f"{mapping[key].get():.2f}")
        self.bkt_chart.mark_dirty_and_redraw()

    def _toggle_seq(self,idx:int)->None:
        """Flip correct/wrong chip in the BKT sequence and update curve."""
        self._seq[idx]=not self._seq[idx]
        val=self._seq[idx]
        self._seq_btns[idx].configure(text="✓" if val else "✕")
        self._seq_btns[idx].set_variant("accent" if val else "danger")
        self.bkt_chart.mark_dirty_and_redraw()

    def _on_hl_changed(self,value:float)->None:
        """Update half-life readout and retention curves."""
        hl=round(float(value)*2.0)/2.0
        self._hl_var.set(hl)
        self._hl_lbl.configure(text=f"{hl:.1f} days")
        nxt=update_half_life(hl,correct=True,confidence=0.85)
        self._hl_growth_lbl.configure(text=f"After one confident recall: {hl:.1f}d -> {nxt:.1f}d")
        self.forget_chart.mark_dirty_and_redraw()

    def _simulate_correct_review(self)->None:
        """Apply update_half_life(hl, True, 0.85) to the slider."""
        cur=float(self._hl_var.get())
        nxt=round(update_half_life(cur,correct=True,confidence=0.85)*2.0)/2.0
        self._on_hl_changed(min(30.0,nxt))

    def _draw_bkt_chart(self,fig:Figure,mode:str)->None:
        """Plot live BKT mastery curve across the toggled answer sequence."""
        ax=fig.add_subplot(111)
        surf=pick(SURFACE,mode)
        txt=pick(TEXT,mode)
        border=pick(BORDER,mode)
        ax.set_facecolor(surf)
        params=BktParams(
            p_init=float(self._p_init_var.get()),
            p_learn=float(self._p_learn_var.get()),
            p_guess=float(self._p_guess_var.get()),
            p_slip=float(self._p_slip_var.get()),
        )
        p=params.p_init
        vals=[p]
        for obs in self._seq:
            p=bkt_update(p,obs,params)
            vals.append(p)
        xs=list(range(len(vals)))
        ax.plot(xs,vals,color=pick(ACCENT,mode),linewidth=2.2,marker="o",markersize=5)
        ok_x=[i for i,obs in enumerate(self._seq,start=1) if obs]
        bad_x=[i for i,obs in enumerate(self._seq,start=1) if not obs]
        if ok_x:
            ax.scatter(ok_x,[vals[i] for i in ok_x],color=pick(SUCCESS,mode),zorder=5,s=42)
        if bad_x:
            ax.scatter(bad_x,[vals[i] for i in bad_x],color=pick(DANGER,mode),zorder=5,s=42)
        ax.axhline(0.6,color=pick(WARNING,mode),linestyle="--",linewidth=1.1,label="Unlock threshold (0.60)")
        ax.set_ylim(0,1.05)
        ax.set_xticks(xs)
        ax.set_xticklabels(["Init"]+[f"Q{i}" for i in range(1,len(vals))])
        ax.tick_params(colors=txt,labelsize=8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        ax.legend(frameon=False,fontsize=8,labelcolor=txt)
        fig.subplots_adjust(left=0.11,right=0.96,top=0.93,bottom=0.16)

    def _draw_forget_chart(self,fig:Figure,mode:str)->None:
        """Plot current half-life retention curve alongside post-review growth curve."""
        ax=fig.add_subplot(111)
        ax.set_facecolor(pick(SURFACE,mode))
        hl=float(self._hl_var.get())
        hl_next=update_half_life(hl,correct=True,confidence=0.85)
        days=list(range(31))
        y1=[retention(float(d),hl) for d in days]
        y2=[retention(float(d),hl_next) for d in days]
        ax.plot(days,y1,color=pick(ACCENT2,mode),linewidth=2.2,label=f"Current (t1/2={hl:.1f}d)")
        ax.plot(days,y2,color=pick(SUCCESS,mode),linewidth=2.0,linestyle="--",label=f"After review (t1/2={hl_next:.1f}d)")
        ax.axhline(0.7,color=pick(WARNING,mode),linestyle=":",linewidth=1.1,label="70% target")
        ax.set_ylim(0,1.05)
        ax.set_xlabel("Days since practice",color=pick(MUTED,mode),fontsize=8)
        ax.tick_params(colors=pick(TEXT,mode),labelsize=8)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        ax.legend(frameon=False,fontsize=8,labelcolor=pick(TEXT,mode))
        fig.subplots_adjust(left=0.11,right=0.96,top=0.93,bottom=0.18)

    def _load_thompson_topics(self)->None:
        """Populate unlocked/top candidate topics and hits/misses from AnalyticsService."""
        sess=self._session()
        user=sess.current_user if sess is not None else None
        cid=sess.current_course_id if sess is not None else None
        if user is not None and cid is not None:
            rows=sess.analytics.mastery_by_topic(user.id,cid)
            if rows:
                items=[]
                for r in sorted(rows,key=lambda x:float(x["effective_mastery"]))[:5]:
                    att=int(r["attempts"])
                    eff=float(r["effective_mastery"])
                    hits=int(round(att*eff))
                    misses=max(0,att-hits)
                    items.append(
                        {
                            "topic_id":int(r["topic_id"]),
                            "name":str(r["name"]),
                            "weight":float(r["weight"]),
                            "eff":eff,
                            "hits":hits,
                            "misses":misses,
                        }
                    )
                self._thompson_topics=items
                return
        self._thompson_topics=[
            {"topic_id":1,"name":"A* Search","weight":8.0,"eff":0.35,"hits":2,"misses":4},
            {"topic_id":2,"name":"CSP Backtracking","weight":6.0,"eff":0.55,"hits":3,"misses":2},
            {"topic_id":3,"name":"Bayes Rule","weight":7.0,"eff":0.25,"hits":1,"misses":5},
            {"topic_id":4,"name":"HMM Filtering","weight":6.0,"eff":0.72,"hits":6,"misses":2},
        ]

    def _draw_thompson_sample(self)->None:
        """Draw one seeded Thompson Sampling pick and explain the winner."""
        self._sample_seed+=1
        self._load_thompson_topics()
        sel=ThompsonSelector(seed=self._sample_seed)
        tids=[int(t["topic_id"]) for t in self._thompson_topics]
        effs={int(t["topic_id"]):float(t["eff"]) for t in self._thompson_topics}
        weights={int(t["topic_id"]):float(t["weight"]) for t in self._thompson_topics}
        stats={int(t["topic_id"]):(int(t["hits"]),int(t["misses"])) for t in self._thompson_topics}
        picked=sel.select(tids,effs,weights=weights,stats=stats)
        row=next((t for t in self._thompson_topics if int(t["topic_id"])==picked),self._thompson_topics[0])
        self._last_sample_msg=(
            f"Picked '{row['name']}' (effective mastery {row['eff']:.2f}, weight {row['weight']:g}, "
            f"Beta({1+row['misses']},{1+row['hits']})). Weak high-weight topics with fewer hits score highest."
        )
        self._sample_lbl.configure(text=self._last_sample_msg)

    def _draw_thompson_chart(self,fig:Figure,mode:str)->None:
        """Plot Beta(1+misses, 1+hits) density curves for candidate topics."""
        self._load_thompson_topics()
        ax=fig.add_subplot(111)
        ax.set_facecolor(pick(SURFACE,mode))
        xs=linspace(0.02,0.98,90)
        colors=(pick(ACCENT,mode),pick(ACCENT2,mode),pick(GOLD,mode),pick(SUCCESS,mode),pick(DANGER,mode))
        for idx,t in enumerate(self._thompson_topics):
            alpha=float(1+int(t["misses"]))
            beta=float(1+int(t["hits"]))
            ys=_beta_pdf(xs,alpha,beta)
            label=f"{str(t['name'])[:16]} (a={int(alpha)},b={int(beta)})"
            ax.plot(xs,ys,color=colors[idx%len(colors)],linewidth=2.0,label=label)
        ax.set_xlabel("Sampled weakness probability",color=pick(MUTED,mode),fontsize=8)
        ax.tick_params(colors=pick(TEXT,mode),labelsize=8)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        ax.legend(frameon=False,fontsize=7,labelcolor=pick(TEXT,mode))
        fig.subplots_adjust(left=0.11,right=0.96,top=0.93,bottom=0.18)

    def _on_theme_changed(self,_mode:str)->None:
        """Redraw active Insights Matplotlib chart on theme switch."""
        if self._active_tab=="bkt":
            self.bkt_chart.mark_dirty_and_redraw()
        elif self._active_tab=="forgetting" and self.forget_chart is not None:
            self.forget_chart.mark_dirty_and_redraw()
        elif self._active_tab=="thompson" and self.thompson_chart is not None:
            self.thompson_chart.mark_dirty_and_redraw()
        elif self.eval_tab is not None:
            self.eval_tab.mark_dirty_and_redraw()

    def _mark_stale(self)->None:
        """Mark Insights data stale and refresh immediately if visible."""
        self._dirty_data=True
        try:
            if self.winfo_exists() and self.winfo_ismapped():
                self.refresh()
        except TclError:
            pass

    def refresh(self)->None:
        """Refresh active BKT summary and Thompson curves from Session."""
        self._dirty_data=False
        sess=self._session()
        params=getattr(sess.practice,"_params",DEFAULT_BKT) if sess is not None else DEFAULT_BKT
        self._active_params_lbl.configure(
            text=f"Active BKT: init={params.p_init:.2f}, learn={params.p_learn:.2f}, guess={params.p_guess:.2f}, slip={params.p_slip:.2f}"
        )
        if self._active_tab=="thompson":
            self.thompson_chart.mark_dirty_and_redraw()

    def on_show(self)->None:
        """Refresh stale data and schedule active tab chart redraw after paint."""
        if self._dirty_data:
            self.refresh()
        chart=self.bkt_chart if self._active_tab=="bkt" else (self.forget_chart if self._active_tab=="forgetting" else (self.thompson_chart if self._active_tab=="thompson" else self.eval_tab))
        sched=self._scheduler()
        if sched is not None:
            sched.schedule(1,chart.redraw_if_dirty)
        else:
            chart.redraw_if_dirty()

    def dispose(self)->None:
        """Unsubscribe observers and dispose chart resize timers."""
        sched=self._scheduler()
        if self._tab_build_job is not None and sched is not None:
            sched.cancel(self._tab_build_job)
            self._tab_build_job=None
        self._tab_build_queue.clear()
        if self._chart_init_job is not None and sched is not None:
            sched.cancel(self._chart_init_job)
            self._chart_init_job=None
        self._chart_init_queue.clear()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        unregister_theme_listener(self._on_theme_changed)
        for chart in (self.bkt_chart,self.forget_chart,self.thompson_chart,self.eval_tab):
            if chart is not None:
                chart.dispose()
