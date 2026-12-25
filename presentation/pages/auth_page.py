"""Full-window Aurora Study authentication screen with Sign In, Create Account, Recovery, and Demo login."""

from collections.abc import Callable
from config import APP_NAME,ASSETS_DIR,ICON_PATH
from customtkinter import CTkEntry,CTkFrame,CTkLabel,CTkProgressBar,StringVar
from PIL import Image,ImageTk
from presentation.animations import AfterScheduler,AppState
from presentation.components.button import HoverButton
from presentation.components.dialog import ForgotPasswordSheet,RecoveryCodeSheet,SheetManager
from presentation.components.interaction import resync_hover
from presentation.session import Session
from presentation.theme import _make_gradient_pil,ACCENT,BG,BORDER,BORDER_STRONG,DANGER,DANGER_SOFT,FONTS,HERO_GRADIENT,icon,icon_font,MUTED,pick,RADIUS_LG,RADIUS_MD,RAISED,register_theme_listener,resolve_mode,SUCCESS,SURFACE,TEXT,unregister_theme_listener,WARNING
from re import search as re_search
from service.exceptions import AuthError,LockedError,ValidationError
from tkinter import Canvas,TclError
from typing import Any

class AuthPage(CTkFrame):
    """Split-layout authentication view shown before entering the main StudyPilot shell."""

    def __init__(
        self,
        master:Any,
        session:Session,
        app_state:AppState,
        scheduler:AfterScheduler,
        sheet_manager:SheetManager,
        on_toggle_theme:Callable[[],None],
        on_exit:Callable[[],None],
        on_toast:Callable[[str,str],None],
        initial_theme_mode:str="Dark",
    )->None:
        """Create the Aurora Study split-panel authentication page."""
        super().__init__(master,fg_color=BG,corner_radius=0)
        self._session=session
        self._app_state=app_state
        self._scheduler=scheduler
        self._sheets=sheet_manager
        self._on_toggle_theme=on_toggle_theme
        self._on_exit=on_exit
        self._on_toast=on_toast

        self._mode="signin"
        self._pw_visible=False
        self._busy=False
        self._lock_secs=0
        self._lock_job:str|None=None
        self._resize_job:str|None=None
        self._brand_size=(0,0)
        self._brand_cache:dict[tuple[int,int,str],Any]={}
        self._brand_photo:Any=None
        self._logo_pil:Image.Image|None=None
        self._dirty_redraw=False
        self._unknown_username=""

        logo_src=ASSETS_DIR/"images"/"logo.jpg"
        if not logo_src.is_file():
            logo_src=ICON_PATH
        if logo_src.is_file():
            with Image.open(logo_src) as raw_logo:
                self._logo_pil=raw_logo.convert("RGBA").resize((92,92),Image.Resampling.LANCZOS)

        self.grid_columnconfigure(0,weight=5,uniform="auth")
        self.grid_columnconfigure(1,weight=6,uniform="auth")
        self.grid_rowconfigure(0,weight=1)

        self._build_brand_panel()
        self._build_form_panel(initial_theme_mode)

        register_theme_listener(self._on_theme_changed)
        self._set_auth_mode("signin")

    def _build_brand_panel(self)->None:
        """Build left violet-to-cyan gradient panel with logo, tagline, and features."""
        self._brand_canvas=Canvas(self,highlightthickness=0,bd=0,bg=pick(BG))
        self._brand_canvas.grid(row=0,column=0,sticky="nsew")
        self._brand_canvas.bind("<Configure>",self._on_brand_configure,add="+")

    def _build_form_panel(self,initial_theme_mode:str)->None:
        """Build right themed card with theme/exit buttons, tabs, fields, and recovery links."""
        right_host=CTkFrame(self,fg_color=BG,corner_radius=0)
        right_host.grid(row=0,column=1,sticky="nsew")
        right_host.grid_columnconfigure(0,weight=1)
        right_host.grid_rowconfigure(1,weight=1)

        top_bar=CTkFrame(right_host,fg_color="transparent")
        top_bar.grid(row=0,column=0,sticky="ew",padx=24,pady=(18,0))
        top_bar.grid_columnconfigure(0,weight=1)

        btn_corner=CTkFrame(top_bar,fg_color="transparent")
        btn_corner.grid(row=0,column=1,sticky="e")

        self.theme_btn=HoverButton(
            btn_corner,
            text=icon("sun") if resolve_mode(initial_theme_mode)=="Dark" else icon("moon"),
            command=self._on_toggle_theme,
            variant="surface",
            width=38,
            height=38,
            corner_radius=RADIUS_MD,
            font=icon_font(15),
            tooltip_text="Toggle theme  (Ctrl+T)",
        )
        self.theme_btn.grid(row=0,column=0,padx=(0,8))

        self.exit_btn=HoverButton(
            btn_corner,
            text=f"{icon('exit')}  Exit",
            command=self._on_exit,
            variant="danger_ghost",
            width=82,
            height=38,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
            tooltip_text="Exit StudyPilot  (Ctrl+Q)",
        )
        self.exit_btn.grid(row=0,column=1)

        self.card=CTkFrame(
            right_host,
            width=456,
            fg_color=SURFACE,
            border_color=BORDER_STRONG,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        self.card.grid(row=1,column=0,padx=28,pady=(6,24))
        self.card.grid_columnconfigure(0,weight=1)

        self._heading_lbl=CTkLabel(self.card,text="Welcome back",font=FONTS["h1"],text_color=TEXT,anchor="w")
        self._heading_lbl.grid(row=0,column=0,sticky="w",padx=28,pady=(22,2))

        self._sub_lbl=CTkLabel(
            self.card,
            text="Sign in to continue your offline exam preparation.",
            font=FONTS["small"],
            text_color=MUTED,
            anchor="w",
        )
        self._sub_lbl.grid(row=1,column=0,sticky="w",padx=28,pady=(0,12))

        tabs=CTkFrame(self.card,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        tabs.grid(row=2,column=0,sticky="ew",padx=28,pady=(0,12))
        tabs.grid_columnconfigure(0,weight=1)
        tabs.grid_columnconfigure(1,weight=1)

        self.signin_tab_btn=HoverButton(
            tabs,
            text="Sign In",
            command=lambda:self._set_auth_mode("signin"),
            variant="accent",
            height=34,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
        )
        self.signin_tab_btn.grid(row=0,column=0,sticky="ew",padx=4,pady=4)

        self.signup_tab_btn=HoverButton(
            tabs,
            text="Create Account",
            command=lambda:self._set_auth_mode("signup"),
            variant="ghost",
            height=34,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
        )
        self.signup_tab_btn.grid(row=0,column=1,sticky="ew",padx=4,pady=4)

        form=CTkFrame(self.card,fg_color="transparent")
        form.grid(row=3,column=0,sticky="ew",padx=28)
        form.grid_columnconfigure(0,weight=1)

        CTkLabel(form,text="Username",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self._username_var=StringVar(value="")
        self.username_entry=CTkEntry(
            form,
            textvariable=self._username_var,
            placeholder_text="3-20 letters, digits, or _",
            height=38,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            font=FONTS["body"],
        )
        self.username_entry.grid(row=1,column=0,sticky="ew",pady=(4,8))

        self._display_wrap=CTkFrame(form,fg_color="transparent")
        self._display_wrap.grid_columnconfigure(0,weight=1)
        CTkLabel(self._display_wrap,text="Display Name",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self._display_var=StringVar(value="")
        self.display_entry=CTkEntry(
            self._display_wrap,
            textvariable=self._display_var,
            placeholder_text="Your full name",
            height=38,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            font=FONTS["body"],
        )
        self.display_entry.grid(row=1,column=0,sticky="ew",pady=(4,8))

        CTkLabel(form,text="Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=3,column=0,sticky="w")
        pw_row=CTkFrame(form,fg_color="transparent")
        pw_row.grid(row=4,column=0,sticky="ew",pady=(4,4))
        pw_row.grid_columnconfigure(0,weight=1)

        self._password_var=StringVar(value="")
        self.password_entry=CTkEntry(
            pw_row,
            textvariable=self._password_var,
            placeholder_text="At least 8 chars with letter & digit",
            show="*",
            height=38,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            font=FONTS["body"],
        )
        self.password_entry.grid(row=0,column=0,sticky="ew",padx=(0,8))

        self.toggle_pw_btn=HoverButton(
            pw_row,
            text="Show",
            command=self._toggle_password_visibility,
            variant="surface",
            width=66,
            height=38,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
            tooltip_text="Show or hide password",
        )
        self.toggle_pw_btn.grid(row=0,column=1)

        self._forgot_row=CTkFrame(form,fg_color="transparent")
        self._forgot_row.grid(row=5,column=0,sticky="ew",pady=(0,4))
        self._forgot_row.grid_columnconfigure(0,weight=1)
        self.forgot_btn=HoverButton(
            self._forgot_row,
            text="Forgot password?",
            command=self.open_forgot_password,
            variant="ghost",
            height=24,
            width=124,
            text_color=MUTED,
            font=FONTS["caption_bold"],
            tooltip_text="Reset password with your recovery code",
        )
        self.forgot_btn.grid(row=0,column=1,sticky="e")

        self._strength_wrap=CTkFrame(form,fg_color="transparent")
        self._strength_wrap.grid_columnconfigure(0,weight=1)
        self._strength_bar=CTkProgressBar(
            self._strength_wrap,
            height=7,
            corner_radius=4,
            fg_color=RAISED,
            progress_color=DANGER,
        )
        self._strength_bar.set(0.0)
        self._strength_bar.grid(row=0,column=0,sticky="ew",pady=(2,2))
        self._strength_lbl=CTkLabel(
            self._strength_wrap,
            text="Strength: Weak",
            font=FONTS["caption_bold"],
            text_color=MUTED,
            anchor="e",
        )
        self._strength_lbl.grid(row=0,column=1,padx=(10,0))

        self._error_box=CTkFrame(
            self.card,
            fg_color=DANGER_SOFT,
            border_color=DANGER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        self._error_box.grid_columnconfigure(0,weight=1)
        self._error_lbl=CTkLabel(
            self._error_box,
            text="",
            font=FONTS["small"],
            text_color=DANGER,
            wraplength=290,
            justify="left",
            anchor="w",
        )
        self._error_lbl.grid(row=0,column=0,sticky="ew",padx=(12,4),pady=8)
        self.create_one_btn=HoverButton(
            self._error_box,
            text="Create one",
            command=self._switch_to_signup_prefilled,
            variant="ghost",
            height=26,
            width=86,
            text_color=ACCENT,
            font=FONTS["caption_bold"],
        )

        self.submit_btn=HoverButton(
            self.card,
            text="Sign In",
            command=self.submit,
            variant="accent",
            height=40,
            corner_radius=RADIUS_MD,
            font=FONTS["body_semi"],
        )
        self.submit_btn.grid(row=5,column=0,sticky="ew",padx=28,pady=(10,8))

        self.demo_btn=HoverButton(
            self.card,
            text="Continue as Demo Student",
            command=self.start_demo_login,
            variant="secondary",
            height=38,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
            tooltip_text="Load 14 days of simulated CS-272 practice",
        )
        self.demo_btn.grid(row=6,column=0,sticky="ew",padx=28,pady=(0,18))

        self._busy_overlay=CTkFrame(
            self.card,
            fg_color=SURFACE,
            border_color=ACCENT,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        self._busy_overlay.grid_columnconfigure(0,weight=1)
        self._busy_overlay.grid_rowconfigure(0,weight=1)
        busy_inner=CTkFrame(self._busy_overlay,fg_color="transparent")
        busy_inner.grid(row=0,column=0)
        CTkLabel(busy_inner,text=icon("bolt"),font=icon_font(26),text_color=ACCENT).pack(pady=(0,6))
        CTkLabel(busy_inner,text="Preparing Demo Workspace...",font=FONTS["h2"],text_color=TEXT).pack()
        CTkLabel(
            busy_inner,
            text="Seeding CS-272 curriculum & 14-day simulated history",
            font=FONTS["small"],
            text_color=MUTED,
        ).pack(pady=(4,0))

        self._password_var.trace_add("write",lambda *_a:self._update_strength_meter())
        for entry in (self.username_entry,self.display_entry,self.password_entry):
            entry.bind("<Return>",lambda _e:self.submit())
            entry.bind("<KP_Enter>",lambda _e:self.submit())

    def _on_brand_configure(self,event:Any)->None:
        """Debounce gradient redraws on brand canvas resize."""
        w=max(120,int(getattr(event,"width",0)))
        h=max(120,int(getattr(event,"height",0)))
        if abs(w-self._brand_size[0])<8 and abs(h-self._brand_size[1])<8:
            return
        self._brand_size=(w,h)
        if self._app_state.resizing:
            self._dirty_redraw=True
            return
        if self._resize_job is not None:
            self._scheduler.cancel(self._resize_job)
        self._resize_job=self._scheduler.schedule(180,self._render_brand_panel)

    def _render_brand_panel(self)->None:
        """Render cached violet-to-cyan brand gradient, logo, tagline, and features."""
        self._resize_job=None
        self._dirty_redraw=False
        try:
            if not self._brand_canvas.winfo_exists():
                return
            w=max(200,self._brand_size[0] or self._brand_canvas.winfo_width())
            h=max(240,self._brand_size[1] or self._brand_canvas.winfo_height())
            mode=resolve_mode()
            key=(w,h,mode)
            photo=self._brand_cache.get(key)
            if photo is None:
                c1,c2=pick(HERO_GRADIENT,mode)
                pil_bg=_make_gradient_pil(w,h,c1,c2,radius=0,glow_alpha=44)
                if self._logo_pil is not None:
                    cx=w//2
                    ly=max(56,int(h*0.23))
                    pil_bg.alpha_composite(self._logo_pil,(cx-46,ly))
                photo=ImageTk.PhotoImage(pil_bg)
                self._brand_cache.clear()
                self._brand_cache[key]=photo

            self._brand_photo=photo
            cv=self._brand_canvas
            cv.configure(bg=pick(BG,mode))
            cv.delete("all")
            cv.create_image(0,0,image=photo,anchor="nw")

            cx=w//2
            title_y=max(176,int(h*0.23)+116)
            cv.create_text(cx,title_y,text=APP_NAME,fill="#FFFFFF",font=("Segoe UI",30,"bold"))
            cv.create_text(
                cx,
                title_y+34,
                text="Adaptive Exam-Preparation Planner",
                fill="#E0E7FF",
                font=("Segoe UI Semibold",13,"normal"),
            )

            features=(
                ("Adaptive practice","Bayesian Knowledge Tracing & Thompson sampling"),
                ("Forgetting-aware revision","Exponential retention & per-topic half-life"),
                ("Exam-day planner","CSP schedules respecting prerequisites"),
            )
            fy=title_y+88
            for idx,(head,desc) in enumerate(features):
                y=fy+idx*54
                cv.create_text(cx,y,text=f"✦  {head}",fill="#FFFFFF",font=("Segoe UI Semibold",12,"normal"))
                cv.create_text(cx,y+20,text=desc,fill="#C7D2FE",font=("Segoe UI",10,"normal"))
        except TclError:
            pass

    def _on_theme_changed(self,mode:str)->None:
        """Keep brand gradient canvas and theme toggle glyph synchronized."""
        self.update_theme_icon(mode)
        self._render_brand_panel()

    def update_theme_icon(self,mode:str)->None:
        """Update corner theme toggle icon."""
        effective=resolve_mode(mode)
        self.theme_btn.configure(text=icon("sun") if effective=="Dark" else icon("moon"))

    def reset_fields(self)->None:
        """Clear all credential inputs and errors whenever AuthPage is shown."""
        self._username_var.set("")
        self._display_var.set("")
        self._password_var.set("")
        self._pw_visible=False
        self.password_entry.configure(show="*")
        self.toggle_pw_btn.configure(text="Show")
        self._highlight_forgot(False)
        self._set_auth_mode("signin")

    def _set_auth_mode(self,mode:str)->None:
        """Switch between Sign In and Create Account views cleanly."""
        self._mode=mode
        self._clear_error()
        is_signup=(mode=="signup")
        if is_signup:
            self._heading_lbl.configure(text="Create your account")
            self._sub_lbl.configure(text="Stored 100% locally with salted PBKDF2 hashing.")
            self.signin_tab_btn.set_variant("ghost")
            self.signup_tab_btn.set_variant("accent")
            self._display_wrap.grid(row=2,column=0,sticky="ew")
            self._strength_wrap.grid(row=6,column=0,sticky="ew",pady=(0,6))
            self.submit_btn.configure(text="Create Account")
            self._update_strength_meter()
        else:
            self._heading_lbl.configure(text="Welcome back")
            self._sub_lbl.configure(text="Sign in to continue your offline exam preparation.")
            self.signin_tab_btn.set_variant("accent")
            self.signup_tab_btn.set_variant("ghost")
            self._display_wrap.grid_forget()
            self._strength_wrap.grid_forget()
            self.submit_btn.configure(text="Sign In")
        self.focus_initial()
        resync_hover(self)

    def _switch_to_signup_prefilled(self)->None:
        """Switch to Create Account with the entered unknown username prefilled."""
        uname=self._unknown_username or self._username_var.get().strip()
        self._set_auth_mode("signup")
        self._username_var.set(uname)
        self.focus_initial()

    def _highlight_forgot(self,active:bool)->None:
        """Highlight Forgot password link after a failed password attempt."""
        self.forgot_btn.configure(text_color=WARNING if active else MUTED)

    def _toggle_password_visibility(self)->None:
        """Flip password masking in place without recreating widgets."""
        self._pw_visible=not self._pw_visible
        self.password_entry.configure(show="" if self._pw_visible else "*")
        self.toggle_pw_btn.configure(text="Hide" if self._pw_visible else "Show")

    def _update_strength_meter(self)->None:
        """Update live password strength bar matching AuthService rules."""
        if self._mode!="signup":
            return
        pw=self._password_var.get()
        has_letter=any(ch.isalpha() for ch in pw)
        has_digit=any(ch.isdigit() for ch in pw)
        has_upper=any(ch.isupper() for ch in pw)
        has_sym=bool(re_search(r"[^A-Za-z0-9]",pw))
        if len(pw)<8 or not has_letter or not has_digit:
            self._strength_bar.set(0.3 if pw else 0.05)
            self._strength_bar.configure(progress_color=DANGER)
            self._strength_lbl.configure(text="Weak",text_color=DANGER)
        elif len(pw)>=10 and (has_upper or has_sym):
            self._strength_bar.set(1.0)
            self._strength_bar.configure(progress_color=SUCCESS)
            self._strength_lbl.configure(text="Strong",text_color=SUCCESS)
        else:
            self._strength_bar.set(0.66)
            self._strength_bar.configure(progress_color=WARNING)
            self._strength_lbl.configure(text="OK",text_color=WARNING)

    def _show_error(self,message:str,show_create_link:bool=False)->None:
        """Display friendly inline validation or authentication message."""
        self._error_lbl.configure(text=message)
        if show_create_link:
            self.create_one_btn.grid(row=0,column=1,padx=(0,8),pady=6)
        else:
            self.create_one_btn.grid_forget()
        self._error_box.grid(row=4,column=0,sticky="ew",padx=28,pady=(6,0))

    def _clear_error(self)->None:
        """Hide inline error banner and stop any lockout timer."""
        if self._lock_job is not None:
            self._scheduler.cancel(self._lock_job)
            self._lock_job=None
        self._lock_secs=0
        self.create_one_btn.grid_forget()
        self._error_box.grid_forget()

    def _start_lockout_countdown(self,seconds:int)->None:
        """Update inline lockout countdown every second via AfterScheduler."""
        if self._lock_job is not None:
            self._scheduler.cancel(self._lock_job)
            self._lock_job=None
        self._lock_secs=max(1,seconds)
        self._tick_lockout()

    def _tick_lockout(self)->None:
        """Decrement lockout timer or clear error once unlocked."""
        if self._lock_secs<=0:
            self._lock_job=None
            self._clear_error()
            return
        self._show_error(f"Account temporarily locked. Try again in {self._lock_secs}s.")
        self._lock_secs-=1
        self._lock_job=self._scheduler.schedule(1000,self._tick_lockout)

    def focus_initial(self)->None:
        """Focus the first empty input field."""
        target=self.username_entry
        if self._username_var.get().strip():
            if self._mode=="signup" and not self._display_var.get().strip():
                target=self.display_entry
            else:
                target=self.password_entry
        try:
            target._entry.focus_set()  # type: ignore[attr-defined]
        except Exception:
            pass

    def open_forgot_password(self)->ForgotPasswordSheet:
        """Open offline Forgot Password recovery sheet."""
        def _after_reset(uname:str,new_code:str)->None:
            def _done()->None:
                self._set_auth_mode("signin")
                self._username_var.set(uname)
                self._password_var.set("")
                self._highlight_forgot(False)
                self._on_toast("Password reset! Sign in with your new password.","success")

            RecoveryCodeSheet(
                self._sheets,
                username=uname,
                recovery_code=new_code,
                on_continue=_done,
                on_toast=self._on_toast,
            )

        return ForgotPasswordSheet(
            self._sheets,
            on_reset=self._session.reset_password,
            on_done=_after_reset,
            initial_username=self._username_var.get().strip(),
        )

    def submit(self)->None:
        """Run Sign In or Create Account via AuthService and handle typed errors cleanly."""
        if self._busy:
            return
        self._clear_error()
        uname=self._username_var.get().strip()
        pw=self._password_var.get()
        try:
            if self._mode=="signup":
                dname=self._display_var.get().strip()
                res=self._session.register_only(uname,dname,pw)
                self._password_var.set("")
                RecoveryCodeSheet(
                    self._sheets,
                    username=uname,
                    recovery_code=res.recovery_code,
                    on_continue=lambda u=uname,p=pw:self._session.login(u,p),
                    on_toast=self._on_toast,
                )
            else:
                self._session.login(uname,pw)
                self._password_var.set("")
                self._highlight_forgot(False)
        except LockedError as exc:
            self._highlight_forgot(True)
            match=re_search(r"(\d+)\s*s",str(exc))
            secs=int(match.group(1)) if match else 60
            self._start_lockout_countdown(secs)
        except AuthError as exc:
            if exc.unknown_user:
                self._unknown_username=uname
                self._show_error(str(exc),show_create_link=True)
            else:
                self._highlight_forgot(True)
                self._show_error(str(exc),show_create_link=False)
        except ValidationError as exc:
            self._show_error(str(exc))

    def start_demo_login(self)->None:
        """Show busy overlay and sign in as Demo Student."""
        if self._busy:
            return
        self._busy=True
        self._clear_error()
        self._busy_overlay.place(x=0,y=0,relwidth=1.0,relheight=1.0)
        self._busy_overlay.lift()
        self._scheduler.schedule(25,self._finish_demo_login)

    def _finish_demo_login(self)->None:
        """Complete demo provisioning/login and hide busy overlay."""
        try:
            self._session.login_demo()
            self._password_var.set("")
        except (ValidationError,AuthError) as exc:
            self._show_error(str(exc))
        finally:
            self._busy=False
            try:
                if self._busy_overlay.winfo_exists():
                    self._busy_overlay.place_forget()
            except TclError:
                pass

    def on_resize_settled(self)->None:
        """Flush deferred brand gradient redraw once root resize settles."""
        if self._dirty_redraw:
            self._render_brand_panel()

    def dispose(self)->None:
        """Unregister theme listener and cancel pending timers."""
        unregister_theme_listener(self._on_theme_changed)
        if self._lock_job is not None:
            self._scheduler.cancel(self._lock_job)
            self._lock_job=None
        if self._resize_job is not None:
            self._scheduler.cancel(self._resize_job)
            self._resize_job=None
        self._brand_cache.clear()
        self._brand_photo=None
