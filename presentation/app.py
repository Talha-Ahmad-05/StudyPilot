"""Main StudyPilot desktop application shell (Aurora Study)."""

from collections.abc import Callable
from config import APP_NAME,close_logging,get_logger,ICON_PATH
from ctypes import windll
from customtkinter import AppearanceModeTracker,CTk,CTkFrame,ScalingTracker
from datetime import date,datetime,timezone
from pathlib import Path
from presentation.animations import AfterScheduler,AppState,Ticker
from presentation.clock import ClockService,format_status_clock,format_time
from presentation.components.dialog import AboutSheet,ChangePasswordSheet,ConfirmSheet,DeleteAccountSheet,OverlaySheet,ProfileSheet,RecoveryCodeSheet,RegenerateRecoverySheet,SettingsSheet,SheetManager,ShortcutsSheet
from presentation.components.header import AppHeader
from presentation.components.interaction import clear_hover_targets,resync_hover
from presentation.components.palette import CommandPalette
from presentation.components.popover import PopoverMenu
from presentation.components.rail import IconRail
from presentation.components.scroll_frame import CanvasScrollFrame
from presentation.components.statusbar import StatusBar
from presentation.components.toast import ToastManager
from presentation.navigation import CommandEntry,NAV_ITEMS,NAV_MAP,Router,SHORTCUT_TO_KEY
from presentation.pages.analytics_page import AnalyticsPage
from presentation.pages.auth_page import AuthPage
from presentation.pages.base_page import BasePage
from presentation.pages.curriculum_page import CurriculumPage
from presentation.pages.dashboard_page import DashboardPage
from presentation.pages.home_page import HomePage
from presentation.pages.insights_page import InsightsPage
from presentation.pages.practice_page import PracticePage
from presentation.pages.scheduler_page import SchedulerPage
from presentation.session import Session
from presentation.settings_store import ensure_startup_theme_default,get_confirm_on_exit,get_daily_study_hours,get_time_format,save_settings
from presentation.splash import SplashScreen
from presentation.theme import apply_theme,BG,clear_theme_listeners,toggle_mode
from repository.database import close_database,get_database_status,init_database
from tkinter import TclError
from traceback import format_exception
from typing import Any,cast

_logger=get_logger("app")
_LAZY_PAGE_KEYS=("dashboard","curriculum","practice","scheduler","analytics","insights")

