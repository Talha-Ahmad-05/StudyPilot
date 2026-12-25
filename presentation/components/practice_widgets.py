"""Reusable interactive option tile for the Adaptive Practice screen."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.components.interaction import bind_click
from presentation.theme import ACCENT,ACCENT_BTN,ACCENT_SOFT,BORDER,BORDER_STRONG,DANGER,DANGER_SOFT,FONTS,HOVER,MUTED,PRESSED,RADIUS_MD,RAISED,SUCCESS,SUCCESS_SOFT,SURFACE,TEXT
from typing import Any

class OptionTile(CTkFrame):
    """Large clickable A-D answer option tile with normal, hover, pressed, selected, and result states."""

    def __init__(
        self,
        master:Any,
        letter:str,
        command:Callable[[],None],
    )->None:
        """Create a single option tile labeled with letter A-D."""
        super().__init__(
            master,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_MD,
        )
        self._letter=letter
        self._command=command
        self._hovered=False
        self._pressed=False
        self._selected=False
        self._enabled=True
        self._outcome:str|None=None
        self._last_visual:tuple[Any,...]|None=None

        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._badge=CTkLabel(
            self,
            text=letter,
            width=30,
            height=30,
            corner_radius=8,
            fg_color=RAISED,
            text_color=TEXT,
            font=FONTS["small_bold"],
        )
        self._badge.grid(row=0,column=0,padx=(14,12),pady=12,sticky="nw")

        self._text_lbl=CTkLabel(
            self,
            text="",
            font=FONTS["body"],
            text_color=TEXT,
            anchor="w",
            justify="left",
            wraplength=560,
        )
        self._text_lbl.grid(row=0,column=1,padx=(0,16),pady=12,sticky="ew")

        bind_click(
            self,
            command=self._handle_click,
            on_hover=self._set_hovered,
            on_press=self._set_pressed,
            is_enabled=lambda:self._enabled,
            cursor="hand2",
            tooltip_text=f"Select option {letter} (Key {ord(letter)-64})",
        )
        self._refresh()

    def _handle_click(self)->None:
        """Invoke selection callback when tile is interactive."""
        if self._enabled:
            self._command()

    def set_text(self,text:str)->None:
        """Update displayed option text."""
        self._text_lbl.configure(text=text)

    def set_wraplength(self,px:int)->None:
        """Adjust text wraplength on container resize."""
        self._text_lbl.configure(wraplength=max(220,px))

    def set_state(
        self,
        selected:bool=False,
        enabled:bool=True,
        outcome:str|None=None,
    )->None:
        """Set selection, interactivity, and post-submit outcome ('correct', 'wrong', or None)."""
        self._selected=selected
        self._enabled=enabled
        self._outcome=outcome
        self._refresh()

    def _set_hovered(self,hovered:bool)->None:
        self._hovered=hovered
        self._refresh()

    def _set_pressed(self,pressed:bool)->None:
        self._pressed=pressed
        self._refresh()

    def _refresh(self)->None:
        """Update card and badge colors cleanly when visual state changes."""
        if self._outcome=="correct":
            fg,bc,bw,bg_fg,bg_tc=(SUCCESS_SOFT,SUCCESS,2,SUCCESS,"#FFFFFF")
        elif self._outcome=="wrong":
            fg,bc,bw,bg_fg,bg_tc=(DANGER_SOFT,DANGER,2,DANGER,"#FFFFFF")
        elif self._selected:
            fg,bc,bw,bg_fg,bg_tc=(ACCENT_SOFT,ACCENT,2,ACCENT_BTN,"#FFFFFF")
        elif not self._enabled:
            fg,bc,bw,bg_fg,bg_tc=(SURFACE,BORDER,1,RAISED,MUTED)
        elif self._pressed:
            fg,bc,bw,bg_fg,bg_tc=(PRESSED,ACCENT,1,RAISED,TEXT)
        elif self._hovered:
            fg,bc,bw,bg_fg,bg_tc=(HOVER,BORDER_STRONG,1,RAISED,TEXT)
        else:
            fg,bc,bw,bg_fg,bg_tc=(SURFACE,BORDER,1,RAISED,TEXT)

        vis=(fg,bc,bw,bg_fg,bg_tc)
        if vis==self._last_visual:
            return
        self._last_visual=vis
        self.configure(fg_color=fg,border_color=bc,border_width=bw)
        self._badge.configure(fg_color=bg_fg,text_color=bg_tc)
