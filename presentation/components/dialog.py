"""In-window stacked overlay sheet system and Aurora Study sheets."""

from collections.abc import Callable
from config import APP_NAME,APP_VERSION,ASSETS_DIR,ICON_PATH
from customtkinter import BooleanVar,CTkCheckBox,CTkEntry,CTkFrame,CTkImage,CTkLabel,CTkProgressBar,CTkSegmentedButton,CTkSlider,CTkSwitch,DoubleVar,StringVar
from PIL import Image
from presentation.animations import Ticker
from presentation.components.button import HoverButton
from presentation.components.interaction import resync_hover
from presentation.components.scroll_frame import CanvasScrollFrame
from presentation.settings_store import DEFAULT_CONFIRM_EXIT,DEFAULT_DAILY_HOURS,DEFAULT_TIME_FORMAT,get_confirm_on_exit,get_daily_study_hours,get_time_format
from presentation.theme import ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_BTN,ACCENT_SOFT,BG,BORDER,BORDER_STRONG,DANGER,DANGER_SOFT,DEFAULT_THEME,FONTS,icon,icon_font,MUTED,pick,RADIUS_LG,RADIUS_MD,RAISED,register_theme_listener,SCRIM,SUCCESS,SURFACE,TEXT,THEME_MODES,unregister_theme_listener,WARNING
from re import search as re_search
from service.exceptions import AuthError,LockedError,ValidationError
from tkinter import Frame,Label,Misc,TclError
from tkinter.filedialog import asksaveasfilename
from typing import Any

class SheetManager:
    """Coordinates stacked in-window modal overlay sheets and focus trapping."""

    def __init__(
        self,
        root:Misc,
        ticker:Ticker,
        animations_enabled:Callable[[],bool]|None=None,
        on_push:Callable[[],None]|None=None,
    )->None:
        """Create sheet manager attached to root window."""
        self._root=root
        self._ticker=ticker
        self._animations_enabled=animations_enabled if animations_enabled is not None else (lambda:True)
        self._on_push=on_push
        self._stack:list[OverlaySheet]=[]
        self._prior_focus:Misc|None=None

    @property
    def has_open_sheet(self)->bool:
        """Return True when at least one overlay sheet is active."""
        return bool(self._stack)

    @property
    def top_sheet(self)->"OverlaySheet|None":
        """Return topmost active sheet or None."""
        return self._stack[-1] if self._stack else None

    @property
    def stack_depth(self)->int:
        """Return number of currently stacked sheets."""
        return len(self._stack)

    def push(self,sheet:"OverlaySheet")->None:
        """Display sheet on top of stack and trap focus inside it."""
        if self._on_push is not None:
            self._on_push()
        if not self._stack:
            try:
                focused=self._root.focus_get()
                if focused is not None and not str(focused).startswith(str(sheet)):
                    self._prior_focus=focused
            except (TclError,KeyError):
                self._prior_focus=None
        else:
            prev=self._stack[-1]
            prev.on_obscured()

        self._stack.append(sheet)
        sheet.mount(self._animations_enabled())
        resync_hover(self._root)

    def remove(self,sheet:"OverlaySheet")->None:
        """Remove a closed sheet and restore top focus."""
        if sheet in self._stack:
            self._stack.remove(sheet)
        resync_hover(self._root)
        if self._stack:
            top=self._stack[-1]
            top.on_revealed()
        elif self._prior_focus is not None:
            target=self._prior_focus
            self._prior_focus=None
            try:
                if target.winfo_exists():
                    target.focus_set()
                    return
            except TclError:
                pass
            self._focus_root()
        else:
            self._focus_root()

    def _focus_root(self)->None:
        """Return keyboard focus safely to the root window."""
        try:
            if self._root.winfo_exists():
                self._root.focus_set()
        except TclError:
            pass

    def close_top(self)->bool:
        """Close only the topmost sheet and return True if one existed."""
        if not self._stack:
            return False
        self._stack[-1].close()
        return True

    def close_all(self)->None:
        """Close all open sheets top-first during shutdown."""
        for sheet in list(reversed(self._stack)):
            if hasattr(sheet,"_dirty_ok"):
                sheet._dirty_ok=True
            sheet.close()
        self._stack.clear()

    def handle_enter(self)->bool:
        """Forward Enter key to the topmost sheet when open."""
        if not self._stack:
            return False
        self._stack[-1].on_enter()
        return True

    def handle_tab(self,reverse:bool=False)->bool:
        """Keep Tab/Shift-Tab focus strictly inside the topmost sheet."""
        if not self._stack:
            return False
        self._stack[-1].cycle_focus(reverse=reverse)
        return True