class StudyPilotApp(CTk):
    """Root window hosting Icon Rail, Header, Palette, Overlay Sheets, and Router."""

    def __init__(
        self,
        show_splash:bool=True,
        splash_duration_ms:int=1500,
        start_maximized:bool=True,
        db_path:Path|None=None,
    )->None:
        """Build the Aurora Study shell and initialize local SQLite storage."""
        try:
            windll.shell32.SetCurrentProcessExplicitAppUserModelID("StudyPilot.App")
        except Exception:
            pass
        self._settings=ensure_startup_theme_default()
        self._theme_mode=apply_theme(str(self._settings["theme_mode"]))
        super().__init__()
        self.withdraw()
        self._db_path=db_path
        self._animations_enabled=bool(self._settings["animations_enabled"])
        self._daily_study_hours=get_daily_study_hours(self._settings)
        self._confirm_on_exit=get_confirm_on_exit(self._settings)
        self._time_format=get_time_format(self._settings)
        self._active_page:BasePage|None=None
        self._start_maximized=start_maximized
        self._fullscreen=False
        self._shutting_down=False
        self._palette:CommandPalette|None=None
        self._palette_cache:CommandPalette|None=None
        self._popover:PopoverMenu|None=None
        self._splash:SplashScreen|None=None
        self._user_name="Guest"
        self._cancellable_task:tuple[str,Callable[[],None]]|None=None
        self._page_tween_handle:int|None=None
        self._shell_tween_handle:int|None=None
        self._last_root_size=(0,0)
        self._lazy_queue=list(_LAZY_PAGE_KEYS)

        self.app_state=AppState(animations_enabled=self._animations_enabled)
        self._scheduler=AfterScheduler(self)
        self.ticker=Ticker(self,self.app_state)
        self.sheet_manager=SheetManager(
            self,
            ticker=self.ticker,
            animations_enabled=lambda:self.app_state.animations_enabled,
            on_push=lambda:self.toast.clear_all(),
        )
        self.toast=ToastManager(self,self._scheduler)
        self.clock=ClockService(self._scheduler,time_format=self._time_format)
        self.router=Router(on_change=self._on_route_changed,before_leave=self._guard_dirty_leave)

        self.report_callback_exception=self._log_tk_exception
        init_database(db_path)
        self.session=Session(db_path=db_path)

        self.title(APP_NAME)
        self.minsize(1100,700)
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW",self.request_exit)

        if ICON_PATH.is_file():
            self._scheduler.schedule(200,self._apply_icon)

        self._build_layout()
        self.clock.subscribe_tick(self._on_clock_tick)
        self.clock.subscribe_midnight(self._on_midnight)
        self.clock.start()
        self._register_routes()
        self._bind_shortcuts()
        self.bind("<Configure>",self._on_root_configure,add="+")
        self._session_unsubs=[
            self.session.subscribe("login",self._on_session_login),
            self.session.subscribe("logout",self._on_session_logout),
            self.session.subscribe("course_changed",self._on_course_changed),
            self.session.subscribe("data_changed",self._on_data_changed),
        ]
        self._show_auth_screen()

        if show_splash:
            self._splash=SplashScreen(
                self,
                scheduler=self._scheduler,
                ticker=self.ticker,
                on_done=self._reveal_main_window,
                duration_ms=splash_duration_ms,
            )
        else:
            self._reveal_main_window()

    def _log_tk_exception(self,exc_type:type[BaseException],exc_value:BaseException,exc_tb:Any)->None:
        """Write Tk callback exceptions to rotating log file, show toast, and never crash."""
        try:
            detail="".join(format_exception(exc_type,exc_value,exc_tb))
            _logger.error("Unhandled UI callback error:\n%s",detail)
            if not self._shutting_down and hasattr(self,"toast"):
                self.toast.show("Something went wrong",kind="error")
        except Exception:
            pass

    def _apply_icon(self)->None:
        """Apply window icon after CTk finishes frame initialization."""
        try:
            if not self._shutting_down and self.winfo_exists():
                self.iconbitmap(str(ICON_PATH))
        except TclError:
            pass

    def _build_layout(self)->None:
        """Construct full-window AuthPage and the main Aurora Study shell host."""
        self._shell_host=CTkFrame(self,fg_color=BG,corner_radius=0)
        self._shell_host.grid_columnconfigure(1,weight=1)
        self._shell_host.grid_rowconfigure(0,weight=1)

        self.rail=IconRail(
            self._shell_host,
            on_navigate=self.navigate,
            on_shortcuts=self.open_shortcuts,
            on_settings=self.open_settings,
            on_exit=self.request_exit,
            on_sign_out=self.request_sign_out,
        )
        self.rail.grid(row=0,column=0,sticky="nsew")

        right_area=CTkFrame(self._shell_host,fg_color=BG,corner_radius=0)
        right_area.grid(row=0,column=1,sticky="nsew")
        right_area.grid_columnconfigure(0,weight=1)
        right_area.grid_rowconfigure(1,weight=1)

        self.header=AppHeader(
            right_area,
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_open_palette=self.open_palette,
            on_toggle_theme=self.toggle_theme,
            on_help=self.open_shortcuts,
            on_course_menu=self.open_course_menu,
            on_profile_menu=self.open_profile_menu,
            user_name=self._user_name,
            initial_theme_mode=self._theme_mode,
        )
        self.header.grid(row=0,column=0,sticky="ew")

        self._page_host=CTkFrame(right_area,fg_color=BG,corner_radius=0)
        self._page_host.grid(row=1,column=0,sticky="nsew")
        self._page_host.grid_columnconfigure(0,weight=1)
        self._page_host.grid_rowconfigure(0,weight=1)

        db_text,db_ok=get_database_status(self._db_path)
        self.statusbar=StatusBar(right_area,user_name=self._user_name,db_status=db_text,db_ok=db_ok)
        self.statusbar.grid(row=2,column=0,sticky="ew")

        self.auth_page=AuthPage(
            self,
            session=self.session,
            app_state=self.app_state,
            scheduler=self._scheduler,
            sheet_manager=self.sheet_manager,
            on_toggle_theme=self.toggle_theme,
            on_exit=self.request_exit,
            on_toast=self.toast.show,
            initial_theme_mode=self._theme_mode,
        )

    def _wrap_page(self,factory:Callable[[Any],BasePage])->Callable[[],BasePage]:
        """Wrap a routed page inside a vertical CanvasScrollFrame."""
        def _build()->BasePage:
            scroll=CanvasScrollFrame(self._page_host,bg_token=BG,fill_viewport=True)
            page=factory(scroll.content)
            page.grid(row=0,column=0,sticky="nsew")
            setattr(page,"_scroll_host",scroll)
            return page
        return _build

    def _register_routes(self)->None:
        """Register lazy page factories with the central Router."""
        self.router.register(
            "home",
            self._wrap_page(
                lambda parent:HomePage(
                    parent,
                    on_navigate=self.navigate,
                    on_settings=self.open_settings,
                    fetch_overview=self.session.get_overview_counts,
                    user_name=self._user_name,
                    app_state=self.app_state,
                    scheduler=self._scheduler,
                )
            ),
        )
        self.router.register("dashboard",self._wrap_page(lambda parent:DashboardPage(parent,on_navigate=self.navigate)))
        self.router.register(
            "curriculum",
            self._wrap_page(
                lambda parent:CurriculumPage(
                    parent,
                    on_navigate=self.navigate,
                    session=self.session,
                    sheet_manager=self.sheet_manager,
                    app_state=self.app_state,
                    scheduler=self._scheduler,
                    show_toast=self.toast.show,
                )
            ),
        )
        self.router.register("practice",self._wrap_page(lambda parent:PracticePage(parent,on_navigate=self.navigate)))
        self.router.register("scheduler",self._wrap_page(lambda parent:SchedulerPage(parent,on_navigate=self.navigate)))
        self.router.register("analytics",self._wrap_page(lambda parent:AnalyticsPage(parent,on_navigate=self.navigate)))
        self.router.register("insights",self._wrap_page(lambda parent:InsightsPage(parent,on_navigate=self.navigate)))

    def _preload_matplotlib(self)->None:
        """Preload Matplotlib Agg backend and TkAgg canvas off the critical first-paint path."""
        if self._shutting_down:
            return
        try:
            from matplotlib import use as mpl_use
            mpl_use("Agg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            _unused=(FigureCanvasTkAgg,Figure)
        except Exception:
            pass

    def _schedule_lazy_pages(self)->None:
        """Build uncached pages one at a time on 30 ms ticks after first paint."""
        if self._shutting_down:
            return
        self._scheduler.schedule(10,self._preload_matplotlib)
        if not self._lazy_queue:
            return
        self._scheduler.schedule(30,self._build_next_lazy_page)

    def _build_next_lazy_page(self)->None:
        """Instantiate one queued background page and place-stack it behind active page."""
        if self._shutting_down:
            return
        while self._lazy_queue:
            key=self._lazy_queue.pop(0)
            if self.router.get_page(key) is None:
                page=self.router._resolve_page(key)
                host=getattr(page,"_scroll_host",page)
                try:
                    host.place(x=0,y=0,relwidth=1.0,relheight=1.0)
                    setattr(host,"_placed_once",True)
                    current=self.router.current_page
                    if current is not None and current is not page:
                        cur_host=getattr(current,"_scroll_host",current)
                        cur_host.lift()
                except TclError:
                    pass
                break
        if self._lazy_queue:
            self._scheduler.schedule(30,self._build_next_lazy_page)
        elif self._palette_cache is None:
            self._scheduler.schedule(30,self._prewarm_palette)

    def _prewarm_palette(self)->None:
        """Pre-build hidden Command Palette once so Ctrl+K opens instantaneously."""
        if self._shutting_down or self._palette_cache is not None:
            return
        self._palette_cache=CommandPalette(
            self,
            entries=self.build_commands(),
            on_close=self._on_palette_closed,
            start_hidden=True,
        )

    def _on_palette_closed(self)->None:
        """Clear active palette pointer and resync hover."""
        self._palette=None
        resync_hover(self)

    def _reveal_main_window(self)->None:
        """Show main window maximized when configured and warm page cache lazily."""
        self._splash=None
        if self._shutting_down:
            return
        try:
            self.deiconify()
            self.lift()
            if self._start_maximized:
                self._scheduler.schedule(0,self._maximize_window)
            if self.session.current_user is None:
                self.auth_page.focus_initial()
            else:
                self.focus_force()
            self._schedule_lazy_pages()
            resync_hover(self)
        except TclError:
            pass

    def _show_auth_screen(self)->None:
        """Display full-window AuthPage with blank fields and hide main shell until login."""
        self._close_popover()
        self._shell_host.place_forget()
        self.auth_page.reset_fields()
        self.auth_page.place(x=0,y=0,relwidth=1.0,relheight=1.0)
        self.auth_page.lift()
        self.auth_page.focus_initial()
        resync_hover(self)

    def _on_session_login(self,profile:Any)->None:
        """Transition smoothly from AuthPage into main shell on login."""
        self._user_name=str(profile.display_name)
        self.header.set_user(self._user_name)
        self.statusbar.set_user(self._user_name)
        self._sync_header_course()
        self.router.reset_history()
        self.router.show("home")
        self.auth_page.place_forget()
        if self.app_state.animations_enabled:
            self._shell_host.place(x=0,y=18,relwidth=1.0,relheight=1.0)
            self._shell_host.lift()
            self._shell_tween_handle=self.ticker.start(
                18.0,
                0.0,
                150,
                on_step=lambda y:self._shell_host.place_configure(x=0,y=int(round(y)),relwidth=1.0,relheight=1.0),
                on_done=lambda:resync_hover(self),
                replace_handle=self._shell_tween_handle,
            )
        else:
            self._shell_host.place(x=0,y=0,relwidth=1.0,relheight=1.0)
            self._shell_host.lift()
            resync_hover(self)
        self._schedule_lazy_pages()

    def _on_clock_tick(self,now:datetime,time_format:str)->None:
        """Update header compact time chip and status bar date/time."""
        if self._shutting_down:
            return
        try:
            self.header.set_clock_text(format_time(now,time_format=time_format,include_seconds=False))
            self.statusbar.set_clock_text(format_status_clock(now,time_format=time_format))
        except TclError:
            pass

    def _on_midnight(self,_today:date)->None:
        """Refresh exam countdown, Home Today's Plan, and Scheduler at midnight rollover."""
        if self._shutting_down or self.session.current_user is None:
            return
        self._sync_header_course()
        home=self.router.get_page("home")
        if home is not None and hasattr(home,"refresh_overview"):
            home.refresh_overview()
        sched_page=self.router.get_page("scheduler")
        if sched_page is not None and hasattr(sched_page,"on_show"):
            sched_page.on_show()

    def _on_session_logout(self,_payload:Any)->None:
        """Hide main shell, destroy/reset all cached pages and session state, and show AuthPage."""
        self._close_popover()
        if self.active_palette is not None:
            self.active_palette.close()
        self.toast.clear_all()
        self.sheet_manager._stack.clear()
        self.ticker.cancel_all()
        self.clock.stop()
        self._scheduler.cancel_all()
        self._active_page=None
        self._shell_tween_handle=None
        self._user_name="Guest"
        self.header.set_user("Guest")
        self.statusbar.set_user("Guest")
        self.header.set_course_label("No course")
        self.header.set_exam_countdown("No exam set")
        self.router.clear_cache()
        self._lazy_queue=list(_LAZY_PAGE_KEYS)
        self.clock.start()
        self._show_auth_screen()

    def _on_course_changed(self,_course_id:Any)->None:
        """Refresh header course/exam pills and Home counts when course changes."""
        self._sync_header_course()
        if self.current_page_key=="home":
            home=self.router.get_page("home")
            if home is not None and hasattr(home,"refresh_overview"):
                home.refresh_overview()

    def _on_data_changed(self,_payload:Any)->None:
        """Refresh header course/exam pills and Home overview after mutations."""
        self._sync_header_course()
        if self.current_page_key=="home":
            home=self.router.get_page("home")
            if home is not None and hasattr(home,"refresh_overview"):
                home.refresh_overview()

    def _sync_header_course(self)->None:
        """Update header course chip and exam countdown from active course."""
        course=self.session.current_course()
        if course is None:
            self.header.set_course_label("No course")
            self.header.set_exam_countdown("No exam set")
            return
        self.header.set_course_label(str(course["code"]))
        raw_exam=course.get("exam_date")
        if not raw_exam:
            self.header.set_exam_countdown("No exam set")
            return
        try:
            exam_dt=date.fromisoformat(str(raw_exam)[:10])
            days=(exam_dt-datetime.now(timezone.utc).date()).days
            if days>1:
                self.header.set_exam_countdown(f"{days} days to exam")
            elif days==1:
                self.header.set_exam_countdown("1 day to exam")
            elif days==0:
                self.header.set_exam_countdown("Exam today")
            else:
                self.header.set_exam_countdown("Exam passed")
        except ValueError:
            self.header.set_exam_countdown("No exam set")

    def _close_popover(self)->None:
        """Dismiss any open header popover menu."""
        if self._popover is not None:
            pop=self._popover
            self._popover=None
            pop.close()

    def open_course_menu(self)->PopoverMenu|None:
        """Open course selector dropdown below the header course chip."""
        if self.session.current_user is None:
            return None
        self._close_popover()
        courses=self.session.curriculum.list_courses(self.session.current_user.id)
        active_cid=self.session.current_course_id
        items:list[tuple[str,str,Callable[[],None],bool]]=[]
        for c in courses:
            cid=int(c["id"])
            glyph="check" if cid==active_cid else "book"
            items.append((f"{c['code']} — {c['name']}",glyph,lambda target=cid:self.session.select_course(target),False))
        items.append(("Manage courses","curriculum",lambda:self.navigate("curriculum"),False))
        self._popover=PopoverMenu(
            self,
            anchor=self.header.course_chip,
            items=items,
            width=260,
            on_close=lambda:setattr(self,"_popover",None),
        )
        return self._popover

    def open_profile_menu(self)->PopoverMenu|None:
        """Open profile popover menu below the header avatar chip."""
        user=self.session.current_user
        if user is None:
            return None
        self._close_popover()
        items=[
            ("Profile","person",self.open_profile_sheet,False),
            ("Change Password","shield",self.open_change_password_sheet,False),
            ("Settings","settings",self.open_settings,False),
            ("Switch Account","person",lambda:self.request_sign_out(switch_account=True),False),
            ("Sign Out","logout",lambda:self.request_sign_out(switch_account=False),False),
            ("Delete Account","trash",self.open_delete_account_sheet,True),
        ]
        self._popover=PopoverMenu(
            self,
            anchor=self.header.profile_chip,
            items=items,
            header_title=user.display_name,
            header_subtitle=f"@{user.username}",
            width=232,
            on_close=lambda:setattr(self,"_popover",None),
        )
        return self._popover

    def open_profile_sheet(self)->ProfileSheet|None:
        """Open Profile stats overlay sheet for the signed-in user."""
        user=self.session.current_user
        if user is None:
            return None
        return ProfileSheet(
            self.sheet_manager,
            display_name=user.display_name,
            username=user.username,
            stats=self.session.get_profile_stats(),
            on_change_password=self.open_change_password_sheet,
            has_recovery=self.session.has_recovery_code(),
            on_generate_recovery=self.open_regenerate_recovery_sheet,
            on_delete_account=self.open_delete_account_sheet,
        )

    def open_change_password_sheet(self)->ChangePasswordSheet|None:
        """Open Change Password overlay sheet for the active user."""
        if self.session.current_user is None:
            return None
        return ChangePasswordSheet(
            self.sheet_manager,
            on_change=self.session.change_password,
            on_success=lambda:self.toast.show("Password updated.","success"),
        )

    def open_regenerate_recovery_sheet(self)->RegenerateRecoverySheet|None:
        """Open password confirmation sheet to generate a recovery code."""
        user=self.session.current_user
        if user is None:
            return None
        return RegenerateRecoverySheet(
            self.sheet_manager,
            on_generate=self.session.regenerate_recovery_code,
            on_generated=lambda code:RecoveryCodeSheet(
                self.sheet_manager,
                username=user.username,
                recovery_code=code,
                on_toast=self.toast.show,
            ),
        )

    def open_delete_account_sheet(self)->DeleteAccountSheet|None:
        """Open permanent account deletion confirmation sheet."""
        user=self.session.current_user
        if user is None:
            return None
        return DeleteAccountSheet(
            self.sheet_manager,
            username=user.username,
            on_delete=self.session.delete_account,
            on_success=lambda:self.toast.show("Account deleted.","success"),
        )

    def request_sign_out(self,switch_account:bool=False)->ConfirmSheet|None:
        """Confirm sign out or account switch with dirty-page check."""
        if self.session.current_user is None:
            return None
        if not self._guard_dirty_leave(lambda:self._confirm_sign_out(switch_account)):
            return cast(ConfirmSheet,self.sheet_manager.top_sheet)
        return self._confirm_sign_out(switch_account)

    def _confirm_sign_out(self,switch_account:bool=False)->ConfirmSheet:
        """Show Sign Out / Switch Account confirmation sheet."""
        title="Switch account?" if switch_account else "Sign out of StudyPilot?"
        msg="Sign out of the current account and return to the login screen?" if switch_account else "Sign out and return to the StudyPilot login screen?"
        btn_txt="Switch" if switch_account else "Sign Out"
        return ConfirmSheet(
            self.sheet_manager,
            title=title,
            message=msg,
            ok_text=btn_txt,
            cancel_text="Cancel",
            danger=False,
            on_ok=self.session.logout,
        )

    def _maximize_window(self)->None:
        """Maximize window to fill desktop work area."""
        try:
            if not self._shutting_down and self.winfo_exists():
                self.state("zoomed")
                resync_hover(self)
        except TclError:
            pass

    def _on_root_configure(self,event:Any)->None:
        """Mark AppState.resizing on root size change and settle after 180 ms."""
        if event.widget is not self:
            return
        w=int(getattr(event,"width",0))
        h=int(getattr(event,"height",0))
        if (w,h)==self._last_root_size:
            return
        self._last_root_size=(w,h)
        self.app_state.notify_resize(self._scheduler,self._on_resize_settled)

    def _on_resize_settled(self)->None:
        """Flush deferred canvas updates and resync pointer hover after resize."""
        if self._shutting_down:
            return
        self.auth_page.on_resize_settled()
        home=self.router.get_page("home")
        if home is not None and hasattr(home,"on_resize_settled"):
            home.on_resize_settled(active=(self.current_page_key=="home"))
        curr=self.router.get_page("curriculum")
        if curr is not None and hasattr(curr,"on_resize_settled"):
            curr.on_resize_settled()
        resync_hover(self)

    def _bind_shortcuts(self)->None:
        """Register global keyboard shortcuts and sheet focus/Esc handlers."""
        for digit,page_key in SHORTCUT_TO_KEY.items():
            self.bind(f"<Control-Key-{digit}>",lambda _e,k=page_key:self._guarded_shortcut_nav(k))
        self.bind("<Control-k>",lambda _e:self.open_palette())
        self.bind("<Control-K>",lambda _e:self.open_palette())
        self.bind("<Control-t>",lambda _e:self.toggle_theme())
        self.bind("<Control-T>",lambda _e:self.toggle_theme())
        self.bind("<Control-comma>",lambda _e:self.open_settings())
        self.bind("<Control-slash>",lambda _e:self.open_shortcuts())
        self.bind("<F1>",lambda _e:self.open_shortcuts())
        self.bind("<F11>",lambda _e:self.toggle_fullscreen())
        self.bind("<Control-q>",lambda _e:self.request_exit())
        self.bind("<Control-Q>",lambda _e:self.request_exit())
        self.bind("<Control-Shift-L>",lambda _e:self._guarded_sign_out())
        self.bind("<Control-Shift-l>",lambda _e:self._guarded_sign_out())
        self.bind("<Alt-Left>",lambda _e:self._guarded_history_back())
        self.bind("<Alt-Right>",lambda _e:self._guarded_history_forward())
        self.bind("<Escape>",self._on_escape)
        self.bind("<Return>",self._on_return)
        self.bind("<KP_Enter>",self._on_return)
        self.bind("<Tab>",lambda _e:self._on_tab(False))
        self.bind("<Shift-Tab>",lambda _e:self._on_tab(True))
        for seq in ("<Prior>","<Next>","<Home>","<End>","<Up>","<Down>"):
            self.bind(seq,self._on_scroll_key,add="+")

    def _on_scroll_key(self,event:Any)->str|None:
        """Scroll active sheet or page with keyboard when no text field is focused."""
        try:
            focused=self.focus_get()
            if focused is not None and focused.winfo_class() in ("Entry","TEntry","Text","Spinbox","TSpinbox","TCombobox"):
                return None
        except (TclError,KeyError):
            pass
        keysym=str(getattr(event,"keysym",""))
        top=self.sheet_manager.top_sheet
        if top is not None and hasattr(top,"handle_scroll_key"):
            if top.handle_scroll_key(keysym):
                return "break"
            return None
        if self.active_palette is not None or self.session.current_user is None:
            return None
        cur=self.router.current_page
        host=getattr(cur,"_scroll_host",None) if cur is not None else None
        if host is not None and host.handle_key(keysym):
            return "break"
        return None

    def _guarded_shortcut_nav(self,key:str)->str|None:
        """Block page shortcut navigation while unauthenticated or a modal sheet is open."""
        if self.session.current_user is None or self.sheet_manager.has_open_sheet:
            return "break"
        self.navigate(key)
        return None

    def _guarded_sign_out(self)->str|None:
        """Confirm sign out via Ctrl+Shift+L when signed in and no modal sheet blocks."""
        if self.session.current_user is None or self.sheet_manager.has_open_sheet:
            return "break"
        self.request_sign_out(switch_account=False)
        return None

    def _guarded_history_back(self)->str|None:
        """Navigate back only when signed in and no overlay sheet blocks interaction."""
        if self.session.current_user is None or self.sheet_manager.has_open_sheet:
            return "break"
        self.go_back()
        return None

    def _guarded_history_forward(self)->str|None:
        """Navigate forward only when signed in and no overlay sheet blocks interaction."""
        if self.session.current_user is None or self.sheet_manager.has_open_sheet:
            return "break"
        self.go_forward()
        return None

    def _on_tab(self,reverse:bool)->str|None:
        """Trap Tab traversal inside active overlay sheet when open."""
        if self.sheet_manager.handle_tab(reverse=reverse):
            return "break"
        return None

    def _on_return(self,_event:Any=None)->str|None:
        """Forward Enter to topmost overlay sheet when open."""
        if self.sheet_manager.handle_enter():
            return "break"
        return None

    def _widget_alive(self,widget:Any)->bool:
        """Return True when widget exists safely."""
        try:
            return bool(widget is not None and widget.winfo_exists())
        except TclError:
            return False

    def _guard_dirty_leave(self,proceed:Callable[[],Any])->bool:
        """Intercept leaving a dirty page with a confirmation sheet."""
        current=self.router.current_page
        if current is None or not current.is_dirty():
            return True

        def _discard_and_proceed()->None:
            current.discard()
            proceed()

        ConfirmSheet(
            self.sheet_manager,
            title="Unsaved changes",
            message="Unsaved changes: leaving will discard them.",
            ok_text="OK",
            cancel_text="Cancel",
            danger=False,
            on_ok=_discard_and_proceed,
        )
        return False

    def _on_escape(self,_event:Any=None)->str:
        """Handle Esc globally in strict priority: popover/overlay -> input -> task -> back -> exit."""
        if self._popover is not None:
            self._close_popover()
            return "break"
        if self.active_palette is not None:
            self.active_palette.close()
            return "break"
        if self.sheet_manager.close_top():
            return "break"

        try:
            focused=self.focus_get()
        except (TclError,KeyError):
            focused=None
        if focused is not None:
            cls_name=focused.winfo_class().lower()
            if "entry" in cls_name:
                val=str(getattr(focused,"get")())
                if val:
                    getattr(focused,"delete")(0,"end")
                else:
                    self.focus_set()
                return "break"
            if cls_name=="text":
                val=str(getattr(focused,"get")("1.0","end-1c"))
                if val:
                    getattr(focused,"delete")("1.0","end")
                else:
                    self.focus_set()
                return "break"

        if self.session.current_user is None:
            self.request_exit()
            return "break"

        if self._cancellable_task is not None:
            task_label,cancel_cb=self._cancellable_task
            ConfirmSheet(
                self.sheet_manager,
                title="Cancel task?",
                message=f"Stop {task_label}?",
                ok_text="Stop",
                cancel_text="Keep Running",
                danger=True,
                on_ok=cancel_cb,
            )
            return "break"

        if self.router.can_back():
            self.go_back()
            return "break"

        self.request_exit()
        return "break"

    def set_cancellable_task(self,label:str|None,cancel_cb:Callable[[],None]|None=None)->None:
        """Register or clear a cancellable background operation for Esc handling."""
        if label and cancel_cb is not None:
            self._cancellable_task=(label,cancel_cb)
        else:
            self._cancellable_task=None

    def _on_route_changed(self,key:str,page:BasePage)->None:
        """Display routed page instantaneously and sync rail, header, and hover."""
        self.toast.clear_all()
        if self._active_page is not None and self._active_page is not page:
            self._active_page.on_hide()
        self._active_page=page
        host=getattr(page,"_scroll_host",page)
        if not getattr(host,"_placed_once",False):
            host.place(x=0,y=0,relwidth=1.0,relheight=1.0)
            setattr(host,"_placed_once",True)
        host.lift()
        if hasattr(host,"scroll_to_top"):
            host.scroll_to_top()
        page.on_show()

        item=NAV_MAP[key]
        self.rail.set_active(key)
        self.header.set_page_info(item.label,item.breadcrumb)
        self.header.set_history_state(self.router.can_back(),self.router.can_forward())
        resync_hover(self)

    @property
    def current_page_key(self)->str:
        """Return currently visible route key."""
        return self.router.current_key

    @property
    def theme_mode(self)->str:
        """Return active appearance mode."""
        return self._theme_mode

    @property
    def daily_study_hours(self)->float:
        """Return configured default daily study hours."""
        return self._daily_study_hours

    @property
    def confirm_on_exit(self)->bool:
        """Return whether closing StudyPilot prompts for confirmation."""
        return self._confirm_on_exit

    @property
    def active_sheet(self)->OverlaySheet|None:
        """Return topmost overlay sheet if open."""
        return self.sheet_manager.top_sheet

    @property
    def active_palette(self)->CommandPalette|None:
        """Return open Command Palette overlay if alive."""
        if self._widget_alive(self._palette):
            return self._palette
        return None

    def navigate(self,key:str)->None:
        """Route to the specified page key through the central Router when signed in."""
        if self.session.current_user is None or key not in NAV_MAP:
            return
        self.router.show(key)

    def go_back(self)->None:
        """Navigate backward through router history."""
        if self.router.can_back():
            self.router.back()

    def go_forward(self)->None:
        """Navigate forward through router history."""
        if self.router.can_forward():
            self.router.forward()

    def toggle_fullscreen(self)->None:
        """Toggle F11 fullscreen window mode."""
        self._fullscreen=not self._fullscreen
        try:
            self.attributes("-fullscreen",self._fullscreen)
            resync_hover(self)
        except TclError:
            pass

    def build_commands(self)->tuple[CommandEntry,...]:
        """Build command list exposed inside the Ctrl+K Command Palette."""
        entries:list[CommandEntry]=[]
        for item in NAV_ITEMS:
            entries.append(
                CommandEntry(
                    key=item.key,
                    label=item.label,
                    description=item.subtitle,
                    icon_name=item.icon_name,
                    shortcut=item.shortcut,
                    category="Pages",
                    action=lambda k=item.key:self.navigate(k),
                )
            )
        entries.extend(
            (
                CommandEntry(
                    key="toggle_theme",
                    label="Toggle Theme",
                    description="Switch immediately between Dark and Light mode",
                    icon_name="sun" if self._theme_mode=="Dark" else "moon",
                    shortcut="Ctrl+T",
                    category="Actions",
                    action=self.toggle_theme,
                ),
                CommandEntry(
                    key="open_settings",
                    label="Open Settings",
                    description="Theme, animations, daily hours, and exit confirmation",
                    icon_name="settings",
                    shortcut="Ctrl+,",
                    category="Actions",
                    action=self.open_settings,
                ),
                CommandEntry(
                    key="shortcuts",
                    label="Keyboard Shortcuts",
                    description="View all navigation and overlay keybindings",
                    icon_name="shortcuts",
                    shortcut="F1",
                    category="Actions",
                    action=self.open_shortcuts,
                ),
                CommandEntry(
                    key="fullscreen",
                    label="Toggle Fullscreen",
                    description="Enter or exit fullscreen display mode",
                    icon_name="fullscreen",
                    shortcut="F11",
                    category="Actions",
                    action=self.toggle_fullscreen,
                ),
                CommandEntry(
                    key="sign_out",
                    label="Sign Out",
                    description="Sign out of the current account and return to login",
                    icon_name="logout",
                    shortcut="Ctrl+Shift+L",
                    category="Actions",
                    action=self.request_sign_out,
                ),
                CommandEntry(
                    key="exit",
                    label="Exit StudyPilot",
                    description="Save preferences and close the application",
                    icon_name="exit",
                    shortcut="Ctrl+Q",
                    category="Actions",
                    action=self.request_exit,
                ),
            )
        )
        return tuple(entries)

    def open_palette(self)->CommandPalette|None:
        """Open the cached Ctrl+K Command Palette overlay."""
        if self._shutting_down or self.session.current_user is None or self.sheet_manager.has_open_sheet:
            return None
        if self.active_palette is not None:
            return self.active_palette

        if self._palette_cache is not None and self._widget_alive(self._palette_cache):
            palette=self._palette_cache
            palette.show()
        else:
            palette=CommandPalette(self,entries=self.build_commands(),on_close=self._on_palette_closed)
            self._palette_cache=palette
        self._palette=palette
        resync_hover(self)
        return palette

    def apply_appearance_mode(self,mode:str,persist:bool=True)->None:
        """Switch appearance mode live across CTk widgets and Canvas listeners."""
        self._theme_mode=apply_theme(mode)
        self.header.update_theme_icon(self._theme_mode)
        self.auth_page.update_theme_icon(self._theme_mode)
        if persist:
            self._settings["theme_mode"]=self._theme_mode
            self._persist_settings()
        resync_hover(self)

    def toggle_theme(self)->None:
        """Toggle Dark/Light for the current session only (never persisted)."""
        self.apply_appearance_mode(toggle_mode(self._theme_mode),persist=False)

    def open_settings(self)->SettingsSheet|None:
        """Open the in-window Settings overlay sheet."""
        if self.active_palette is not None:
            self.active_palette.close()
        if isinstance(self.sheet_manager.top_sheet,SettingsSheet):
            return self.sheet_manager.top_sheet

        def _save(payload:dict[str,Any])->None:
            self._animations_enabled=bool(payload["animations_enabled"])
            self.app_state.animations_enabled=self._animations_enabled
            self._daily_study_hours=float(payload["daily_study_hours"])
            self._confirm_on_exit=bool(payload["confirm_on_exit"])
            self._time_format=str(payload.get("time_format",self._time_format))
            self.clock.set_time_format(self._time_format)
            self._settings["animations_enabled"]=self._animations_enabled
            self._settings["daily_study_hours"]=self._daily_study_hours
            self._settings["confirm_on_exit"]=self._confirm_on_exit
            self._settings["time_format"]=self._time_format
            self.apply_appearance_mode(str(payload["theme_mode"]),persist=True)

        def _preview(theme_val:str)->None:
            self._theme_mode=apply_theme(theme_val)
            self.header.update_theme_icon(self._theme_mode)

        current={
            "theme_mode":self._theme_mode,
            "animations_enabled":self._animations_enabled,
            "daily_study_hours":self._daily_study_hours,
            "confirm_on_exit":self._confirm_on_exit,
            "time_format":self._time_format,
        }
        return SettingsSheet(
            self.sheet_manager,
            current_settings=current,
            on_save=_save,
            on_preview_theme=_preview,
            on_open_shortcuts=self.open_shortcuts,
            on_open_about=self.open_about,
        )

    def open_shortcuts(self)->ShortcutsSheet|None:
        """Open the in-window Keyboard Shortcuts overlay sheet."""
        if self.active_palette is not None:
            self.active_palette.close()
        if isinstance(self.sheet_manager.top_sheet,ShortcutsSheet):
            return self.sheet_manager.top_sheet
        return ShortcutsSheet(self.sheet_manager)

    def open_about(self)->AboutSheet|None:
        """Open the in-window About overlay sheet."""
        if self.active_palette is not None:
            self.active_palette.close()
        if isinstance(self.sheet_manager.top_sheet,AboutSheet):
            return self.sheet_manager.top_sheet
        return AboutSheet(self.sheet_manager,on_open_shortcuts=self.open_shortcuts)

    def request_exit(self)->ConfirmSheet|None:
        """Protect dirty edits, honor confirm_on_exit, and close or confirm cleanly."""
        if self._shutting_down:
            return None
        if self.active_palette is not None:
            self.active_palette.close()
        if isinstance(self.sheet_manager.top_sheet,ConfirmSheet):
            return self.sheet_manager.top_sheet
        if not self._guard_dirty_leave(self._proceed_exit):
            return cast(ConfirmSheet,self.sheet_manager.top_sheet)
        return self._proceed_exit()

    def _proceed_exit(self)->ConfirmSheet|None:
        """Show Exit confirmation sheet or shut down directly when disabled."""
        if not self._confirm_on_exit:
            self.shutdown()
            return None
        if isinstance(self.sheet_manager.top_sheet,ConfirmSheet):
            return self.sheet_manager.top_sheet
        return ConfirmSheet(
            self.sheet_manager,
            title="Exit StudyPilot?",
            message="Are you sure you want to close StudyPilot? Your preferences and local database will be saved cleanly.",
            ok_text="Exit",
            cancel_text="Cancel",
            danger=True,
            on_ok=self.shutdown,
        )

    def _persist_settings(self)->None:
        """Save persisted preferences (never overwriting saved startup theme with session toggle)."""
        self._settings["animations_enabled"]=self._animations_enabled
        self._settings["daily_study_hours"]=self._daily_study_hours
        self._settings["confirm_on_exit"]=self._confirm_on_exit
        self._settings["time_format"]=self._time_format
        save_settings(self._settings)

    def shutdown(self)->None:
        """Close sheets, cancel ticker/timers, save settings, close DB, and destroy window."""
        if self._shutting_down:
            return
        self._shutting_down=True
        try:
            self.withdraw()
        except TclError:
            pass
        if self._splash is not None:
            self._splash.force_close()
            self._splash=None
        if self._palette is not None:
            pal=self._palette
            self._palette=None
            pal.close(destroy=True)
        if self._palette_cache is not None:
            pc=self._palette_cache
            self._palette_cache=None
            pc.close(destroy=True)
        self._close_popover()
        self.clock.stop()
        self.toast.clear_all()
        for unsub in getattr(self,"_session_unsubs",[]):
            unsub()
        self.sheet_manager._stack.clear()
        try:
            self.auth_page.dispose()
        except Exception:
            pass
        for page in list(self.router.pages.values()):
            try:
                page.dispose()
            except Exception:
                pass
        clear_theme_listeners()
        clear_hover_targets()
        AppearanceModeTracker.callback_list.clear()
        ScalingTracker.window_widgets_dict.clear()
        self.ticker.cancel_all()
        self._scheduler.cancel_all()
        self._persist_settings()
        close_database()
        try:
            pending=self.tk.call("after","info")
            for job_id in pending:
                try:
                    self.after_cancel(job_id)
                except TclError:
                    pass
        except TclError:
            pass
        try:
            self.quit()
        except TclError:
            pass
        try:
            if self.winfo_exists():
                self.destroy()
        except TclError:
            pass
        close_logging()
