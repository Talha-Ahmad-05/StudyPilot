"""64 px application header with history controls, command search, chips, and avatar."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.components.button import HoverButton
from presentation.components.interaction import bind_click
from presentation.theme import ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_SOFT,BORDER,BORDER_STRONG,DISABLED_TEXT,FONTS,HEADER_BG,HEADER_HEIGHT,HOVER,icon,icon_font,MUTED,PRESSED,RADIUS_MD,RADIUS_PILL,RAISED,resolve_mode,SEARCH_BG,TEXT
from tkinter import Frame
from typing import Any

class AppHeader(CTkFrame):
    """Top 64 px bar featuring history navigation, command search, and status chips."""

    def __init__(
        self,
        master:Any,
        on_back:Callable[[],None],
        on_forward:Callable[[],None],
        on_open_palette:Callable[[],None],
        on_toggle_theme:Callable[[],None],
        on_help:Callable[[],None],
        on_course_menu:Callable[[],None]|None=None,
        on_profile_menu:Callable[[],None]|None=None,
        user_name:str="Guest",
        initial_theme_mode:str="Dark",
    )->None:
        """Create the Aurora Study header bar."""
        super().__init__(master,height=HEADER_HEIGHT,fg_color=HEADER_BG,corner_radius=0)
        self.grid_propagate(False)
        self.grid_columnconfigure(2,weight=1)
        self.grid_rowconfigure(0,weight=1)

        nav_wrap=CTkFrame(self,fg_color="transparent")
        nav_wrap.grid(row=0,column=0,sticky="w",padx=(16,10))

        self.back_btn=HoverButton(
            nav_wrap,
            text=icon("back"),
            command=on_back,
            variant="ghost",
            width=32,
            height=32,
            corner_radius=RADIUS_MD,
            font=icon_font(13),
            tooltip_text="Back  (Alt+Left)",
        )
        self.back_btn.grid(row=0,column=0,padx=(0,4))

        self.forward_btn=HoverButton(
            nav_wrap,
            text=icon("forward"),
            command=on_forward,
            variant="ghost",
            width=32,
            height=32,
            corner_radius=RADIUS_MD,
            font=icon_font(13),
            tooltip_text="Forward  (Alt+Right)",
        )
        self.forward_btn.grid(row=0,column=1)

        title_wrap=CTkFrame(self,fg_color="transparent")
        title_wrap.grid(row=0,column=1,sticky="w",padx=(6,14))

        self._crumb_lbl=CTkLabel(
            title_wrap,
            text="StudyPilot  /  Home",
            font=FONTS["caption"],
            text_color=MUTED,
            anchor="w",
            height=14,
        )
        self._crumb_lbl.grid(row=0,column=0,sticky="w")

        self._title_lbl=CTkLabel(
            title_wrap,
            text="Home",
            font=FONTS["h2"],
            text_color=TEXT,
            anchor="w",
            height=24,
        )
        self._title_lbl.grid(row=1,column=0,sticky="w")

        search_host=CTkFrame(self,fg_color="transparent")
        search_host.grid(row=0,column=2,sticky="ew",padx=12)
        search_host.grid_columnconfigure(0,weight=1)

        self.search_pill=CTkFrame(
            search_host,
            height=38,
            fg_color=SEARCH_BG,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_PILL,
        )
        self.search_pill.grid(row=0,column=0,sticky="ew",padx=(0,6))
        self.search_pill.grid_propagate(False)
        self.search_pill.grid_columnconfigure(1,weight=1)
        self.search_pill.grid_rowconfigure(0,weight=1)

        search_icon=CTkLabel(self.search_pill,text=icon("search"),font=icon_font(13),text_color=MUTED)
        search_icon.grid(row=0,column=0,padx=(14,8))

        search_lbl=CTkLabel(
            self.search_pill,
            text="Search pages and actions...",
            font=FONTS["small"],
            text_color=MUTED,
            anchor="w",
        )
        search_lbl.grid(row=0,column=1,sticky="ew")

        kbd_chip=CTkLabel(
            self.search_pill,
            text="Ctrl+K",
            font=FONTS["mono_small"],
            text_color=MUTED,
            fg_color=RAISED,
            corner_radius=6,
            padx=8,
            pady=2,
            height=22,
        )
        kbd_chip.grid(row=0,column=2,padx=(8,10))

        def _hover_search(hovered:bool)->None:
            self.search_pill.configure(
                fg_color=HOVER if hovered else SEARCH_BG,
                border_color=BORDER_STRONG if hovered else BORDER,
            )

        def _press_search(pressed:bool)->None:
            self.search_pill.configure(
                fg_color=PRESSED if pressed else HOVER,
                border_color=ACCENT if pressed else BORDER_STRONG,
            )

        bind_click(
            self.search_pill,
            command=on_open_palette,
            on_hover=_hover_search,
            on_press=_press_search,
            cursor="hand2",
            tooltip_text="Command Palette  (Ctrl+K)",
        )

        right_wrap=CTkFrame(self,fg_color="transparent")
        right_wrap.grid(row=0,column=3,sticky="e",padx=(6,18))

        self.course_chip=CTkFrame(right_wrap,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_PILL)
        self.course_chip.grid(row=0,column=0,padx=(0,8))
        self._course_lbl=CTkLabel(
            self.course_chip,
            text="No course",
            font=FONTS["caption_bold"],
            text_color=TEXT,
            padx=12,
            pady=5,
        )
        self._course_lbl.grid(row=0,column=0)
        course_cmd=on_course_menu if on_course_menu is not None else (lambda:None)
        bind_click(
            self.course_chip,
            command=course_cmd,
            on_hover=lambda h:self.course_chip.configure(fg_color=HOVER if h else RAISED,border_color=BORDER_STRONG if h else BORDER),
            on_press=lambda p:self.course_chip.configure(fg_color=PRESSED if p else HOVER),
            cursor="hand2",
            tooltip_text="Switch active course",
        )
        Frame.configure(self.course_chip,takefocus=1)
        for seq in ("<Return>","<space>"):
            Frame.bind(self.course_chip,seq,lambda _e:course_cmd(),add="+")
            self.course_chip.bind(seq,lambda _e:course_cmd(),add="+")

        self._exam_chip=CTkFrame(right_wrap,fg_color=ACCENT2_SOFT,border_color=BORDER,border_width=1,corner_radius=RADIUS_PILL)
        self._exam_chip.grid(row=0,column=1,padx=(0,8))
        self._exam_lbl=CTkLabel(
            self._exam_chip,
            text="No exam set",
            font=FONTS["caption_bold"],
            text_color=ACCENT2_TEXT,
            padx=12,
            pady=5,
        )
        self._exam_lbl.grid(row=0,column=0)

        self._clock_chip=CTkFrame(right_wrap,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_PILL)
        self._clock_chip.grid(row=0,column=2,padx=(0,8))
        self._clock_lbl=CTkLabel(
            self._clock_chip,
            text="",
            font=FONTS["mono_small"],
            text_color=MUTED,
            padx=10,
            pady=5,
        )
        self._clock_lbl.grid(row=0,column=0)

        self.theme_btn=HoverButton(
            right_wrap,
            text="",
            command=on_toggle_theme,
            variant="surface",
            width=36,
            height=36,
            corner_radius=RADIUS_MD,
            font=icon_font(15),
            tooltip_text="Toggle theme  (Ctrl+T)",
        )
        self.theme_btn.grid(row=0,column=3,padx=(0,6))

        self.help_btn=HoverButton(
            right_wrap,
            text=icon("help"),
            command=on_help,
            variant="surface",
            width=36,
            height=36,
            corner_radius=RADIUS_MD,
            font=icon_font(15),
            tooltip_text="Keyboard Shortcuts  (F1)",
        )
        self.help_btn.grid(row=0,column=4,padx=(0,8))

        self._avatar_chip=CTkFrame(right_wrap,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_PILL)
        self._avatar_chip.grid(row=0,column=5)
        self._initials_lbl=CTkLabel(
            self._avatar_chip,
            text="G",
            font=FONTS["caption_bold"],
            text_color=ACCENT,
            fg_color=ACCENT_SOFT,
            corner_radius=RADIUS_PILL,
            width=24,
            height=24,
        )
        self._initials_lbl.grid(row=0,column=0,padx=(4,6),pady=4)
        self._user_lbl=CTkLabel(
            self._avatar_chip,
            text=user_name,
            font=FONTS["caption_bold"],
            text_color=TEXT,
            padx=2,
        )
        self._user_lbl.grid(row=0,column=1,padx=(0,10))
        profile_cmd=on_profile_menu if on_profile_menu is not None else (lambda:None)
        bind_click(
            self._avatar_chip,
            command=profile_cmd,
            on_hover=lambda h:self._avatar_chip.configure(fg_color=HOVER if h else RAISED,border_color=BORDER_STRONG if h else BORDER),
            on_press=lambda p:self._avatar_chip.configure(fg_color=PRESSED if p else HOVER),
            cursor="hand2",
            tooltip_text="Account & Profile menu",
        )
        Frame.configure(self._avatar_chip,takefocus=1)
        for seq in ("<Return>","<space>"):
            Frame.bind(self._avatar_chip,seq,lambda _e:profile_cmd(),add="+")
            self._avatar_chip.bind(seq,lambda _e:profile_cmd(),add="+")
        self.profile_chip=self._avatar_chip

        bottom_line=CTkFrame(self,height=1,fg_color=BORDER,corner_radius=0)
        bottom_line.place(relx=0.0,rely=1.0,relwidth=1.0,anchor="sw")

        self._last_page_info:tuple[str,str]|None=None
        self._last_history_state:tuple[bool,bool]|None=None
        self.set_history_state(False,False)
        self.update_theme_icon(initial_theme_mode)

    def set_page_info(self,title:str,breadcrumb:str)->None:
        """Update displayed header title and breadcrumb path."""
        pair=(title,breadcrumb)
        if pair==self._last_page_info:
            return
        self._last_page_info=pair
        self._title_lbl.configure(text=title)
        self._crumb_lbl.configure(text=breadcrumb)

    def set_history_state(self,can_back:bool,can_forward:bool)->None:
        """Enable or disable back and forward buttons matching router history."""
        pair=(can_back,can_forward)
        if pair==self._last_history_state:
            return
        self._last_history_state=pair
        self.back_btn.configure(
            state="normal" if can_back else "disabled",
            text_color=TEXT if can_back else DISABLED_TEXT,
        )
        self.forward_btn.configure(
            state="normal" if can_forward else "disabled",
            text_color=TEXT if can_forward else DISABLED_TEXT,
        )

    def set_course_label(self,text:str)->None:
        """Update the active course selector pill text."""
        self._course_lbl.configure(text=text)

    def set_exam_countdown(self,text:str)->None:
        """Update the exam countdown pill text."""
        self._exam_lbl.configure(text=text)

    def set_clock_text(self,text:str)->None:
        """Update compact header time chip."""
        self._clock_lbl.configure(text=text)

    def set_user(self,user_name:str)->None:
        """Update avatar initials and display name."""
        parts=[p for p in user_name.strip().split() if p]
        if len(parts)>=2:
            initials=(parts[0][0]+parts[-1][0]).upper()
        elif parts:
            initials=parts[0][:2].upper()
        else:
            initials="G"
        self._initials_lbl.configure(text=initials)
        self._user_lbl.configure(text=user_name or "Guest")

    def update_theme_icon(self,mode:str)->None:
        """Update moon/sun glyph to indicate target mode."""
        effective=resolve_mode(mode)
        self.theme_btn.configure(text=icon("sun") if effective=="Dark" else icon("moon"))