class OverlaySheet:
    """Base in-window modal card rendered over a full-window dim scrim."""

    def __init__(
        self,
        manager:SheetManager,
        title:str,
        subtitle:str="",
        width:int=500,
        height:int=360,
        icon_name:str="info",
        danger:bool=False,
    )->None:
        """Create an overlay sheet bound to manager."""
        self._manager=manager
        self._root=manager._root
        self._ticker=manager._ticker
        self._width=width
        self._height=height
        self._closed=False
        self._anim_handle:int|None=None
        self._focus_widgets:list[Misc]=[]

        self.scrim=Frame(self._root,bg=pick(SCRIM),bd=0,highlightthickness=0)
        self.scrim.bind("<ButtonRelease-1>",self._on_scrim_click,add="+")
        self._theme_cb=self._on_theme_changed
        register_theme_listener(self._theme_cb)

        self.card=CTkFrame(
            self.scrim,
            width=width,
            height=height,
            fg_color=SURFACE,
            border_color=BORDER_STRONG,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        self.card.pack_propagate(False)
        self.card.grid_propagate(False)
        self.card.grid_columnconfigure(0,weight=1)
        self.card.grid_rowconfigure(2,weight=1)

        header=CTkFrame(self.card,fg_color="transparent")
        header.grid(row=0,column=0,sticky="ew",padx=22,pady=(18,10))
        header.grid_columnconfigure(1,weight=1)

        badge=CTkFrame(
            header,
            width=38,
            height=38,
            fg_color=DANGER_SOFT if danger else ACCENT_SOFT,
            corner_radius=RADIUS_MD,
        )
        badge.grid(row=0,column=0,padx=(0,12),sticky="n")
        badge.grid_propagate(False)
        badge.grid_columnconfigure(0,weight=1)
        badge.grid_rowconfigure(0,weight=1)
        CTkLabel(
            badge,
            text=icon(icon_name),
            font=icon_font(17),
            text_color=DANGER if danger else ACCENT,
        ).grid(row=0,column=0)

        title_wrap=CTkFrame(header,fg_color="transparent")
        title_wrap.grid(row=0,column=1,sticky="ew")
        CTkLabel(title_wrap,text=title,font=FONTS["h2"],text_color=TEXT,anchor="w").pack(anchor="w")
        if subtitle:
            CTkLabel(title_wrap,text=subtitle,font=FONTS["small"],text_color=MUTED,anchor="w").pack(anchor="w",pady=(1,0))

        self.close_x_btn=HoverButton(
            header,
            text=icon("close"),
            command=self.close,
            variant="ghost",
            width=32,
            height=32,
            corner_radius=RADIUS_MD,
            font=icon_font(13),
        )
        self.close_x_btn.grid(row=0,column=2,sticky="ne",padx=(8,0))

        self._divider=Frame(self.card,height=1,bg=pick(BORDER),bd=0,highlightthickness=0)
        self._divider.grid(row=1,column=0,sticky="ew",padx=22)

        self._body_scroll=CanvasScrollFrame(self.card,bg_token=SURFACE,fill_viewport=True)
        self._body_scroll.grid(row=2,column=0,sticky="nsew",padx=22,pady=(14,10))
        self.body=self._body_scroll.content
        self.scrim.bind("<Configure>",self._on_scrim_resize,add="+")

        self.footer=CTkFrame(self.card,fg_color="transparent")
        self.footer.grid(row=3,column=0,sticky="ew",padx=22,pady=(4,18))
        self.footer.grid_columnconfigure(0,weight=1)

    def _on_theme_changed(self,mode:str)->None:
        """Keep native scrim and static shortcut labels synchronized on theme changes."""
        try:
            if not self._closed and self.scrim.winfo_exists():
                self.scrim.configure(bg=pick(SCRIM,mode))
            if not self._closed and self._divider.winfo_exists():
                self._divider.configure(bg=pick(BORDER,mode))
            if hasattr(self,"_shortcut_widgets"):
                ac=pick(ACCENT,mode)
                sf=pick(SURFACE,mode)
                tx=pick(TEXT,mode)
                rs=pick(RAISED,mode)
                for k_lbl,d_lbl in self._shortcut_widgets:
                    if k_lbl.winfo_exists():
                        k_lbl.configure(fg=ac,bg=sf)
                    if d_lbl.winfo_exists():
                        d_lbl.configure(fg=tx,bg=rs)
        except TclError:
            pass

    def _on_scrim_click(self,event:Any)->None:
        """Close sheet when clicking on the dim scrim outside the card."""
        try:
            if self._closed or not self.card.winfo_exists():
                return
            scrim_targets=(self.scrim,getattr(self.scrim,"_canvas",None))
            if getattr(event,"widget",None) in scrim_targets:
                self.close()
                return
            x0=self.card.winfo_rootx()
            y0=self.card.winfo_rooty()
            inside=x0<=event.x_root<x0+self.card.winfo_width() and y0<=event.y_root<y0+self.card.winfo_height()
            if not inside:
                self.close()
        except TclError:
            pass

    def _on_scrim_resize(self,event:Any)->None:
        """Clamp sheet card dimensions so header and footer stay visible on small windows."""
        if self._closed:
            return
        try:
            sw=max(420,int(getattr(event,"width",0)))
            sh=max(340,int(getattr(event,"height",0)))
            cw=min(self._width,sw-36)
            ch=min(self._height,sh-36)
            if self.card.winfo_exists():
                self.card.configure(width=cw,height=ch)
        except TclError:
            pass

    def handle_scroll_key(self,keysym:str)->bool:
        """Forward keyboard scroll keys to sheet body scroll container."""
        return self._body_scroll.handle_key(keysym)

    def mount(self,animate:bool=True)->None:
        """Place scrim and card over the window with optional entrance slide."""
        try:
            sw=max(420,self._root.winfo_width())
            sh=max(340,self._root.winfo_height())
            self.card.configure(width=min(self._width,sw-36),height=min(self._height,sh-36))
            self.scrim.place(x=0,y=0,relwidth=1.0,relheight=1.0)
            self.scrim.lift()
            if animate:
                self.card.place(relx=0.5,rely=0.5,y=18,anchor="center")

                def _step(offset_y:float)->None:
                    try:
                        if not self._closed and self.card.winfo_exists():
                            self.card.place_configure(relx=0.5,rely=0.5,y=int(round(offset_y)),anchor="center")
                    except TclError:
                        pass

                self._anim_handle=self._ticker.start(18.0,0.0,140,_step,replace_handle=self._anim_handle)
            else:
                self.card.place(relx=0.5,rely=0.5,y=0,anchor="center")
            self.focus_initial()
        except TclError:
            pass

    def register_focusable(self,*widgets:Misc)->None:
        """Register ordered widgets included in sheet focus trapping."""
        for widget in widgets:
            if widget not in self._focus_widgets:
                self._focus_widgets.append(widget)

    def focus_initial(self)->None:
        """Focus the primary widget inside this sheet."""
        for widget in self._focus_widgets or [self.close_x_btn]:
            try:
                if widget.winfo_exists():
                    widget.focus_set()
                    return
            except TclError:
                pass
        try:
            self.card.focus_set()
        except TclError:
            pass

    def cycle_focus(self,reverse:bool=False)->None:
        """Move focus to next or previous control trapped inside the sheet."""
        alive=[w for w in self._focus_widgets if self._exists(w)]
        if not alive:
            self.focus_initial()
            return
        try:
            current=self._root.focus_get()
        except (TclError,KeyError):
            current=None
        if current in alive:
            idx=alive.index(current)
            nxt=(idx-1 if reverse else idx+1)%len(alive)
        else:
            nxt=-1 if reverse else 0
        try:
            alive[nxt].focus_set()
        except TclError:
            pass

    def _exists(self,widget:Misc)->bool:
        """Return True if widget exists."""
        try:
            return bool(widget.winfo_exists())
        except TclError:
            return False

    def on_obscured(self)->None:
        """Hide lower sheet temporarily when another sheet pushes above it."""
        try:
            if self.scrim.winfo_exists():
                self.scrim.place_forget()
        except TclError:
            pass

    def on_revealed(self)->None:
        """Restore sheet visibility when upper sheet closes."""
        try:
            if not self._closed and self.scrim.winfo_exists():
                self.scrim.place(x=0,y=0,relwidth=1.0,relheight=1.0)
                self.scrim.lift()
                self.focus_initial()
        except TclError:
            pass

    def on_enter(self)->None:
        """Handle Enter key inside the sheet."""
        self.close()

    def winfo_exists(self)->bool:
        """Report whether sheet scrim still exists."""
        try:
            return (not self._closed) and bool(self.scrim.winfo_exists())
        except TclError:
            return False

    def close(self)->None:
        """Destroy sheet widgets and pop from SheetManager."""
        if self._closed:
            return
        self._closed=True
        if self._anim_handle is not None:
            self._ticker.cancel(self._anim_handle)
            self._anim_handle=None
        unregister_theme_listener(self._theme_cb)
        self._body_scroll.dispose()
        try:
            if self.scrim.winfo_exists():
                self.scrim.destroy()
        except TclError:
            pass
        self._manager.remove(self)

class ConfirmSheet(OverlaySheet):
    """Generic in-window confirmation sheet with Enter=OK and Esc=Cancel."""

    def __init__(
        self,
        manager:SheetManager,
        title:str,
        message:str,
        ok_text:str="OK",
        cancel_text:str="Cancel",
        danger:bool=False,
        on_ok:Callable[[],None]|None=None,
        on_cancel:Callable[[],None]|None=None,
        subtitle:str="",
    )->None:
        """Create confirmation overlay sheet."""
        super().__init__(
            manager,
            title=title,
            subtitle=subtitle,
            width=450,
            height=230 if not subtitle else 250,
            icon_name="exit" if danger else "info",
            danger=danger,
        )
        self._on_ok=on_ok
        self._on_cancel=on_cancel
        self._confirmed=False

        CTkLabel(
            self.body,
            text=message,
            font=FONTS["body"],
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=396,
        ).grid(row=0,column=0,sticky="nw",pady=(4,0))

        btns=CTkFrame(self.footer,fg_color="transparent")
        btns.grid(row=0,column=0,sticky="e")

        self.cancel_btn=HoverButton(btns,text=cancel_text,command=self.cancel,variant="secondary",width=108,height=36)
        self.cancel_btn.grid(row=0,column=0,padx=(0,10))

        self.ok_btn=HoverButton(
            btns,
            text=ok_text,
            command=self.confirm,
            variant="danger" if danger else "accent",
            width=108,
            height=36,
        )
        self.ok_btn.grid(row=0,column=1)

        self.register_focusable(self.ok_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def confirm(self)->None:
        """Close sheet and run on_ok callback."""
        if self._closed:
            return
        self._confirmed=True
        cb=self._on_ok
        self.close()
        if cb is not None:
            cb()

    def cancel(self)->None:
        """Cancel and close confirmation sheet."""
        self.close()

    def on_enter(self)->None:
        """Confirm on Enter key."""
        self.confirm()

    def close(self)->None:
        """Run on_cancel if closed without confirming."""
        cb=None if (self._confirmed or self._closed) else self._on_cancel
        super().close()
        if cb is not None:
            cb()

class SettingsSheet(OverlaySheet):
    """In-window Settings sheet with live theme preview, study hours, and exit toggle."""

    def __init__(
        self,
        manager:SheetManager,
        current_settings:dict[str,Any],
        on_save:Callable[[dict[str,Any]],None],
        on_preview_theme:Callable[[str],None],
        on_open_shortcuts:Callable[[],None],
        on_open_about:Callable[[],None],
    )->None:
        """Create the Settings overlay sheet."""
        super().__init__(
            manager,
            title="Settings",
            subtitle="Configure appearance, animations, and study planning defaults",
            width=540,
            height=562,
            icon_name="settings",
        )
        self._orig_theme=str(current_settings.get("theme_mode",DEFAULT_THEME))
        self._on_save=on_save
        self._on_preview=on_preview_theme
        self._saved=False

        self._theme_var=StringVar(value=self._orig_theme)
        self._anim_var=BooleanVar(value=bool(current_settings.get("animations_enabled",True)))
        self._hours_var=DoubleVar(value=get_daily_study_hours(current_settings))
        self._confirm_exit_var=BooleanVar(value=get_confirm_on_exit(current_settings))
        init_tf=get_time_format(current_settings)
        self._time_fmt_var=StringVar(value="24-hour" if init_tf=="24h" else "12-hour")

        # Appearance Theme card
        theme_box=CTkFrame(self.body,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        theme_box.grid(row=0,column=0,sticky="ew",pady=(0,10))
        theme_box.grid_columnconfigure(0,weight=1)

        t_head=CTkFrame(theme_box,fg_color="transparent")
        t_head.grid(row=0,column=0,sticky="ew",padx=14,pady=(12,6))
        t_head.grid_columnconfigure(0,weight=1)
        CTkLabel(t_head,text="Appearance Theme",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        CTkLabel(t_head,text="Applies live without restart",font=FONTS["caption"],text_color=MUTED,anchor="e").grid(row=0,column=1,sticky="e")

        self.theme_seg=CTkSegmentedButton(
            theme_box,
            values=list(THEME_MODES),
            variable=self._theme_var,
            command=self._handle_theme_preview,
            selected_color=("#D7CFFF","#5B3FE0"),
            selected_hover_color=("#C4B6FF","#4C31C7"),
            unselected_color=SURFACE,
            unselected_hover_color=BORDER,
            fg_color=SURFACE,
            text_color=TEXT,
            height=34,
            font=FONTS["small_bold"],
        )
        self.theme_seg.grid(row=1,column=0,sticky="ew",padx=14,pady=(0,12))

        # Behavior & study defaults card
        prefs_box=CTkFrame(self.body,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        prefs_box.grid(row=1,column=0,sticky="ew",pady=(0,8))
        prefs_box.grid_columnconfigure(0,weight=1)

        anim_row=CTkFrame(prefs_box,fg_color="transparent")
        anim_row.grid(row=0,column=0,sticky="ew",padx=14,pady=(12,8))
        anim_row.grid_columnconfigure(0,weight=1)
        CTkLabel(anim_row,text="UI Animations",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.anim_switch=CTkSwitch(
            anim_row,
            text="",
            variable=self._anim_var,
            onvalue=True,
            offvalue=False,
            progress_color=ACCENT_BTN,
            width=46,
        )
        self.anim_switch.grid(row=0,column=1,sticky="e")

        CTkFrame(prefs_box,height=1,fg_color=BORDER,corner_radius=0).grid(row=1,column=0,sticky="ew",padx=14)

        hours_wrap=CTkFrame(prefs_box,fg_color="transparent")
        hours_wrap.grid(row=2,column=0,sticky="ew",padx=14,pady=(10,10))
        hours_wrap.grid_columnconfigure(0,weight=1)

        hours_head=CTkFrame(hours_wrap,fg_color="transparent")
        hours_head.grid(row=0,column=0,sticky="ew")
        hours_head.grid_columnconfigure(0,weight=1)
        CTkLabel(hours_head,text="Default daily study hours",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self._hours_lbl=CTkLabel(
            hours_head,
            text=f"{self._hours_var.get():.1f} hrs",
            font=FONTS["mono_small"],
            text_color=ACCENT,
            fg_color=SURFACE,
            corner_radius=6,
            padx=8,
            pady=2,
        )
        self._hours_lbl.grid(row=0,column=1,sticky="e")

        self.hours_slider=CTkSlider(
            hours_wrap,
            from_=1.0,
            to=12.0,
            number_of_steps=22,
            variable=self._hours_var,
            command=self._on_hours_changed,
            progress_color=ACCENT_BTN,
            button_color=ACCENT,
            button_hover_color=ACCENT_BTN,
            fg_color=SURFACE,
        )
        self.hours_slider.grid(row=1,column=0,sticky="ew",pady=(8,2))

        CTkFrame(prefs_box,height=1,fg_color=BORDER,corner_radius=0).grid(row=3,column=0,sticky="ew",padx=14)

        exit_row=CTkFrame(prefs_box,fg_color="transparent")
        exit_row.grid(row=4,column=0,sticky="ew",padx=14,pady=(10,12))
        exit_row.grid_columnconfigure(0,weight=1)
        CTkLabel(exit_row,text="Confirm before exit",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.confirm_exit_switch=CTkSwitch(
            exit_row,
            text="",
            variable=self._confirm_exit_var,
            onvalue=True,
            offvalue=False,
            progress_color=ACCENT_BTN,
            width=46,
        )
        self.confirm_exit_switch.grid(row=0,column=1,sticky="e")

        CTkFrame(prefs_box,height=1,fg_color=BORDER,corner_radius=0).grid(row=5,column=0,sticky="ew",padx=14)

        time_row=CTkFrame(prefs_box,fg_color="transparent")
        time_row.grid(row=6,column=0,sticky="ew",padx=14,pady=(10,12))
        time_row.grid_columnconfigure(0,weight=1)
        CTkLabel(time_row,text="Clock format",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.time_fmt_seg=CTkSegmentedButton(
            time_row,
            values=["12-hour","24-hour"],
            variable=self._time_fmt_var,
            selected_color=("#D7CFFF","#5B3FE0"),
            selected_hover_color=("#C4B6FF","#4C31C7"),
            unselected_color=SURFACE,
            unselected_hover_color=BORDER,
            fg_color=SURFACE,
            text_color=TEXT,
            height=28,
            width=168,
            font=FONTS["small_bold"],
        )
        self.time_fmt_seg.grid(row=0,column=1,sticky="e")

        reset_row=CTkFrame(self.body,fg_color="transparent")
        reset_row.grid(row=2,column=0,sticky="w",pady=(2,0))
        self.reset_btn=HoverButton(
            reset_row,
            text="Reset to defaults",
            command=self.reset_defaults,
            variant="ghost",
            height=26,
            width=126,
            text_color=ACCENT,
            font=FONTS["small_bold"],
        )
        self.reset_btn.grid(row=0,column=0,sticky="w")

        # Footer: left (Shortcuts, About) | right (Cancel, Save Changes)
        left_foot=CTkFrame(self.footer,fg_color="transparent")
        left_foot.grid(row=0,column=0,sticky="w")

        self.shortcuts_btn=HoverButton(
            left_foot,
            text="Keyboard Shortcuts",
            command=on_open_shortcuts,
            variant="surface",
            height=34,
            width=140,
            font=FONTS["small_bold"],
        )
        self.shortcuts_btn.grid(row=0,column=0,padx=(0,8))

        self.about_btn=HoverButton(
            left_foot,
            text="About",
            command=on_open_about,
            variant="surface",
            height=34,
            width=76,
            font=FONTS["small_bold"],
        )
        self.about_btn.grid(row=0,column=1)

        right_foot=CTkFrame(self.footer,fg_color="transparent")
        right_foot.grid(row=0,column=1,sticky="e")

        self.cancel_btn=HoverButton(right_foot,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,padx=(0,8))

        self.save_btn=HoverButton(right_foot,text="Save Changes",command=self.save,variant="accent",width=122,height=34)
        self.save_btn.grid(row=0,column=1)

        self.register_focusable(
            self.save_btn,
            self.cancel_btn,
            self.anim_switch,
            self.hours_slider,
            self.confirm_exit_switch,
            self.reset_btn,
            self.shortcuts_btn,
            self.about_btn,
            self.close_x_btn,
        )
        manager.push(self)

    def _on_hours_changed(self,value:float)->None:
        """Update displayed hours badge snapped to 0.5 increments."""
        snapped=round(float(value)*2.0)/2.0
        self._hours_var.set(snapped)
        self._hours_lbl.configure(text=f"{snapped:.1f} hrs")

    def _handle_theme_preview(self,value:str)->None:
        """Apply theme live as preview while Settings sheet remains open."""
        self._on_preview(value)

    def reset_defaults(self)->None:
        """Restore default preference values in the sheet and preview live."""
        self._theme_var.set(DEFAULT_THEME)
        self._anim_var.set(True)
        self._hours_var.set(DEFAULT_DAILY_HOURS)
        self._hours_lbl.configure(text=f"{DEFAULT_DAILY_HOURS:.1f} hrs")
        self._confirm_exit_var.set(DEFAULT_CONFIRM_EXIT)
        self._time_fmt_var.set("12-hour" if DEFAULT_TIME_FORMAT=="12h" else "24-hour")
        self._on_preview(DEFAULT_THEME)

    def save(self)->None:
        """Persist edited preferences and close Settings sheet."""
        if self._closed:
            return
        self._saved=True
        payload={
            "theme_mode":self._theme_var.get(),
            "animations_enabled":bool(self._anim_var.get()),
            "daily_study_hours":round(float(self._hours_var.get())*2.0)/2.0,
            "confirm_on_exit":bool(self._confirm_exit_var.get()),
            "time_format":"24h" if self._time_fmt_var.get()=="24-hour" else "12h",
        }
        cb=self._on_save
        self.close()
        cb(payload)

    def on_enter(self)->None:
        """Save changes on Enter."""
        self.save()

    def close(self)->None:
        """Revert preview theme on cancel and destroy sheet."""
        revert=(not self._saved) and (not self._closed)
        super().close()
        if revert:
            self._on_preview(self._orig_theme)

class ShortcutsSheet(OverlaySheet):
    """In-window Keyboard Shortcuts reference sheet listing real bindings only."""

    def __init__(self,manager:SheetManager)->None:
        """Create Keyboard Shortcuts overlay sheet."""
        super().__init__(
            manager,
            title="Keyboard Shortcuts",
            subtitle="Active navigation, overlay, and theme bindings",
            width=480,
            height=536,
            icon_name="shortcuts",
        )

        box=CTkFrame(
            self.body,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        box.grid(row=0,column=0,sticky="nsew")
        self.body.grid_rowconfigure(0,weight=1)
        box.grid_columnconfigure(1,weight=1)

        bindings=(
            ("Ctrl+1..7","Switch between application pages"),
            ("Ctrl+K","Open Command Palette"),
            ("Ctrl+T","Toggle Dark / Light theme"),
            ("Ctrl+,","Open Settings"),
            ("F1 / Ctrl+/","Open Keyboard Shortcuts"),
            ("F11","Toggle fullscreen"),
            ("Alt+Left / Alt+Right","Back / Forward in page history"),
            ("Ctrl+Shift+L","Sign out of current account"),
            ("Ctrl+Q","Exit StudyPilot"),
            ("Esc","Close overlay, clear field, go back, or exit"),
            ("Enter","Confirm active sheet or palette item"),
        )
        self._shortcut_widgets:list[tuple[Label,Label]]=[]
        for idx,(combo,desc) in enumerate(bindings):
            pad_y=(10 if idx==0 else 4,10 if idx==len(bindings)-1 else 4)
            k_lbl=Label(
                box,
                text=f" {combo} ",
                font=FONTS["mono_small"],
                fg=pick(ACCENT),
                bg=pick(SURFACE),
                padx=6,
                pady=3,
                width=19,
                anchor="center",
            )
            k_lbl.grid(row=idx,column=0,sticky="w",padx=(14,12),pady=pad_y)
            d_lbl=Label(
                box,
                text=desc,
                font=FONTS["small"],
                fg=pick(TEXT),
                bg=pick(RAISED),
                anchor="w",
            )
            d_lbl.grid(row=idx,column=1,sticky="ew",padx=(0,14),pady=pad_y)
            self._shortcut_widgets.append((k_lbl,d_lbl))

        self.done_btn=HoverButton(self.footer,text="Done",command=self.close,variant="accent",width=104,height=34)
        self.done_btn.grid(row=0,column=1,sticky="e")
        self.register_focusable(self.done_btn,self.close_x_btn)
        manager.push(self)

class AboutSheet(OverlaySheet):
    """In-window About sheet displaying project, stack, team, and instructor info."""

    def __init__(self,manager:SheetManager,on_open_shortcuts:Callable[[],None])->None:
        """Create About overlay sheet."""
        super().__init__(
            manager,
            title=f"About {APP_NAME}",
            subtitle="Offline adaptive exam-preparation planner",
            width=480,
            height=432,
            icon_name="info",
        )
        self._logo_img:CTkImage|None=None

        top=CTkFrame(self.body,fg_color="transparent")
        top.grid(row=0,column=0,sticky="ew",pady=(2,12))
        top.grid_columnconfigure(1,weight=1)

        logo_lbl=CTkLabel(top,text="",width=60,height=60)
        logo_src=ASSETS_DIR/"images"/"logo.jpg"
        if not logo_src.is_file():
            logo_src=ICON_PATH
        if logo_src.is_file():
            with Image.open(logo_src) as raw_logo:
                pil_logo=raw_logo.convert("RGBA")
            self._logo_img=CTkImage(light_image=pil_logo,dark_image=pil_logo,size=(58,58))
            logo_lbl.configure(image=self._logo_img)
        logo_lbl.grid(row=0,column=0,padx=(0,14),sticky="nw")

        meta_col=CTkFrame(top,fg_color="transparent")
        meta_col.grid(row=0,column=1,sticky="ew")
        CTkLabel(meta_col,text=f"{APP_NAME} v{APP_VERSION}",font=FONTS["h2"],text_color=TEXT,anchor="w").pack(anchor="w")
        CTkLabel(meta_col,text="Adaptive Exam-Preparation Planner",font=FONTS["body_semi"],text_color=ACCENT,anchor="w").pack(anchor="w")
        CTkLabel(
            meta_col,
            text="BSCS-15C - CS-272 Artificial Intelligence Semester Project",
            font=FONTS["small"],
            text_color=MUTED,
            anchor="w",
        ).pack(anchor="w",pady=(2,0))

        stack_chip=CTkFrame(self.body,fg_color=ACCENT2_SOFT,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        stack_chip.grid(row=1,column=0,sticky="ew",pady=(0,12))
        CTkLabel(
            stack_chip,
            text="Python  •  customtkinter  •  SQLite  •  NumPy  •  scikit-learn",
            font=FONTS["mono_small"],
            text_color=ACCENT2_TEXT,
            pady=8,
        ).pack()

        credits=CTkFrame(self.body,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        credits.grid(row=2,column=0,sticky="ew")
        credits.grid_columnconfigure(1,weight=1)

        rows=(
            ("Team","Talha Ahmad - Developer"),
            ("Instructor","Dr. Mehwish Awan"),
            ("Storage","100% Local SQLite WAL"),
        )
        for idx,(label,val) in enumerate(rows):
            CTkLabel(credits,text=label,font=FONTS["caption_bold"],text_color=MUTED,anchor="w").grid(
                row=idx,
                column=0,
                sticky="w",
                padx=(14,10),
                pady=(10 if idx==0 else 4,10 if idx==len(rows)-1 else 4),
            )
            CTkLabel(credits,text=val,font=FONTS["small_bold"],text_color=TEXT,anchor="e").grid(
                row=idx,
                column=1,
                sticky="e",
                padx=(10,14),
                pady=(10 if idx==0 else 4,10 if idx==len(rows)-1 else 4),
            )

        self.shortcuts_btn=HoverButton(
            self.footer,
            text="Keyboard Shortcuts",
            command=on_open_shortcuts,
            variant="surface",
            height=34,
            width=142,
            font=FONTS["small_bold"],
        )
        self.shortcuts_btn.grid(row=0,column=0,sticky="w")

        self.close_btn=HoverButton(self.footer,text="Close",command=self.close,variant="accent",width=100,height=34)
        self.close_btn.grid(row=0,column=1,sticky="e")

        self.register_focusable(self.close_btn,self.shortcuts_btn,self.close_x_btn)
        manager.push(self)

class ProfileSheet(OverlaySheet):
    """In-window Profile summary sheet showing stats, Change Password, and Recovery Code."""

    def __init__(
        self,
        manager:SheetManager,
        display_name:str,
        username:str,
        stats:dict[str,Any],
        on_change_password:Callable[[],None]|None=None,
        has_recovery:bool=True,
        on_generate_recovery:Callable[[],None]|None=None,
        on_delete_account:Callable[[],None]|None=None,
    )->None:
        """Create user profile overview overlay sheet."""
        super().__init__(
            manager,
            title=display_name,
            subtitle=f"@{username}",
            width=460,
            height=472 if on_delete_account is not None else 388,
            icon_name="person",
        )

        card_box=CTkFrame(
            self.body,
            fg_color=RAISED,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        card_box.grid(row=0,column=0,sticky="nsew",pady=(2,8))
        card_box.grid_columnconfigure(1,weight=1)

        rows=(
            ("Answers Given",str(stats.get("answers",0))),
            ("Study Streak",f"{stats.get('streak',0)} days"),
            ("Courses",str(stats.get("courses",0))),
            ("Member Since",str(stats.get("member_since","-"))),
        )
        for idx,(label,val) in enumerate(rows):
            pad_y=(12 if idx==0 else 6,12 if idx==len(rows)-1 else 6)
            CTkLabel(card_box,text=label,font=FONTS["small_bold"],text_color=MUTED,anchor="w").grid(
                row=idx,column=0,sticky="w",padx=(16,12),pady=pad_y
            )
            CTkLabel(card_box,text=val,font=FONTS["body_semi"],text_color=TEXT,anchor="e").grid(
                row=idx,column=1,sticky="e",padx=(12,16),pady=pad_y
            )

        left_foot=CTkFrame(self.footer,fg_color="transparent")
        left_foot.grid(row=0,column=0,sticky="w")
        focusables:list[Misc]=[]
        if on_delete_account is not None:
            danger_box=CTkFrame(
                self.body,
                fg_color=DANGER_SOFT,
                border_color=DANGER,
                border_width=1,
                corner_radius=RADIUS_MD,
            )
            danger_box.grid(row=1,column=0,sticky="ew",pady=(2,6))
            danger_box.grid_columnconfigure(0,weight=1)
            CTkLabel(danger_box,text="Danger zone",font=FONTS["small_bold"],text_color=DANGER,anchor="w").grid(
                row=0,column=0,sticky="w",padx=14,pady=(10,2)
            )
            CTkLabel(
                danger_box,
                text="Permanently remove this account and all local study data.",
                font=FONTS["caption"],
                text_color=MUTED,
                anchor="w",
            ).grid(row=1,column=0,sticky="w",padx=14,pady=(0,10))
            self.delete_acc_btn=HoverButton(
                danger_box,
                text="Delete Account",
                command=lambda:(self.close(),on_delete_account()),
                variant="danger",
                height=32,
                width=130,
                font=FONTS["small_bold"],
            )
            self.delete_acc_btn.grid(row=0,column=1,rowspan=2,padx=(8,14),pady=10,sticky="e")
            focusables.append(self.delete_acc_btn)
        if on_change_password is not None:
            self.change_pw_btn=HoverButton(
                left_foot,
                text="Change Password",
                command=lambda:(self.close(),on_change_password()),
                variant="surface",
                height=34,
                width=136,
                font=FONTS["small_bold"],
            )
            self.change_pw_btn.grid(row=0,column=0,padx=(0,8))
            focusables.append(self.change_pw_btn)
        if not has_recovery and on_generate_recovery is not None:
            self.gen_rec_btn=HoverButton(
                left_foot,
                text="Generate recovery code",
                command=lambda:(self.close(),on_generate_recovery()),
                variant="secondary",
                height=34,
                width=166,
                font=FONTS["caption_bold"],
            )
            self.gen_rec_btn.grid(row=0,column=1)
            focusables.append(self.gen_rec_btn)

        self.close_btn=HoverButton(self.footer,text="Close",command=self.close,variant="accent",width=100,height=34)
        self.close_btn.grid(row=0,column=1,sticky="e")
        self.register_focusable(self.close_btn,*focusables,self.close_x_btn)
        manager.push(self)

def _eval_strength(pw:str)->tuple[float,str,Any]:
    """Compute password strength score, label, and color token."""
    has_letter=any(ch.isalpha() for ch in pw)
    has_digit=any(ch.isdigit() for ch in pw)
    has_upper=any(ch.isupper() for ch in pw)
    has_sym=bool(re_search(r"[^A-Za-z0-9]",pw))
    if len(pw)<8 or not has_letter or not has_digit:
        return (0.3 if pw else 0.05,"Weak",DANGER)
    if len(pw)>=10 and (has_upper or has_sym):
        return (1.0,"Strong",SUCCESS)
    return (0.66,"OK",WARNING)

class RecoveryCodeSheet(OverlaySheet):
    """One-time recovery code display sheet requiring copy/save confirmation before closing."""

    def __init__(
        self,
        manager:SheetManager,
        username:str,
        recovery_code:str,
        on_continue:Callable[[],None]|None=None,
        on_toast:Callable[[str,str],None]|None=None,
    )->None:
        """Create recovery code sheet with Copy, Save as text file, and saved checkbox."""
        super().__init__(
            manager,
            title="Save your recovery code",
            subtitle=f"Account: @{username} — shown only once",
            width=480,
            height=388,
            icon_name="shield",
        )
        self._code=recovery_code
        self._username=username
        self._on_continue=on_continue
        self._on_toast=on_toast
        self._confirmed_close=False

        CTkLabel(
            self.body,
            text="Keep this 16-character code offline in a safe place. It is the only way to recover a forgotten password.",
            font=FONTS["small"],
            text_color=MUTED,
            wraplength=420,
            justify="left",
            anchor="w",
        ).grid(row=0,column=0,sticky="ew",pady=(0,12))

        code_box=CTkFrame(self.body,fg_color=RAISED,border_color=ACCENT,border_width=1,corner_radius=RADIUS_MD)
        code_box.grid(row=1,column=0,sticky="ew",pady=(0,12))
        code_box.grid_columnconfigure(0,weight=1)
        self.code_lbl=CTkLabel(
            code_box,
            text=recovery_code,
            font=("Consolas",18,"bold"),
            text_color=TEXT,
            pady=14,
        )
        self.code_lbl.grid(row=0,column=0)

        btn_row=CTkFrame(self.body,fg_color="transparent")
        btn_row.grid(row=2,column=0,sticky="ew",pady=(0,12))
        btn_row.grid_columnconfigure(0,weight=1)
        btn_row.grid_columnconfigure(1,weight=1)
        self.copy_btn=HoverButton(
            btn_row,
            text="Copy",
            command=self._copy_code,
            variant="surface",
            height=34,
            font=FONTS["small_bold"],
        )
        self.copy_btn.grid(row=0,column=0,sticky="ew",padx=(0,6))
        self.save_file_btn=HoverButton(
            btn_row,
            text="Save as text file",
            command=self._save_to_file,
            variant="secondary",
            height=34,
            font=FONTS["small_bold"],
        )
        self.save_file_btn.grid(row=0,column=1,sticky="ew",padx=(6,0))

        self._saved_var=BooleanVar(value=False)
        self.saved_check=CTkCheckBox(
            self.body,
            text="I have saved it",
            variable=self._saved_var,
            command=self._on_check_changed,
            fg_color=ACCENT_BTN,
            border_color=BORDER_STRONG,
            font=FONTS["small_bold"],
        )
        self.saved_check.grid(row=3,column=0,sticky="w")

        self.continue_btn=HoverButton(
            self.footer,
            text="Continue",
            command=self._finish,
            variant="accent",
            width=126,
            height=34,
            state="disabled",
            tooltip_text="Confirm you saved the recovery code first",
        )
        self.continue_btn.grid(row=0,column=1,sticky="e")
        self.register_focusable(self.copy_btn,self.save_file_btn,self.saved_check,self.continue_btn,self.close_x_btn)
        manager.push(self)

    def _copy_code(self)->None:
        """Copy recovery code to system clipboard."""
        try:
            self._root.clipboard_clear()
            self._root.clipboard_append(self._code)
            if self._on_toast is not None:
                self._on_toast("Recovery code copied to clipboard.","success")
        except TclError:
            pass

    def _save_to_file(self)->None:
        """Save recovery code to a user-selected text file."""
        path=asksaveasfilename(
            title="Save Recovery Code",
            defaultextension=".txt",
            filetypes=[("Text files","*.txt")],
            initialfile=f"studypilot_recovery_{self._username}.txt",
        )
        if not path:
            return
        with open(path,"w",encoding="utf-8") as handle:
            handle.write(f"StudyPilot Recovery Code\nUsername: {self._username}\nRecovery Code: {self._code}\n")
        if self._on_toast is not None:
            self._on_toast("Recovery code saved to text file.","success")

    def _on_check_changed(self)->None:
        """Enable Continue button once user confirms saving the code."""
        self.continue_btn.configure(state="normal" if self._saved_var.get() else "disabled")

    def _finish(self)->None:
        """Close sheet after checkbox confirmation and invoke continue callback."""
        if not self._saved_var.get():
            return
        self._confirmed_close=True
        cb=self._on_continue
        super().close()
        if cb is not None:
            cb()

    def on_enter(self)->None:
        """Continue when checkbox is ticked."""
        if self._saved_var.get():
            self._finish()

    def close(self)->None:
        """Ask confirmation before dismissing without saving."""
        if not self._closed and not self._confirmed_close and not self._saved_var.get():
            def _force()->None:
                self._confirmed_close=True
                cb=self._on_continue
                super(RecoveryCodeSheet,self).close()
                if cb is not None:
                    cb()

            ConfirmSheet(
                self._manager,
                title="Close without confirming?",
                message="You will not see this code again. Close anyway?",
                ok_text="OK",
                cancel_text="Cancel",
                danger=True,
                on_ok=_force,
            )
            return
        self._confirmed_close=True
        cb=self._on_continue
        super().close()
        if cb is not None:
            cb()

class ForgotPasswordSheet(OverlaySheet):
    """Modal sheet for offline password reset via 16-character recovery code."""

    def __init__(
        self,
        manager:SheetManager,
        on_reset:Callable[[str,str,str],str],
        on_done:Callable[[str,str],None],
        initial_username:str="",
    )->None:
        """Create Forgot Password overlay sheet."""
        super().__init__(
            manager,
            title="Reset Password",
            subtitle="Enter your username, recovery code, and a new password",
            width=480,
            height=488,
            icon_name="shield",
        )
        self._on_reset=on_reset
        self._on_done=on_done

        self._user_var=StringVar(value=initial_username)
        self._code_var=StringVar(value="")
        self._pw_var=StringVar(value="")
        self._confirm_var=StringVar(value="")

        CTkLabel(self.body,text="Username",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.user_entry=CTkEntry(self.body,textvariable=self._user_var,height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.user_entry.grid(row=1,column=0,sticky="ew",pady=(3,8))

        CTkLabel(self.body,text="Recovery Code",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=2,column=0,sticky="w")
        self.code_entry=CTkEntry(self.body,textvariable=self._code_var,placeholder_text="XXXX-XXXX-XXXX-XXXX",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT,font=FONTS["mono_small"])
        self.code_entry.grid(row=3,column=0,sticky="ew",pady=(3,8))

        CTkLabel(self.body,text="New Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=4,column=0,sticky="w")
        self.pw_entry=CTkEntry(self.body,textvariable=self._pw_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.pw_entry.grid(row=5,column=0,sticky="ew",pady=(3,4))

        s_row=CTkFrame(self.body,fg_color="transparent")
        s_row.grid(row=6,column=0,sticky="ew",pady=(0,6))
        s_row.grid_columnconfigure(0,weight=1)
        self._s_bar=CTkProgressBar(s_row,height=6,fg_color=RAISED,progress_color=DANGER)
        self._s_bar.set(0.05)
        self._s_bar.grid(row=0,column=0,sticky="ew")
        self._s_lbl=CTkLabel(s_row,text="Weak",font=FONTS["caption_bold"],text_color=MUTED)
        self._s_lbl.grid(row=0,column=1,padx=(8,0))

        CTkLabel(self.body,text="Confirm Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=7,column=0,sticky="w")
        self.confirm_entry=CTkEntry(self.body,textvariable=self._confirm_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.confirm_entry.grid(row=8,column=0,sticky="ew",pady=(3,6))

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,wraplength=420,justify="left",anchor="w")
        self._err_lbl.grid(row=9,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.reset_btn=HoverButton(self.footer,text="Reset Password",command=self.submit,variant="accent",width=138,height=34)
        self.reset_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self._pw_var.trace_add("write",lambda *_a:self._refresh_strength())
        self.register_focusable(self.user_entry,self.code_entry,self.pw_entry,self.confirm_entry,self.reset_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def _refresh_strength(self)->None:
        score,label,col=_eval_strength(self._pw_var.get())
        self._s_bar.set(score)
        self._s_bar.configure(progress_color=col)
        self._s_lbl.configure(text=label,text_color=col)

    def submit(self)->None:
        """Validate passwords, execute recovery reset, and emit new code."""
        uname=self._user_var.get().strip()
        code=self._code_var.get().strip()
        pw=self._pw_var.get()
        conf=self._confirm_var.get()
        if pw!=conf:
            self._err_lbl.configure(text="Passwords do not match.")
            return
        try:
            new_code=self._on_reset(uname,code,pw)
            super().close()
            self._on_done(uname,new_code)
        except (ValidationError,AuthError,LockedError) as exc:
            self._err_lbl.configure(text=str(exc))

    def on_enter(self)->None:
        """Submit password reset on Enter."""
        self.submit()

class ChangePasswordSheet(OverlaySheet):
    """Modal sheet for changing the signed-in user's password with dirty-close guard."""

    def __init__(
        self,
        manager:SheetManager,
        on_change:Callable[[str,str],None],
        on_success:Callable[[],None],
    )->None:
        """Create Change Password overlay sheet."""
        super().__init__(
            manager,
            title="Change Password",
            subtitle="Verify your current password and choose a new one",
            width=460,
            height=420,
            icon_name="shield",
        )
        self._on_change=on_change
        self._on_success=on_success
        self._saved=False
        self._dirty_ok=False

        self._old_var=StringVar(value="")
        self._new_var=StringVar(value="")
        self._conf_var=StringVar(value="")

        CTkLabel(self.body,text="Current Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.old_entry=CTkEntry(self.body,textvariable=self._old_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.old_entry.grid(row=1,column=0,sticky="ew",pady=(3,8))

        CTkLabel(self.body,text="New Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=2,column=0,sticky="w")
        self.new_entry=CTkEntry(self.body,textvariable=self._new_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.new_entry.grid(row=3,column=0,sticky="ew",pady=(3,4))

        s_row=CTkFrame(self.body,fg_color="transparent")
        s_row.grid(row=4,column=0,sticky="ew",pady=(0,6))
        s_row.grid_columnconfigure(0,weight=1)
        self._s_bar=CTkProgressBar(s_row,height=6,fg_color=RAISED,progress_color=DANGER)
        self._s_bar.set(0.05)
        self._s_bar.grid(row=0,column=0,sticky="ew")
        self._s_lbl=CTkLabel(s_row,text="Weak",font=FONTS["caption_bold"],text_color=MUTED)
        self._s_lbl.grid(row=0,column=1,padx=(8,0))

        CTkLabel(self.body,text="Confirm New Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=5,column=0,sticky="w")
        self.conf_entry=CTkEntry(self.body,textvariable=self._conf_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.conf_entry.grid(row=6,column=0,sticky="ew",pady=(3,6))

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,wraplength=400,justify="left",anchor="w")
        self._err_lbl.grid(row=7,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.save_btn=HoverButton(self.footer,text="Update Password",command=self.submit,variant="accent",width=142,height=34)
        self.save_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self._new_var.trace_add("write",lambda *_a:self._refresh_strength())
        self.register_focusable(self.old_entry,self.new_entry,self.conf_entry,self.save_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def _refresh_strength(self)->None:
        score,label,col=_eval_strength(self._new_var.get())
        self._s_bar.set(score)
        self._s_bar.configure(progress_color=col)
        self._s_lbl.configure(text=label,text_color=col)

    def _has_unsaved(self)->bool:
        return bool(self._old_var.get() or self._new_var.get() or self._conf_var.get())

    def submit(self)->None:
        """Validate and apply password update."""
        old_pw=self._old_var.get()
        new_pw=self._new_var.get()
        if new_pw!=self._conf_var.get():
            self._err_lbl.configure(text="New passwords do not match.")
            return
        try:
            self._on_change(old_pw,new_pw)
            self._saved=True
            super().close()
            self._on_success()
        except (ValidationError,AuthError) as exc:
            self._err_lbl.configure(text=str(exc))

    def on_enter(self)->None:
        """Submit password change on Enter."""
        self.submit()

    def close(self)->None:
        """Prompt confirmation when closing with unsaved password text."""
        if not self._closed and not self._saved and not self._dirty_ok and self._has_unsaved():
            def _confirm()->None:
                self._dirty_ok=True
                super(ChangePasswordSheet,self).close()

            ConfirmSheet(
                self._manager,
                title="Discard changes?",
                message="Unsaved password input will be discarded.",
                ok_text="OK",
                cancel_text="Cancel",
                danger=False,
                on_ok=_confirm,
            )
            return
        super().close()

class RegenerateRecoverySheet(OverlaySheet):
    """Modal sheet verifying password before generating a recovery code."""

    def __init__(
        self,
        manager:SheetManager,
        on_generate:Callable[[str],str],
        on_generated:Callable[[str],None],
    )->None:
        """Create password-verification sheet for generating a recovery code."""
        super().__init__(
            manager,
            title="Generate Recovery Code",
            subtitle="Confirm your password to issue a new 16-character recovery code",
            width=440,
            height=276,
            icon_name="shield",
        )
        self._on_generate=on_generate
        self._on_generated=on_generated
        self._pw_var=StringVar(value="")

        CTkLabel(self.body,text="Current Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.pw_entry=CTkEntry(self.body,textvariable=self._pw_var,show="*",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.pw_entry.grid(row=1,column=0,sticky="ew",pady=(4,8))
        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,anchor="w")
        self._err_lbl.grid(row=2,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.gen_btn=HoverButton(self.footer,text="Generate Code",command=self.submit,variant="accent",width=132,height=34)
        self.gen_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self.register_focusable(self.pw_entry,self.gen_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def submit(self)->None:
        """Verify password and show generated recovery code."""
        try:
            code=self._on_generate(self._pw_var.get())
            super().close()
            self._on_generated(code)
        except (ValidationError,AuthError) as exc:
            self._err_lbl.configure(text=str(exc))

    def on_enter(self)->None:
        """Generate code on Enter."""
        self.submit()

class DeleteAccountSheet(OverlaySheet):
    """Modal sheet requiring password and exact username confirmation to delete account."""

    def __init__(
        self,
        manager:SheetManager,
        username:str,
        on_delete:Callable[[str],None],
        on_success:Callable[[],None],
    )->None:
        """Create permanent account deletion confirmation sheet."""
        super().__init__(
            manager,
            title="Delete Account",
            subtitle=f"Permanently delete @{username} and all local study data",
            width=480,
            height=468,
            icon_name="trash",
            danger=True,
        )
        self._username=username
        self._on_delete=on_delete
        self._on_success=on_success
        self._deleted=False
        self._dirty_ok=False
        self._pw_var=StringVar(value="")
        self._user_var=StringVar(value="")

        warn_box=CTkFrame(
            self.body,
            fg_color=DANGER_SOFT,
            border_color=DANGER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        warn_box.grid(row=0,column=0,sticky="ew",pady=(0,10))
        CTkLabel(
            warn_box,
            text="This action cannot be undone. The following will be deleted:",
            font=FONTS["small_bold"],
            text_color=DANGER,
            anchor="w",
        ).grid(row=0,column=0,sticky="w",padx=14,pady=(10,4))
        CTkLabel(
            warn_box,
            text="• All courses, topics, and prerequisite links\n• All practice answers and mastery history\n• All generated study plans and schedules",
            font=FONTS["caption"],
            text_color=TEXT,
            justify="left",
            anchor="w",
        ).grid(row=1,column=0,sticky="w",padx=14,pady=(0,10))

        CTkLabel(self.body,text="Current Password",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=1,column=0,sticky="w")
        self.pw_entry=CTkEntry(self.body,textvariable=self._pw_var,show="*",height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.pw_entry.grid(row=2,column=0,sticky="ew",pady=(3,8))

        CTkLabel(
            self.body,
            text=f"Type '{username}' to confirm",
            font=FONTS["small_bold"],
            text_color=TEXT,
            anchor="w",
        ).grid(row=3,column=0,sticky="w")
        self.user_entry=CTkEntry(self.body,textvariable=self._user_var,height=34,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.user_entry.grid(row=4,column=0,sticky="ew",pady=(3,6))

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,wraplength=420,justify="left",anchor="w")
        self._err_lbl.grid(row=5,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.delete_btn=HoverButton(
            self.footer,
            text="Delete Permanently",
            command=self.submit,
            variant="danger",
            width=158,
            height=34,
            state="disabled",
        )
        self.delete_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self._pw_var.trace_add("write",lambda *_a:self._sync_delete_state())
        self._user_var.trace_add("write",lambda *_a:self._sync_delete_state())
        self.register_focusable(self.pw_entry,self.user_entry,self.delete_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def _sync_delete_state(self)->None:
        """Enable Delete Permanently only when password and exact username match."""
        ready=bool(self._pw_var.get()) and self._user_var.get().strip()==self._username
        self.delete_btn.configure(state="normal" if ready else "disabled")

    def _has_unsaved(self)->bool:
        return bool(self._pw_var.get() or self._user_var.get())

    def submit(self)->None:
        """Verify confirmation fields and delete account permanently."""
        if not self._pw_var.get() or self._user_var.get().strip()!=self._username:
            self._err_lbl.configure(text=f"Enter your password and type '{self._username}' to confirm.")
            return
        try:
            self._deleted=True
            self._on_delete(self._pw_var.get())
            super().close()
            self._on_success()
        except (ValidationError,AuthError,LockedError) as exc:
            self._deleted=False
            self._err_lbl.configure(text=str(exc))

    def on_enter(self)->None:
        """Attempt deletion on Enter when fields are ready."""
        if self._pw_var.get() and self._user_var.get().strip()==self._username:
            self.submit()

    def close(self)->None:
        """Prompt confirmation when closing with unsaved text."""
        if not self._closed and not self._deleted and not self._dirty_ok and self._has_unsaved():
            def _confirm()->None:
                self._dirty_ok=True
                super(DeleteAccountSheet,self).close()

            ConfirmSheet(
                self._manager,
                title="Discard changes?",
                message="Unsaved account deletion input will be discarded.",
                ok_text="OK",
                cancel_text="Cancel",
                danger=False,
                on_ok=_confirm,
            )
            return
        super().close()
