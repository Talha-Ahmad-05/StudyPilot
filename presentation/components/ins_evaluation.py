"""Evaluation tab widget for Model Insights: cached runner, results tables, and Matplotlib charts."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel,CTkProgressBar
from matplotlib.figure import Figure
from numpy import arange
from presentation.animations import AfterScheduler,AppState
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dash_charts import ThemedChartCard
from presentation.components.scroll_frame import CanvasScrollFrame
from presentation.theme import ACCENT,ACCENT2,ACCENT2_TEXT,BORDER,FONTS,MUTED,pick,RADIUS_LG,RADIUS_MD,RAISED,SCRIM,SURFACE,TEXT
from queue import Empty,Queue
from service.evaluation import load_cached_evaluation,run_evaluation
from service.real_data import load_cached_real_evaluation,run_real_data_evaluation
from threading import Event,Thread
from tkinter import Canvas,Frame,TclError
from typing import Any

class EvaluationTab(CTkFrame):
    """Fourth Model Insights tab displaying offline simulation benchmarks and charts."""

    def __init__(
        self,
        master:Any,
        app_state:AppState|None=None,
        scheduler:AfterScheduler|None=None,
        on_toast:Callable[[str,str],None]|None=None,
    )->None:
        """Build Evaluation tab layout and load cached evaluation.json if present."""
        super().__init__(master,fg_color="transparent")
        self._app_state=app_state
        self._scheduler=scheduler
        self._on_toast=on_toast
        self._data:dict[str,Any]|None=None
        self._real_data:dict[str,Any]|None=None
        self._busy_overlay:Frame|None=None
        self._row_labels:dict[str,CTkLabel]={}
        self._real_queue:Queue[tuple[Any,...]]|None=None
        self._real_cancel:Event|None=None
        self._real_poll_job:str|None=None

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        self._build_toolbar()
        self._build_scroll_body()
        self.load_cached()

    def _build_toolbar(self)->None:
        """Build Run evaluation button, Last run timestamp, and verdict strip."""
        bar=Card(self)
        bar.grid(row=0,column=0,sticky="ew",padx=22,pady=(0,10))
        bar.grid_columnconfigure(1,weight=1)

        self.run_btn=HoverButton(
            bar,
            text="Run evaluation",
            command=self._start_evaluation,
            variant="accent",
            width=148,
            height=34,
            font=FONTS["small_bold"],
        )
        self.run_btn.grid(row=0,column=0,padx=(16,12),pady=12)

        meta=CTkFrame(bar,fg_color="transparent")
        meta.grid(row=0,column=1,sticky="ew",padx=(0,16),pady=10)
        meta.grid_columnconfigure(0,weight=1)
        self._last_run_lbl=CTkLabel(
            meta,
            text="Last run: not yet run",
            font=FONTS["mono_small"],
            text_color=ACCENT2_TEXT,
            anchor="w",
        )
        self._last_run_lbl.grid(row=0,column=0,sticky="w")
        self._verdict_lbl=CTkLabel(
            meta,
            text="Click 'Run evaluation' to benchmark BKT recovery, next-answer prediction, and Thompson selection.",
            font=FONTS["caption"],
            text_color=MUTED,
            anchor="w",
            wraplength=760,
            justify="left",
        )
        self._verdict_lbl.grid(row=1,column=0,sticky="w")

    def _build_scroll_body(self)->None:
        """Build scrollable grid of experiment tables, two charts, and interpretation notes."""
        self._scroll_frame=CanvasScrollFrame(self,bg_token=SURFACE,fill_viewport=True)
        self._scroll_frame.grid(row=1,column=0,sticky="nsew",padx=16,pady=(0,14))
        scroll=self._scroll_frame.content
        scroll.grid_columnconfigure(0,weight=1,uniform="evalcol")
        scroll.grid_columnconfigure(1,weight=1,uniform="evalcol")
        self._scroll_inner=scroll

        self._tables_card=Card(scroll)
        self._tables_card.grid(row=0,column=0,columnspan=2,sticky="ew",padx=6,pady=(0,10))
        self._tables_card.grid_columnconfigure(0,weight=1)
        self._tables_card.grid_columnconfigure(1,weight=1)
        self._tables_card.grid_columnconfigure(2,weight=1)
        self._build_tables(self._tables_card)

        self.recovery_chart=ThemedChartCard(
            scroll,
            title="Parameter Recovery (300 x 40)",
            subtitle="True vs. fitted BKT parameters on simulated single-skill sequences",
            draw_fn=self._draw_recovery_chart,
            app_state=self._app_state,
            scheduler=self._scheduler,
        )
        self.recovery_chart.grid(row=1,column=0,sticky="nsew",padx=(6,5),pady=(0,10))
        self.recovery_chart.configure(height=270)

        self.adaptive_chart=ThemedChartCard(
            scroll,
            title="Adaptive vs. Random Practice (200 Students)",
            subtitle="Mean true mastery trajectory over 60 steps on CS-272 graph",
            draw_fn=self._draw_adaptive_chart,
            app_state=self._app_state,
            scheduler=self._scheduler,
        )
        self.adaptive_chart.grid(row=1,column=1,sticky="nsew",padx=(5,6),pady=(0,10))
        self.adaptive_chart.configure(height=270)

        notes=Card(scroll)
        notes.grid(row=2,column=0,columnspan=2,sticky="ew",padx=6,pady=(0,6))
        notes.grid_columnconfigure(0,weight=1,uniform="evalnote")
        notes.grid_columnconfigure(1,weight=1,uniform="evalnote")

        left_n=CTkFrame(notes,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        left_n.grid(row=0,column=0,sticky="nsew",padx=(14,6),pady=12)
        CTkLabel(left_n,text="What this shows",font=FONTS["small_bold"],text_color=TEXT,anchor="w").pack(anchor="w",padx=12,pady=(10,4))
        CTkLabel(
            left_n,
            text=(
                "1) Coarse-grid MLE recovers all four BKT parameters closely on simulated sequences.\n"
                "2) Updating mastery sequentially improves held-out next-answer AUC and log loss over constant/running baselines.\n"
                "3) Prerequisite-gated Thompson Sampling focuses practice on weak unlocked topics instead of random review."
            ),
            font=FONTS["caption"],
            text_color=MUTED,
            justify="left",
            wraplength=460,
            anchor="w",
        ).pack(fill="x",padx=12,pady=(0,10))

        right_n=CTkFrame(notes,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        right_n.grid(row=0,column=1,sticky="nsew",padx=(6,14),pady=12)
        CTkLabel(right_n,text="Limitations",font=FONTS["small_bold"],text_color=TEXT,anchor="w").pack(anchor="w",padx=12,pady=(10,4))
        CTkLabel(
            right_n,
            text=(
                "All three benchmarks run on synthetic students generated from a simplified BKT/binary-skill model "
                "with fixed parameters and no real classroom logs. Real learners exhibit forgetting, item difficulty "
                "variation, and correlated skills not captured by single-skill simulation."
            ),
            font=FONTS["caption"],
            text_color=MUTED,
            justify="left",
            wraplength=460,
            anchor="w",
        ).pack(fill="x",padx=12,pady=(0,10))

        self._build_real_section(scroll)

    def _build_real_section(self,scroll:Frame)->None:
        """Build Real-Data Evaluation runner, per-dataset table, AUC chart, and notes."""
        card=Card(scroll)
        card.grid(row=3,column=0,columnspan=2,sticky="ew",padx=6,pady=(4,8))
        card.grid_columnconfigure(0,weight=1,uniform="realcol")
        card.grid_columnconfigure(1,weight=1,uniform="realcol")

        head=CTkFrame(card,fg_color="transparent")
        head.grid(row=0,column=0,columnspan=2,sticky="ew",padx=14,pady=(12,6))
        head.grid_columnconfigure(0,weight=1)
        CTkLabel(head,text="Real Data",font=FONTS["h2"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        CTkLabel(
            head,
            text="Benchmark BKT on real student logs in data/datasets/ (ASSISTments 2009/2015, Statics 2011)",
            font=FONTS["caption"],
            text_color=MUTED,
            anchor="w",
        ).grid(row=1,column=0,sticky="w")

        btns=CTkFrame(head,fg_color="transparent")
        btns.grid(row=0,column=1,rowspan=2,sticky="e")
        self.real_run_btn=HoverButton(
            btns,
            text="Run on real data",
            command=self._start_real_evaluation,
            variant="accent",
            width=150,
            height=34,
            font=FONTS["small_bold"],
        )
        self.real_run_btn.grid(row=0,column=0,padx=(0,8))
        self.real_cancel_btn=HoverButton(
            btns,
            text="Cancel",
            command=self._cancel_real_evaluation,
            variant="secondary",
            width=86,
            height=34,
            state="disabled",
            font=FONTS["small_bold"],
        )
        self.real_cancel_btn.grid(row=0,column=1)

        prog_wrap=CTkFrame(card,fg_color="transparent")
        prog_wrap.grid(row=1,column=0,columnspan=2,sticky="ew",padx=14,pady=(0,8))
        prog_wrap.grid_columnconfigure(0,weight=1)
        self._real_prog_bar=CTkProgressBar(prog_wrap,height=7,fg_color=RAISED,progress_color=ACCENT)
        self._real_prog_bar.set(0.0)
        self._real_prog_bar.grid(row=0,column=0,sticky="ew")
        self._real_status_lbl=CTkLabel(
            prog_wrap,
            text="No cached real-data report yet. Place CSV datasets in data/datasets/ and click 'Run on real data'.",
            font=FONTS["caption"],
            text_color=MUTED,
            anchor="w",
        )
        self._real_status_lbl.grid(row=1,column=0,sticky="w",pady=(4,0))

        self._real_table_box=CTkFrame(card,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        self._real_table_box.grid(row=2,column=0,sticky="nsew",padx=(14,6),pady=(0,10))
        self._real_table_box.grid_columnconfigure(0,weight=1)
        self._real_table_lbl=CTkLabel(
            self._real_table_box,
            text="Results per dataset will appear here after running.",
            font=FONTS["mono_small"],
            text_color=MUTED,
            justify="left",
            anchor="nw",
            wraplength=440,
        )
        self._real_table_lbl.grid(row=0,column=0,sticky="nw",padx=12,pady=10)

        self.real_chart=ThemedChartCard(
            card,
            title="Real-Data AUC by Model & Dataset",
            subtitle="Held-out student prediction ROC AUC (predict before update)",
            draw_fn=self._draw_real_chart,
            app_state=self._app_state,
            scheduler=self._scheduler,
        )
        self.real_chart.grid(row=2,column=1,sticky="nsew",padx=(6,14),pady=(0,10))
        self.real_chart.configure(height=250)

        real_notes=CTkFrame(card,fg_color="transparent")
        real_notes.grid(row=3,column=0,columnspan=2,sticky="ew",padx=14,pady=(0,12))
        real_notes.grid_columnconfigure(0,weight=1,uniform="rnote")
        real_notes.grid_columnconfigure(1,weight=1,uniform="rnote")

        r_left=CTkFrame(real_notes,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        r_left.grid(row=0,column=0,sticky="nsew",padx=(0,6))
        CTkLabel(r_left,text="What this shows",font=FONTS["small_bold"],text_color=TEXT,anchor="w").pack(anchor="w",padx=12,pady=(8,2))
        CTkLabel(
            r_left,
            text=(
                "Per-skill BKT fitted strictly on training students predicts held-out answers before each update, "
                "allowing direct comparison of ROC AUC and log loss against global mean, per-skill mean, and "
                "student running accuracy baselines, plus cross-dataset parameter transfer."
            ),
            font=FONTS["caption"],
            text_color=MUTED,
            justify="left",
            wraplength=450,
            anchor="w",
        ).pack(fill="x",padx=12,pady=(0,10))

        r_right=CTkFrame(real_notes,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        r_right.grid(row=0,column=1,sticky="nsew",padx=(6,0))
        CTkLabel(r_right,text="Limitations",font=FONTS["small_bold"],text_color=TEXT,anchor="w").pack(anchor="w",padx=12,pady=(8,2))
        CTkLabel(
            r_right,
            text=(
                "External benchmarks come from school math (ASSISTments) and university statics (OLI Statics) "
                "logs rather than CS-272 coursework, and standard BKT assumes one skill per question without "
                "item-difficulty or forgetting parameters during fitting."
            ),
            font=FONTS["caption"],
            text_color=MUTED,
            justify="left",
            wraplength=450,
            anchor="w",
        ).pack(fill="x",padx=12,pady=(0,10))

    def _build_tables(self,parent:Card)->None:
        """Build 3 compact summary tables inside the results card."""
        specs=(
            (0,"Exp A: Parameter Recovery",(
                ("a_init","p_init (true / fit / err)"),
                ("a_learn","p_learn (true / fit / err)"),
                ("a_guess","p_guess (true / fit / err)"),
                ("a_slip","p_slip (true / fit / err)"),
            )),
            (1,"Exp B: Next-Answer (70/30)",(
                ("b_bkt","BKT (Acc / AUC / LL)"),
                ("b_glob","Global Const (Acc / AUC / LL)"),
                ("b_run","Running Acc (Acc / AUC / LL)"),
                ("b_n","Held-out predictions"),
            )),
            (2,"Exp C: Adaptive vs. Random",(
                ("c_adapt","Adaptive final / 80% steps"),
                ("c_rand","Random final / 80% steps"),
                ("c_diff","Paired diff (95% CI)"),
                ("c_reach","Reached 80% (Adapt / Rand)"),
            )),
        )
        for col,heading,rows in specs:
            box=CTkFrame(parent,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
            box.grid(row=0,column=col,sticky="nsew",padx=(14 if col==0 else 6,14 if col==2 else 6),pady=12)
            box.grid_columnconfigure(1,weight=1)
            CTkLabel(box,text=heading,font=FONTS["small_bold"],text_color=ACCENT,anchor="w").grid(
                row=0,column=0,columnspan=2,sticky="w",padx=12,pady=(10,6)
            )
            for r_idx,(key,label) in enumerate(rows,start=1):
                CTkLabel(box,text=label,font=FONTS["caption"],text_color=MUTED,anchor="w").grid(
                    row=r_idx,column=0,sticky="w",padx=(12,6),pady=(2,8 if r_idx==len(rows) else 2)
                )
                val_lbl=CTkLabel(box,text="-",font=FONTS["mono_small"],text_color=TEXT,anchor="e")
                val_lbl.grid(row=r_idx,column=1,sticky="e",padx=(6,12),pady=(2,8 if r_idx==len(rows) else 2))
                self._row_labels[key]=val_lbl

    def load_cached(self)->None:
        """Load cached simulated and real-data evaluation JSONs if available."""
        cached=load_cached_evaluation()
        if cached is not None:
            self._apply_data(cached)
        cached_real=load_cached_real_evaluation()
        if cached_real is not None:
            self._apply_real_data(cached_real)

    def _start_evaluation(self)->None:
        """Show non-blocking busy overlay and execute evaluation on the next tick."""
        if self._busy_overlay is not None:
            return
        try:
            top=self.winfo_toplevel()
            scrim=Frame(top,bg=pick(SCRIM),bd=0,highlightthickness=0)
            scrim.place(x=0,y=0,relwidth=1.0,relheight=1.0)
            scrim.lift()
            box=CTkFrame(scrim,fg_color=SURFACE,border_color=BORDER,border_width=1,corner_radius=RADIUS_LG,width=320,height=104)
            box.place(relx=0.5,rely=0.5,anchor="center")
            box.pack_propagate(False)
            CTkLabel(box,text="Running evaluation...",font=FONTS["h2"],text_color=TEXT).pack(pady=(22,4))
            CTkLabel(box,text="Simulating 300 + 200 students (seed 42)",font=FONTS["caption"],text_color=MUTED).pack()
            self._busy_overlay=scrim
        except TclError:
            self._busy_overlay=None

        if self._scheduler is not None:
            self._scheduler.schedule(30,self._execute_evaluation)
        else:
            self._execute_evaluation()

    def _execute_evaluation(self)->None:
        """Run evaluation suite, cache result, update tables/charts, and clear busy overlay."""
        try:
            result=run_evaluation(seed=42)
            self._apply_data(result)
            if self._on_toast is not None:
                self._on_toast(f"Evaluation completed in {result['runtime_seconds']:.2f}s.","success")
        finally:
            if self._busy_overlay is not None:
                try:
                    self._busy_overlay.destroy()
                except TclError:
                    pass
                self._busy_overlay=None

    def _apply_data(self,data:dict[str,Any])->None:
        """Populate labels, tables, and charts from evaluation dict."""
        self._data=data
        ts=str(data.get("generated_at","-"))
        rt=float(data.get("runtime_seconds",0.0))
        self._last_run_lbl.configure(text=f"Last run: {ts} ({rt:.2f}s, seed={data.get('seed',42)})")

        rec=data.get("parameter_recovery",{})
        t_d=rec.get("true",{})
        f_d=rec.get("fitted",{})
        e_d=rec.get("abs_error",{})
        for k,rkey in (("p_init","a_init"),("p_learn","a_learn"),("p_guess","a_guess"),("p_slip","a_slip")):
            if k in t_d and k in f_d and k in e_d:
                self._row_labels[rkey].configure(text=f"{t_d[k]:.2f} / {f_d[k]:.2f} / {e_d[k]:.2f}")

        pred=data.get("next_answer_prediction",{})
        mods=pred.get("models",{})
        for mkey,rkey in (("bkt","b_bkt"),("global_constant","b_glob"),("student_running_accuracy","b_run")):
            m=mods.get(mkey,{})
            if m:
                self._row_labels[rkey].configure(text=f"{m['accuracy']:.3f} / {m['auc']:.3f} / {m['log_loss']:.3f}")
        self._row_labels["b_n"].configure(text=str(pred.get("n_predictions","-")))

        adv=data.get("adaptive_vs_random",{})
        ad=adv.get("adaptive",{})
        rn=adv.get("random",{})
        ad_st=f"{ad['mean_steps_to_80pct']:.1f}" if ad.get("mean_steps_to_80pct") is not None else "n/a"
        rn_st=f"{rn['mean_steps_to_80pct']:.1f}" if rn.get("mean_steps_to_80pct") is not None else "n/a"
        if ad:
            self._row_labels["c_adapt"].configure(text=f"{ad['mean_final_true_mastery']:.3f} / {ad_st}")
        if rn:
            self._row_labels["c_rand"].configure(text=f"{rn['mean_final_true_mastery']:.3f} / {rn_st}")
        ci=adv.get("bootstrap_ci_95",[0.0,0.0])
        if "paired_mean_diff" in adv:
            self._row_labels["c_diff"].configure(text=f"{adv['paired_mean_diff']:+.3f} [{ci[0]:+.3f},{ci[1]:+.3f}]")
        if ad and rn:
            self._row_labels["c_reach"].configure(text=f"{ad.get('students_reaching_80pct',0)} / {rn.get('students_reaching_80pct',0)}")
        self._verdict_lbl.configure(text=str(adv.get("verdict","")))

        self.recovery_chart.mark_dirty_and_redraw()
        self.adaptive_chart.mark_dirty_and_redraw()

    def _draw_recovery_chart(self,fig:Figure,mode:str)->None:
        """Render grouped bar chart comparing true vs. fitted BKT parameters."""
        ax=fig.add_subplot(111)
        ax.set_facecolor(pick(SURFACE,mode))
        keys=("p_init","p_learn","p_guess","p_slip")
        if self._data and "parameter_recovery" in self._data:
            rec=self._data["parameter_recovery"]
            true_vals=[float(rec["true"].get(k,0.0)) for k in keys]
            fit_vals=[float(rec["fitted"].get(k,0.0)) for k in keys]
            xs=arange(len(keys))
            w=0.34
            ax.bar(xs-w/2,true_vals,width=w,color=pick(ACCENT,mode),label="True")
            ax.bar(xs+w/2,fit_vals,width=w,color=pick(ACCENT2,mode),label="Fitted")
            ax.set_xticks(xs)
            ax.set_xticklabels(["init","learn","guess","slip"],fontsize=8)
            ax.set_ylim(0.0,0.45)
            ax.legend(frameon=False,fontsize=8,labelcolor=pick(TEXT,mode))
        else:
            ax.text(0.5,0.5,"Run evaluation to view parameter recovery",ha="center",va="center",color=pick(MUTED,mode),fontsize=9,transform=ax.transAxes)
        ax.tick_params(colors=pick(TEXT,mode),labelsize=8)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(axis="y",color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        fig.subplots_adjust(left=0.13,right=0.96,top=0.92,bottom=0.16)

    def _draw_adaptive_chart(self,fig:Figure,mode:str)->None:
        """Render mean true mastery curves over 60 steps for adaptive vs. random."""
        ax=fig.add_subplot(111)
        ax.set_facecolor(pick(SURFACE,mode))
        if self._data and "adaptive_vs_random" in self._data:
            adv=self._data["adaptive_vs_random"]
            ac=adv.get("adaptive_curve",[])
            rc=adv.get("random_curve",[])
            xs=list(range(1,len(ac)+1))
            ax.plot(xs,ac,color=pick(ACCENT,mode),linewidth=2.2,label="Adaptive (Thompson)")
            ax.plot(xs,rc,color=pick(MUTED,mode),linewidth=1.8,linestyle="--",label="Random")
            ax.set_xlabel("Practice step",color=pick(MUTED,mode),fontsize=8)
            ax.set_ylabel("Mean true mastery",color=pick(MUTED,mode),fontsize=8)
            ax.set_ylim(0.15,0.85)
            ax.legend(frameon=False,fontsize=8,labelcolor=pick(TEXT,mode))
        else:
            ax.text(0.5,0.5,"Run evaluation to view mastery trajectories",ha="center",va="center",color=pick(MUTED,mode),fontsize=9,transform=ax.transAxes)
        ax.tick_params(colors=pick(TEXT,mode),labelsize=8)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        fig.subplots_adjust(left=0.13,right=0.96,top=0.92,bottom=0.18)

    def _start_real_evaluation(self)->None:
        """Launch real-data evaluation in a daemon thread and poll via after(100)."""
        if self._real_poll_job is not None:
            return
        self._real_cancel=Event()
        self._real_queue=Queue()
        self.real_run_btn.configure(state="disabled")
        self.real_cancel_btn.configure(state="normal")
        self._real_prog_bar.set(0.05)
        self._real_status_lbl.configure(text="Starting real-data evaluation...")

        q=self._real_queue
        ev=self._real_cancel

        def _worker()->None:
            try:
                res=run_real_data_evaluation(
                    timeout_seconds=240.0,
                    cancel_event=ev,
                    progress_cb=lambda f,m:q.put(("progress",f,m)),
                )
                q.put(("done",res))
            except Exception as exc:
                q.put(("error",str(exc)))

        Thread(target=_worker,daemon=True).start()
        self._real_poll_job=self.after(100,self._poll_real_queue)

    def _cancel_real_evaluation(self)->None:
        """Signal background real-data worker to stop."""
        if self._real_cancel is not None:
            self._real_cancel.set()
            self._real_status_lbl.configure(text="Cancelling real-data evaluation...")

    def _poll_real_queue(self)->None:
        """Drain background real-data progress/completion messages via after(100)."""
        self._real_poll_job=None
        if self._real_queue is None:
            return
        finished=False
        while True:
            try:
                msg=self._real_queue.get_nowait()
            except Empty:
                break
            kind=msg[0]
            if kind=="progress":
                self._real_prog_bar.set(float(msg[1]))
                self._real_status_lbl.configure(text=str(msg[2]))
            elif kind=="done":
                finished=True
                res=msg[1]
                self._apply_real_data(res)
                if self._on_toast is not None:
                    if res.get("datasets"):
                        self._on_toast(f"Real-data evaluation finished in {res['runtime_seconds']:.2f}s.","success")
                    else:
                        self._on_toast("No matching CSV datasets found in data/datasets/.","warning")
            elif kind=="error":
                finished=True
                self._real_prog_bar.set(0.0)
                self._real_status_lbl.configure(text=str(msg[1]))
                if self._on_toast is not None:
                    self._on_toast(str(msg[1]),"error")

        if finished:
            self.real_run_btn.configure(state="normal")
            self.real_cancel_btn.configure(state="disabled")
            self._real_queue=None
            self._real_cancel=None
        else:
            try:
                if self.winfo_exists():
                    self._real_poll_job=self.after(100,self._poll_real_queue)
            except TclError:
                pass

    def _apply_real_data(self,data:dict[str,Any])->None:
        """Render per-dataset metrics table, cross-dataset summary, and AUC chart."""
        self._real_data=data
        ts=str(data.get("generated_at","-"))
        rt=float(data.get("runtime_seconds",0.0))
        ds_list=data.get("datasets",[])
        skipped=data.get("skipped",[])
        self._real_prog_bar.set(1.0 if ds_list else 0.0)
        self._real_status_lbl.configure(
            text=f"Last real-data run: {ts} ({rt:.2f}s, {len(ds_list)} datasets, {len(skipped)} skipped)"
        )
        if not ds_list:
            skip_note=""
            if skipped:
                skip_note="\nSkipped: "+", ".join(str(s["file"]) for s in skipped)
            self._real_table_lbl.configure(
                text=f"No matching datasets found in data/datasets/.{skip_note}"
            )
        else:
            lines:list[str]=[]
            for d in ds_list:
                m=d["models"]
                lines.append(
                    f"{d['name']} ({d['n_rows']} rows, {d['skills_evaluated']} skills, BKT>mean {d['skills_bkt_beats_skill_mean']}/{d['skills_evaluated']})\n"
                    f"  BKT: Acc {m['bkt']['accuracy']:.3f} | AUC {m['bkt']['auc']:.3f} | LL {m['bkt']['log_loss']:.3f}\n"
                    f"  SkillMean AUC {m['per_skill_mean']['auc']:.3f} | RunAcc AUC {m['student_running_accuracy']['auc']:.3f} | Global AUC {m['global_mean']['auc']:.3f}"
                )
            for cr in data.get("cross_dataset",[]):
                lines.append(f"Cross {cr['source']} -> {cr['target']}: AUC {cr['auc']:.3f}, LL {cr['log_loss']:.3f}")
            self._real_table_lbl.configure(text="\n".join(lines),text_color=TEXT)
        self.real_chart.mark_dirty_and_redraw()

    def _draw_real_chart(self,fig:Figure,mode:str)->None:
        """Render grouped ROC AUC bar chart by model and dataset."""
        ax=fig.add_subplot(111)
        ax.set_facecolor(pick(SURFACE,mode))
        ds_list=self._real_data.get("datasets",[]) if self._real_data else []
        if ds_list:
            xs=arange(len(ds_list))
            w=0.22
            bkt_auc=[float(d["models"]["bkt"]["auc"]) for d in ds_list]
            run_auc=[float(d["models"]["student_running_accuracy"]["auc"]) for d in ds_list]
            sk_auc=[float(d["models"]["per_skill_mean"]["auc"]) for d in ds_list]
            ax.bar(xs-w,bkt_auc,width=w,color=pick(ACCENT,mode),label="BKT")
            ax.bar(xs,run_auc,width=w,color=pick(ACCENT2,mode),label="RunAcc")
            ax.bar(xs+w,sk_auc,width=w,color=pick(MUTED,mode),label="SkillMean")
            ax.set_xticks(xs)
            ax.set_xticklabels([str(d["name"])[:14] for d in ds_list],fontsize=8)
            ax.set_ylim(0.4,1.0)
            ax.legend(frameon=False,fontsize=8,labelcolor=pick(TEXT,mode))
        else:
            ax.text(0.5,0.5,"Run on real data to plot AUC by dataset",ha="center",va="center",color=pick(MUTED,mode),fontsize=9,transform=ax.transAxes)
        ax.tick_params(colors=pick(TEXT,mode),labelsize=8)
        border=pick(BORDER,mode)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(border)
        ax.spines["bottom"].set_color(border)
        ax.grid(axis="y",color=border,linestyle="--",linewidth=0.5,alpha=0.5)
        fig.subplots_adjust(left=0.13,right=0.96,top=0.92,bottom=0.18)

    def redraw_if_dirty(self)->None:
        """Redraw evaluation charts if marked stale."""
        self.recovery_chart.redraw_if_dirty()
        self.adaptive_chart.redraw_if_dirty()
        self.real_chart.redraw_if_dirty()

    def mark_dirty_and_redraw(self)->None:
        """Force evaluation chart redraw on theme switch."""
        self.recovery_chart.mark_dirty_and_redraw()
        self.adaptive_chart.mark_dirty_and_redraw()
        self.real_chart.mark_dirty_and_redraw()

    def dispose(self)->None:
        """Clean up chart resize timers, background worker, and busy overlay."""
        if self._real_cancel is not None:
            self._real_cancel.set()
        if self._real_poll_job is not None:
            try:
                self.after_cancel(self._real_poll_job)
            except TclError:
                pass
            self._real_poll_job=None
        if self._busy_overlay is not None:
            try:
                self._busy_overlay.destroy()
            except TclError:
                pass
            self._busy_overlay=None
        self.recovery_chart.dispose()
        self.adaptive_chart.dispose()
        self.real_chart.dispose()
        self._scroll_frame.dispose()
