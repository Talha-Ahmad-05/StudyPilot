"""Aurora Study Bento Grid Home page with cached Pillow gradients and Canvas gauges."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from datetime import datetime
from PIL import ImageTk
from presentation.animations import AfterScheduler,AppState
from presentation.clock import format_date
from presentation.components.button import HoverButton
from presentation.components.card import Card,QuickTile
from presentation.pages.base_page import BasePage
from presentation.theme import _make_gradient_pil,ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_GLOW,ACCENT_SOFT,BORDER,FONTS,GOLD,GOLD_SOFT,HEATMAP_EMPTY,HEATMAP_L1,HEATMAP_L2,HEATMAP_L3,HEATMAP_L4,HERO_GRADIENT,icon,icon_font,MUTED,pick,RADIUS_LG,RADIUS_MD,RADIUS_PILL,RADIUS_SM,RAISED,register_theme_listener,resolve_mode,SURFACE,TEXT,unregister_theme_listener
from tkinter import Canvas,TclError
from typing import Any

RESIZE_DEBOUNCE_MS=200

def _greeting_for_hour(hour:int,user_name:str)->str:
    """Return time-of-day greeting addressed to user_name."""
    if hour<12:
        period="Good morning"
    elif hour<17:
        period="Good afternoon"
    else:
        period="Good evening"
    return f"{period}, {user_name}"

class HomePage(BasePage):
    """Bento Grid landing workspace backed strictly by real repository counts."""

    def __init__(
        self,
        master:Any,
        on_navigate:Callable[[str],None],
        on_settings:Callable[[],None],
        fetch_overview:Callable[[],dict[str,int]],
        user_name:str="Guest",
        app_state:AppState|None=None,
        scheduler:AfterScheduler|None=None,
    )->None:
        """Create the Aurora Study Bento Grid Home page."""
        super().__init__(master,page_key="home")
        self._on_navigate=on_navigate
        self._on_settings=on_settings
        self._fetch_overview=fetch_overview
        self._user_name=user_name
        self._app_state=app_state
        self._scheduler=scheduler

        self._hero_size=(960,152)
        self._hero_rendered_size=(0,0)
        self._hero_grad_cache:dict[tuple[int,int,str],tuple[Any,str,str]]={}
        self._hero_photo:Any=None
        self._hero_last_key:tuple[int,int,str,int,int,int]|None=None

        self._ring_last_key:tuple[str,float,bool]|None=None
        self._heat_last_key:tuple[int,str,tuple[int,...]]|None=None
        self._heat_size=0
        self._heat_levels:list[int]=[]
        self._has_activity=False

        self._resize_job:str|None=None
        self._dirty_redraw=False
        self._dirty_data=True
        self._readiness_pct=0.0
        self._hero_stat_values={"courses":0,"topics":0,"events":0}
        self.quick_tiles:dict[str,QuickTile]={}
        self._plan_rows_cache:list[dict[str,Any]]=[]
        self._unsubs:list[Callable[[],None]]=[]

        self.grid_rowconfigure(1,weight=1)
        self.grid_rowconfigure(2,weight=1)
        self.grid_columnconfigure(0,weight=1)

        self._build_hero()
        self._build_mid_row()
        self._build_bottom_row()
        self._build_shortcuts_strip()

        register_theme_listener(self.on_theme_change)
        sess=getattr(self.winfo_toplevel(),"session",None)
        if sess is not None:
            self._unsubs=[
                sess.subscribe("login",lambda _u:self._mark_stale()),
                sess.subscribe("logout",lambda _p:self._mark_stale()),
                sess.subscribe("course_changed",lambda _c:self._mark_stale()),
                sess.subscribe("data_changed",lambda _d:self._mark_stale()),
            ]
        self.refresh_overview()
        self._draw_readiness_ring()
        self._draw_heatmap()

    def _is_resizing(self)->bool:
        """Return True while root window is actively resizing."""
        return bool(self._app_state is not None and self._app_state.resizing)

    def _build_hero(self)->None:
        """Build full-width Pillow violet-to-cyan gradient hero banner."""
        self._hero_card=CTkFrame(
            self,
            height=134,
            fg_color="transparent",
            corner_radius=RADIUS_LG,
        )
        self._hero_card.grid(row=0,column=0,sticky="ew",padx=22,pady=(10,8))
        self._hero_card.grid_propagate(False)
        self._hero_card.grid_columnconfigure(0,weight=1)
        self._hero_card.grid_rowconfigure(0,weight=1)

        self._hero_canvas=Canvas(self._hero_card,highlightthickness=0,bd=0,bg=pick(("#F6F4FF","#0D0B1E")))
        self._hero_canvas.place(x=0,y=0,relwidth=1.0,relheight=1.0)

        self.start_btn=HoverButton(
            self._hero_card,
            text=f"{icon('play')}  Start Studying",
            command=lambda:self._on_navigate("practice"),
            variant="hero_primary",
            height=36,
            width=160,
            corner_radius=RADIUS_SM,
            bg_color=("#5B3FE0","#4C31C7"),
            font=FONTS["body_semi"],
            tooltip_text="Begin adaptive practice",
        )
        self.start_btn.place(x=26,y=84)

        self.add_course_btn=HoverButton(
            self._hero_card,
            text=f"{icon('plus')}  Add a Course",
            command=lambda:self._on_navigate("curriculum"),
            variant="hero_secondary",
            height=36,
            width=152,
            corner_radius=RADIUS_SM,
            bg_color=("#4933B8","#3D28A3"),
            font=FONTS["body_semi"],
            tooltip_text="Manage courses and topics",
        )
        self.add_course_btn.place(x=200,y=84)

        self._hero_card.bind("<Configure>",self._on_hero_resize,add="+")
        self._render_hero_canvas()

    def _on_hero_resize(self,event:Any)->None:
        """Debounce hero redraws and skip until size changes by >= 8 px."""
        w=max(400,int(event.width))
        h=max(120,int(event.height))
        if abs(w-self._hero_size[0])<8 and abs(h-self._hero_size[1])<8:
            return
        self._hero_size=(w,h)
        if self._is_resizing():
            return
        self._schedule_deferred_redraw()

    def _schedule_deferred_redraw(self)->None:
        """Debounce Canvas redraws by 200 ms."""
        if self._scheduler is not None:
            if self._resize_job is not None:
                self._scheduler.cancel(self._resize_job)
            self._resize_job=self._scheduler.schedule(RESIZE_DEBOUNCE_MS,self._flush_deferred_redraw)
        else:
            if self._resize_job is not None:
                try:
                    self.after_cancel(self._resize_job)
                except TclError:
                    pass
            try:
                self._resize_job=self.after(RESIZE_DEBOUNCE_MS,self._flush_deferred_redraw)
            except TclError:
                pass

    def _flush_deferred_redraw(self)->None:
        """Render hero and heatmap after resize debounce settles."""
        self._resize_job=None
        if self._is_resizing():
            return
        self._render_hero_canvas()
        self._draw_heatmap()

    def _get_hero_gradient(self,w:int,h:int,mode:str)->tuple[Any,str,str]:
        """Return cached Pillow hero PhotoImage and button edge colors for (w,h,mode)."""
        key=(w,h,mode)
        cached=self._hero_grad_cache.get(key)
        if cached is not None:
            return cached
        if len(self._hero_grad_cache)>=4:
            self._hero_grad_cache.clear()
        mode_idx=0 if mode=="Light" else 1
        grad_pair=HERO_GRADIENT[mode_idx]
        pil_img=_make_gradient_pil(w,h,grad_pair[0],grad_pair[1],radius=RADIUS_LG,glow_alpha=36)

        def _sample(px_x:int,px_y:int)->str:
            rgb=pil_img.getpixel((max(0,min(w-1,px_x)),max(0,min(h-1,px_y))))
            return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

        photo=ImageTk.PhotoImage(pil_img)
        entry=(photo,_sample(107,117),_sample(276,117))
        self._hero_grad_cache[key]=entry
        return entry

    def _render_hero_canvas(self)->None:
        """Render cached hero gradient and real DB counts only when inputs changed."""
        try:
            if not self._hero_canvas.winfo_exists():
                return
            w,h=self._hero_size
            mode=resolve_mode()
            c_cnt=self._hero_stat_values["courses"]
            t_cnt=self._hero_stat_values["topics"]
            e_cnt=self._hero_stat_values["events"]
            render_key=(w,h,mode,c_cnt,t_cnt,e_cnt,self._user_name)
            if render_key==self._hero_last_key:
                return
            self._hero_last_key=render_key

            photo,btn1_bg,btn2_bg=self._get_hero_gradient(w,h,mode)
            self._hero_photo=photo

            cv=self._hero_canvas
            cv.configure(bg=pick(("#F6F4FF","#0D0B1E")))
            cv.delete("all")
            cv.create_image(0,0,image=self._hero_photo,anchor="nw")

            greeting=_greeting_for_hour(datetime.now().hour,self._user_name)
            cv.create_text(26,20,text=greeting,fill="#FFFFFF",font=("Segoe UI",22,"bold"),anchor="nw")
            cv.create_text(
                26,
                56,
                text="Adaptive exam preparation powered by BKT, forgetting curves, and CSP scheduling.",
                fill="#E8E4FF",
                font=("Segoe UI",11,"normal"),
                anchor="nw",
            )

            stats=(("COURSES",str(c_cnt)),("TOPICS",str(t_cnt)),("EVENTS",str(e_cnt)))
            pill_w=92
            pill_h=72
            gap=10
            start_x=w-26-(len(stats)*pill_w+(len(stats)-1)*gap)
            pill_y=(h-pill_h)//2
            if start_x>400:
                is_light=mode=="Light"
                pill_fill="#165C7A" if is_light else "#124260"
                pill_outline="#5CC4DE" if is_light else "#2E7B9C"
                for idx,(label,value) in enumerate(stats):
                    px=start_x+idx*(pill_w+gap)
                    self._round_rect(cv,px,pill_y,px+pill_w,pill_y+pill_h,12,fill=pill_fill,outline=pill_outline)
                    cv.create_text(px+pill_w//2,pill_y+26,text=value,fill="#FFFFFF",font=("Segoe UI",19,"bold"))
                    cv.create_text(px+pill_w//2,pill_y+52,text=label,fill="#CBEFF8",font=("Segoe UI",8,"bold"))

            self.start_btn.configure(bg_color=btn1_bg)
            self.add_course_btn.configure(bg_color=btn2_bg)
            self.start_btn.lift()
            self.add_course_btn.lift()
        except TclError:
            pass

    def _round_rect(self,cv:Canvas,x1:int,y1:int,x2:int,y2:int,r:int,fill:str,outline:str="")->None:
        """Draw a smooth rounded rectangle on a Tk Canvas."""
        pts=(
            x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,
            x1,y2,x1,y2-r,x1,y1+r,x1,y1,
        )
        cv.create_polygon(pts,smooth=True,fill=fill,outline=outline,width=1 if outline else 0)

    def _build_mid_row(self)->None:
        """Build Readiness Ring, Today's Plan, and Study Streak Bento row."""
        mid=CTkFrame(self,fg_color="transparent")
        mid.grid(row=1,column=0,sticky="nsew",padx=22,pady=(0,12))
        mid.grid_columnconfigure(0,weight=2,uniform="mid")
        mid.grid_columnconfigure(1,weight=3,uniform="mid")
        mid.grid_columnconfigure(2,weight=2,uniform="mid")
        mid.grid_rowconfigure(0,weight=1)

        readiness_card=Card(mid)
        readiness_card.grid(row=0,column=0,sticky="nsew",padx=(0,8))
        readiness_card.grid_columnconfigure(0,weight=1)
        readiness_card.grid_rowconfigure(1,weight=1)

        CTkLabel(readiness_card,text="Readiness",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=18,pady=(14,2)
        )
        self._ring_canvas=Canvas(readiness_card,width=144,height=144,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._ring_canvas.grid(row=1,column=0,pady=(2,2))
        CTkLabel(readiness_card,text="BKT mastery index",font=FONTS["caption"],text_color=MUTED).grid(
            row=2,column=0,pady=(0,14)
        )

        plan_card=Card(mid)
        plan_card.grid(row=0,column=1,sticky="nsew",padx=8)
        plan_card.grid_columnconfigure(0,weight=1)
        plan_card.grid_rowconfigure(1,weight=1)

        plan_head=CTkFrame(plan_card,fg_color="transparent")
        plan_head.grid(row=0,column=0,sticky="ew",padx=18,pady=(14,4))
        plan_head.grid_columnconfigure(0,weight=1)
        CTkLabel(plan_head,text="Today's Plan",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self._plan_chip=CTkLabel(
            plan_head,
            text="0 scheduled",
            font=FONTS["caption_bold"],
            text_color=ACCENT2_TEXT,
            fg_color=ACCENT2_SOFT,
            corner_radius=RADIUS_PILL,
            padx=9,
            pady=2,
        )
        self._plan_chip.grid(row=0,column=1,sticky="e")

        self._plan_body=CTkFrame(plan_card,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        self._plan_body.grid(row=1,column=0,sticky="nsew",padx=18,pady=(6,16))
        self._plan_body.grid_columnconfigure(0,weight=1)
        self._plan_body.grid_rowconfigure(0,weight=1)

        self._plan_empty=CTkFrame(self._plan_body,fg_color="transparent")
        self._plan_empty.grid(row=0,column=0,padx=16,pady=12)
        CTkLabel(self._plan_empty,text=icon("calendar"),font=icon_font(22),text_color=ACCENT).pack(pady=(0,6))
        CTkLabel(self._plan_empty,text="No study blocks scheduled yet",font=FONTS["body_semi"],text_color=TEXT).pack()
        CTkLabel(
            self._plan_empty,
            text="Add a course and exam date to generate a conflict-free weekly plan.",
            font=FONTS["caption"],
            text_color=MUTED,
            justify="center",
            wraplength=260,
        ).pack(pady=(2,10))
        self.plan_cta_btn=HoverButton(
            self._plan_empty,
            text="Open Scheduler",
            command=lambda:self._on_navigate("scheduler"),
            variant="accent",
            height=32,
            width=142,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
            tooltip_text="Open weekly CSP scheduler",
        )
        self.plan_cta_btn.pack()

        self._plan_list=CTkFrame(self._plan_body,fg_color="transparent")
        self._plan_list.grid_columnconfigure(0,weight=1)

        streak_card=Card(mid)
        streak_card.grid(row=0,column=2,sticky="nsew",padx=(8,0))
        streak_card.grid_columnconfigure(0,weight=1)
        streak_card.grid_rowconfigure(1,weight=1)

        CTkLabel(streak_card,text="Study Streak",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(
            row=0,column=0,sticky="w",padx=18,pady=(14,2)
        )
        streak_mid=CTkFrame(streak_card,fg_color="transparent")
        streak_mid.grid(row=1,column=0)

        flame_box=CTkFrame(streak_mid,width=56,height=56,fg_color=GOLD_SOFT,corner_radius=RADIUS_PILL)
        flame_box.pack(pady=(0,6))
        flame_box.grid_propagate(False)
        flame_box.grid_columnconfigure(0,weight=1)
        flame_box.grid_rowconfigure(0,weight=1)
        CTkLabel(flame_box,text=icon("flame"),font=icon_font(26),text_color=GOLD).grid(row=0,column=0)

        self._streak_val=CTkLabel(streak_mid,text="0 days",font=FONTS["h1"],text_color=TEXT)
        self._streak_val.pack()
        self._streak_best_lbl=CTkLabel(streak_mid,text="Keep studying daily",font=FONTS["caption"],text_color=MUTED)
        self._streak_best_lbl.pack(pady=(1,0))

        self._streak_pill=CTkLabel(
            streak_card,
            text="Complete one quiz to start",
            font=FONTS["caption_bold"],
            text_color=GOLD,
            fg_color=GOLD_SOFT,
            corner_radius=RADIUS_PILL,
            padx=10,
            pady=3,
        )
        self._streak_pill.grid(row=2,column=0,pady=(0,14))

    def _build_bottom_row(self)->None:
        """Build Mastery Heatmap and 6 clickable Quick-Action tiles."""
        bot=CTkFrame(self,fg_color="transparent")
        bot.grid(row=2,column=0,sticky="nsew",padx=22,pady=(0,8))
        bot.grid_columnconfigure(0,weight=2,uniform="bot")
        bot.grid_columnconfigure(1,weight=3,uniform="bot")
        bot.grid_rowconfigure(0,weight=1)

        heat_card=Card(bot)
        heat_card.grid(row=0,column=0,sticky="nsew",padx=(0,8))
        heat_card.grid_columnconfigure(0,weight=1)
        heat_card.grid_rowconfigure(1,weight=1)

        h_head=CTkFrame(heat_card,fg_color="transparent")
        h_head.grid(row=0,column=0,sticky="ew",padx=18,pady=(14,4))
        h_head.grid_columnconfigure(0,weight=1)
        CTkLabel(h_head,text="Mastery Heatmap",font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")

        self._heat_canvas=Canvas(heat_card,height=118,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._heat_canvas.grid(row=1,column=0,sticky="ew",padx=18,pady=(6,4))
        self._heat_canvas.bind("<Configure>",self._on_heat_resize,add="+")

        h_foot=CTkFrame(heat_card,fg_color="transparent")
        h_foot.grid(row=2,column=0,sticky="ew",padx=18,pady=(0,14))
        h_foot.grid_columnconfigure(0,weight=1)
        self._heat_note_lbl=CTkLabel(
            h_foot,
            text="Appears after your first practice",
            font=FONTS["caption"],
            text_color=MUTED,
            anchor="w",
        )
        self._heat_note_lbl.grid(row=0,column=0,sticky="w")

        legend=CTkFrame(h_foot,fg_color="transparent")
        legend.grid(row=0,column=1,sticky="e")
        CTkLabel(legend,text="Low",font=FONTS["caption"],text_color=MUTED).grid(row=0,column=0,padx=(0,4))
        for idx,tok in enumerate((HEATMAP_EMPTY,HEATMAP_L1,HEATMAP_L2,HEATMAP_L3,HEATMAP_L4),start=1):
            CTkFrame(legend,width=10,height=10,fg_color=tok,corner_radius=2).grid(row=0,column=idx,padx=1)
        CTkLabel(legend,text="High",font=FONTS["caption"],text_color=MUTED).grid(row=0,column=6,padx=(4,0))

        tiles_wrap=CTkFrame(bot,fg_color="transparent")
        tiles_wrap.grid(row=0,column=1,sticky="nsew",padx=(8,0))
        for col in range(3):
            tiles_wrap.grid_columnconfigure(col,weight=1,uniform="qtile")
        for row in range(2):
            tiles_wrap.grid_rowconfigure(row,weight=1,uniform="qtiler")

        specs=(
            ("curriculum","curriculum","Curriculum","Courses & prereqs",lambda:self._on_navigate("curriculum"),ACCENT,ACCENT_SOFT),
            ("practice","practice","Practice","Adaptive BKT quizzes",lambda:self._on_navigate("practice"),ACCENT2_TEXT,ACCENT2_SOFT),
            ("scheduler","scheduler","Scheduler","CSP weekly plan",lambda:self._on_navigate("scheduler"),ACCENT,ACCENT_SOFT),
            ("analytics","analytics","Analytics","Decay & calibration",lambda:self._on_navigate("analytics"),GOLD,GOLD_SOFT),
            ("insights","insights","Model Insights","Parameters & versions",lambda:self._on_navigate("insights"),ACCENT2_TEXT,ACCENT2_SOFT),
            ("settings","settings","Settings","Theme & animations",self._on_settings,MUTED,RAISED),
        )
        for idx,(key,icon_name,title,caption,cmd,ac,bg_tok) in enumerate(specs):
            r,c=divmod(idx,3)
            tile=QuickTile(
                tiles_wrap,
                icon_name=icon_name,
                title=title,
                caption=caption,
                command=cmd,
                accent_color=ac,
                badge_bg=bg_tok,
            )
            tile.grid(
                row=r,
                column=c,
                sticky="nsew",
                padx=(0 if c==0 else 5,0 if c==2 else 5),
                pady=(0 if r==0 else 5,0 if r==1 else 5),
            )
            self.quick_tiles[key]=tile

    def _on_heat_resize(self,event:Any)->None:
        """Debounce heatmap redraw when width changes by >= 8 px."""
        w=max(200,int(event.width))
        if abs(w-self._heat_size)<8:
            return
        self._heat_size=w
        if self._is_resizing():
            return
        self._schedule_deferred_redraw()

    def _build_shortcuts_strip(self)->None:
        """Build bottom row of keyboard shortcut chips."""
        strip=CTkFrame(self,fg_color="transparent")
        strip.grid(row=3,column=0,sticky="ew",padx=22,pady=(2,6))

        chips=(
            ("Ctrl+K","Command Palette"),
            ("Ctrl+1..7","Pages"),
            ("Ctrl+,","Settings"),
            ("F1","Shortcuts"),
            ("Ctrl+T","Theme"),
            ("Esc","Back / Close"),
        )
        for idx,(combo,label) in enumerate(chips):
            chip=CTkFrame(strip,fg_color=SURFACE,border_color=BORDER,border_width=1,corner_radius=RADIUS_SM,height=26)
            chip.grid(row=0,column=idx,padx=(0,8))
            CTkLabel(chip,text=combo,font=FONTS["mono_small"],text_color=ACCENT,fg_color="transparent").grid(row=0,column=0,padx=(9,4),pady=3)
            CTkLabel(chip,text=label,font=FONTS["caption"],text_color=MUTED,fg_color="transparent").grid(row=0,column=1,padx=(0,9),pady=3)

    def _draw_readiness_ring(self)->None:
        """Render cached theme-aware Readiness Ring canvas gauge."""
        try:
            if not self._ring_canvas.winfo_exists():
                return
            mode=resolve_mode()
            key=(mode,round(self._readiness_pct,1),self._has_activity)
            if key==self._ring_last_key:
                return
            self._ring_last_key=key

            cv=self._ring_canvas
            surf=pick(SURFACE,mode)
            track=pick(RAISED,mode)
            border_c=pick(BORDER,mode)
            text_c=pick(TEXT,mode)
            muted_c=pick(MUTED,mode)
            accent_c=pick(ACCENT_GLOW,mode)
            cv.configure(bg=surf)
            cv.delete("all")
            pad=14
            size=144
            cv.create_oval(pad,pad,size-pad,size-pad,outline=border_c,width=13)
            cv.create_oval(pad+1,pad+1,size-pad-1,size-pad-1,outline=track,width=9)
            if self._readiness_pct>0:
                extent=-360.0*(min(100.0,self._readiness_pct)/100.0)
                cv.create_arc(pad,pad,size-pad,size-pad,start=90,extent=extent,style="arc",outline=accent_c,width=11)
            cv.create_text(size//2,size//2-9,text=f"{int(round(self._readiness_pct))}%",fill=text_c,font=("Segoe UI",24,"bold"))
            sub="Weighted mastery" if self._has_activity else "No data yet"
            cv.create_text(size//2,size//2+18,text=sub,fill=muted_c,font=("Segoe UI",9,"normal"))
        except TclError:
            pass

    def _draw_heatmap(self)->None:
        """Render cached theme-aware empty Mastery Heatmap canvas grid."""
        try:
            if not self._heat_canvas.winfo_exists():
                return
            w=max(200,self._heat_size or self._heat_canvas.winfo_width())
            mode=resolve_mode()
            levels_key=tuple(self._heat_levels[:48])
            key=(w,mode,levels_key)
            if key==self._heat_last_key:
                return
            self._heat_last_key=key

            cv=self._heat_canvas
            cv.configure(bg=pick(SURFACE,mode))
            cv.delete("all")
            cols=12
            rows=4
            gap=5
            cell_w=max(12,(w-(cols-1)*gap)//cols)
            cell_h=20
            total_w=cols*cell_w+(cols-1)*gap
            start_x=max(0,(w-total_w)//2)
            palette=(
                pick(HEATMAP_EMPTY,mode),
                pick(HEATMAP_L1,mode),
                pick(HEATMAP_L2,mode),
                pick(HEATMAP_L3,mode),
                pick(HEATMAP_L4,mode),
            )
            out_c=pick(BORDER,mode)
            for r in range(rows):
                for c in range(cols):
                    idx=r*cols+c
                    lvl=self._heat_levels[idx] if idx<len(self._heat_levels) else 0
                    x1=start_x+c*(cell_w+gap)
                    y1=8+r*(cell_h+gap)
                    cv.create_rectangle(x1,y1,x1+cell_w,y1+cell_h,fill=palette[lvl],outline=out_c,width=1)
        except TclError:
            pass

    def on_resize_settled(self,active:bool=True)->None:
        """Repaint deferred hero and heatmap canvases once root resize settles."""
        if not active:
            self._dirty_redraw=True
            return
        self._dirty_redraw=False
        self._render_hero_canvas()
        self._draw_heatmap()

    def _update_plan_card(self,items:list[dict[str,Any]])->None:
        """Display today's/upcoming schedule rows if present, else empty-state CTA."""
        self._plan_chip.configure(text=f"{len(items)} scheduled")
        if items==self._plan_rows_cache:
            return
        self._plan_rows_cache=list(items)
        for child in self._plan_list.winfo_children():
            child.destroy()
        if not items:
            self._plan_list.grid_forget()
            self._plan_empty.grid(row=0,column=0,padx=16,pady=12)
            return

        self._plan_empty.grid_forget()
        self._plan_list.grid(row=0,column=0,sticky="nsew",padx=12,pady=10)
        for idx,it in enumerate(items[:3]):
            row=CTkFrame(self._plan_list,fg_color=SURFACE,border_color=BORDER,border_width=1,corner_radius=RADIUS_SM)
            row.grid(row=idx,column=0,sticky="ew",pady=(0,6))
            row.grid_columnconfigure(0,weight=1)
            CTkLabel(row,text=str(it["topic_name"]),font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(
                row=0,column=0,sticky="w",padx=10,pady=6
            )
            CTkLabel(row,text=f"{int(it['minutes'])}m • {format_date(it['plan_date'])}",font=FONTS["caption"],text_color=MUTED).grid(
                row=0,column=1,padx=10,pady=6
            )

    def _mark_stale(self)->None:
        """Mark home metrics stale so next show or active refresh reloads."""
        self._dirty_data=True

    def refresh_overview(self)->None:
        """Read real counts and service metrics only when stale, then repaint Home cards."""
        if not self._dirty_data:
            return
        self._dirty_data=False
        counts=self._fetch_overview()
        self._hero_stat_values={
            "courses":int(counts.get("courses",0)),
            "topics":int(counts.get("topics",0)),
            "events":int(counts.get("events",0)),
        }
        sess=getattr(self.winfo_toplevel(),"session",None)
        user=sess.current_user if sess is not None else None
        cid=sess.current_course_id if sess is not None else None
        if user is not None:
            self._user_name=user.display_name
            streak=sess.analytics.streak_days(user.id)
            self._streak_val.configure(text=f"{streak} days")
            self._streak_pill.configure(text="Active study streak" if streak>0 else "Complete one quiz to start")
            if cid is not None:
                m_rows=sess.analytics.mastery_by_topic(user.id,cid)
                tot_w=sum(max(0.0,float(r["weight"])) for r in m_rows)
                if tot_w>0.0:
                    self._readiness_pct=(sum(float(r["effective_mastery"])*float(r["weight"]) for r in m_rows)/tot_w)*100.0
                elif m_rows:
                    self._readiness_pct=(sum(float(r["effective_mastery"]) for r in m_rows)/len(m_rows))*100.0
                else:
                    self._readiness_pct=0.0
                practiced=[r for r in m_rows if int(r["attempts"])>0]
                self._has_activity=bool(practiced)
                self._heat_levels=[
                    (4 if float(r["effective_mastery"])>=0.75 else (3 if float(r["effective_mastery"])>=0.55 else (2 if float(r["effective_mastery"])>=0.35 else 1)))
                    if int(r["attempts"])>0 else 0
                    for r in m_rows[:48]
                ]
                self._heat_note_lbl.configure(
                    text=f"{len(practiced)} topics practiced" if practiced else "Appears after your first practice"
                )
                sched=[it for it in sess.planner.list_schedule(user.id,cid) if str(it["status"])=="pending"]
                self._update_plan_card(sched)
            else:
                self._readiness_pct=0.0
                self._has_activity=False
                self._heat_levels=[]
                self._heat_note_lbl.configure(text="Appears after your first practice")
                self._update_plan_card([])
        else:
            self._readiness_pct=0.0
            self._has_activity=False
            self._heat_levels=[]

        if not self._is_resizing():
            self._render_hero_canvas()
            self._draw_readiness_ring()
            self._draw_heatmap()

    def on_show(self)->None:
        """Refresh real counts and any deferred resize redraw when returning to Home."""
        self.refresh_overview()
        if self._dirty_redraw and not self._is_resizing():
            self._dirty_redraw=False
            self._draw_heatmap()

    def on_theme_change(self,mode:str)->None:
        """Re-render Canvas gauges and cached hero gradient immediately."""
        _unused=mode
        self._render_hero_canvas()
        self._draw_readiness_ring()
        self._draw_heatmap()

    def dispose(self)->None:
        """Unregister session/theme listeners and cancel pending resize timer."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        unregister_theme_listener(self.on_theme_change)
        if self._resize_job is not None:
            if self._scheduler is not None:
                self._scheduler.cancel(self._resize_job)
            else:
                try:
                    self.after_cancel(self._resize_job)
                except TclError:
                    pass
            self._resize_job=None
        self._hero_grad_cache.clear()
        self._hero_photo=None
