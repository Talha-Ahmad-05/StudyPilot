"""Aurora Study 16 px rounded cards and fully clickable bento quick-action tiles."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.components.interaction import bind_click
from presentation.theme import ACCENT,BORDER,BORDER_STRONG,FONTS,HOVER,icon,icon_font,MUTED,PRESSED,RADIUS_LG,RADIUS_MD,RAISED,SURFACE,TEXT
from tkinter import TclError
from typing import Any

class Card(CTkFrame):
    """Reusable rounded surface card with visible border in both modes."""

    def __init__(
        self,
        master:Any,
        fg_color:str|tuple[str,str]=SURFACE,
        border_color:str|tuple[str,str]=BORDER,
        border_width:int=1,
        corner_radius:int=RADIUS_LG,
        **kwargs:Any,
    )->None:
        """Create an Aurora Study card container."""
        super().__init__(
            master,
            fg_color=fg_color,
            border_color=border_color,
            border_width=border_width,
            corner_radius=corner_radius,
            **kwargs,
        )

class QuickTile(CTkFrame):
    """Fully clickable bento tile with hover lift border and pressed state."""

    def __init__(
        self,
        master:Any,
        icon_name:str,
        title:str,
        caption:str,
        command:Callable[[],None],
        accent_color:tuple[str,str]=ACCENT,
        badge_bg:tuple[str,str]=RAISED,
        **kwargs:Any,
    )->None:
        """Create an interactive bento quick-action tile."""
        super().__init__(
            master,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_LG,
            height=96,
            **kwargs,
        )
        self.grid_propagate(False)
        self._command=command
        self._accent=accent_color
        self._badge_bg=badge_bg
        self._hovered=False
        self._pressed=False
        self._anim_handle:int|None=None
        self._last_visual:tuple[Any,...]|None=None

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        top=CTkFrame(self,fg_color="transparent")
        top.grid(row=0,column=0,sticky="ew",padx=14,pady=(12,4))
        top.grid_columnconfigure(1,weight=1)

        self._badge=CTkFrame(top,width=34,height=34,fg_color=badge_bg,corner_radius=RADIUS_MD)
        self._badge.grid(row=0,column=0,sticky="w")
        self._badge.grid_propagate(False)
        self._badge.grid_columnconfigure(0,weight=1)
        self._badge.grid_rowconfigure(0,weight=1)

        self._icon_lbl=CTkLabel(self._badge,text=icon(icon_name),font=icon_font(16),text_color=accent_color)
        self._icon_lbl.grid(row=0,column=0)

        self._arrow_lbl=CTkLabel(top,text=icon("chevron_right"),font=icon_font(11),text_color=MUTED)
        self._arrow_lbl.grid(row=0,column=1,sticky="e")

        text_box=CTkFrame(self,fg_color="transparent")
        text_box.grid(row=1,column=0,sticky="sw",padx=14,pady=(0,12))

        self._title_lbl=CTkLabel(text_box,text=title,font=FONTS["subheading"],text_color=TEXT,anchor="w",height=18)
        self._title_lbl.pack(anchor="w")

        self._cap_lbl=CTkLabel(text_box,text=caption,font=FONTS["caption"],text_color=MUTED,anchor="w",height=14)
        self._cap_lbl.pack(anchor="w")

        bind_click(
            self,
            command=self._command,
            on_hover=self._set_hovered,
            on_press=self._set_pressed,
            cursor="hand2",
            tooltip_text=f"{title}: {caption}",
        )
        self._refresh()

    @property
    def hovered(self)->bool:
        """Return whether pointer is hovering this tile."""
        return self._hovered

    @property
    def pressed(self)->bool:
        """Return whether pointer is currently pressing this tile."""
        return self._pressed

    def invoke(self)->None:
        """Programmatically activate this tile."""
        self._command()

    def _set_hovered(self,value:bool)->None:
        """Apply hover lift state."""
        self._hovered=value
        self._refresh()

    def _set_pressed(self,value:bool)->None:
        """Apply pressed state."""
        self._pressed=value
        self._refresh()

    def _refresh(self)->None:
        """Synchronize surface, border, and chevron arrow colors."""
        try:
            if not self.winfo_exists():
                return
            if self._pressed:
                bg=PRESSED
                border=self._accent
                arrow=self._accent
            elif self._hovered:
                bg=HOVER
                border=BORDER_STRONG
                arrow=self._accent
            else:
                bg=SURFACE
                border=BORDER
                arrow=MUTED
            state=(bg,border,arrow)
            if state==self._last_visual:
                return
            self._last_visual=state
            self.configure(fg_color=bg,border_color=border)
            self._arrow_lbl.configure(text_color=arrow)
        except TclError:
            pass
