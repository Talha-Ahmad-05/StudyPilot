"""Interactive button with instance-owned hover/pressed/selected states."""

from collections.abc import Callable
from customtkinter import CTkButton
from presentation.components.interaction import coords_inside,pointer_inside,register_hover_target,Tooltip
from presentation.theme import ACCENT_BTN,ACCENT_HOVER,ACCENT_PRESSED,ACCENT_TEXT,BORDER,BORDER_STRONG,DANGER_BTN,DANGER_HOVER,DANGER_PRESSED,DISABLED_TEXT,FONTS,HOVER,ON_DANGER,PRESSED,RADIUS_MD,RAISED,SURFACE,TEXT
from time import monotonic
from tkinter import TclError
from typing import Any

ColorToken=str|tuple[str,str]

class HoverButton(CTkButton):
    """CTkButton with reliable click dispatch, hover resync, and distinct states."""

    def __init__(
        self,
        master:Any,
        text:str="",
        command:Callable[[],None]|None=None,
        variant:str="secondary",
        selected:bool=False,
        fg_color:ColorToken|None=None,
        hover_color:ColorToken|None=None,
        pressed_color:ColorToken|None=None,
        selected_color:ColorToken|None=None,
        selected_hover_color:ColorToken|None=None,
        text_color:ColorToken|None=None,
        selected_text_color:ColorToken|None=None,
        border_color:ColorToken|None=None,
        border_hover_color:ColorToken|None=None,
        border_width:int|None=None,
        corner_radius:int=RADIUS_MD,
        font:tuple[Any,...]|None=None,
        cursor:str="hand2",
        tooltip_text:str|None=None,
        **kwargs:Any,
    )->None:
        """Create a themed interactive button."""
        preset=_variant_colors(variant)
        self._fg_normal:ColorToken=fg_color if fg_color is not None else preset["fg"]
        self._fg_hover:ColorToken=hover_color if hover_color is not None else preset["hover"]
        self._fg_pressed:ColorToken=pressed_color if pressed_color is not None else preset["pressed"]
        self._fg_selected:ColorToken=selected_color if selected_color is not None else preset["selected"]
        self._fg_selected_hover:ColorToken=selected_hover_color if selected_hover_color is not None else preset["selected_hover"]
        self._text_normal:ColorToken=text_color if text_color is not None else preset["text"]
        self._text_selected:ColorToken=selected_text_color if selected_text_color is not None else preset["selected_text"]
        self._border_normal:ColorToken=border_color if border_color is not None else preset["border"]
        self._border_hover:ColorToken=border_hover_color if border_hover_color is not None else preset["border_hover"]
        self._border_width_val:int=border_width if border_width is not None else preset["border_width"]
        self._selected=selected
        self._hovered=False
        self._pressed=False
        self._anim_handle:int|None=None
        self._last_visual:tuple[Any,...]|None=None
        self._bound_leaves:set[int]=set()
        self._user_cursor=cursor
        self._debounce_ms=400 if variant in ("accent","danger") else 0
        self._last_invoke_ts=0.0

        super().__init__(
            master,
            text=text,
            command=command,
            fg_color=self._fg_normal,
            hover_color=self._fg_hover,
            text_color=self._text_normal,
            text_color_disabled=DISABLED_TEXT,
            border_color=self._border_normal,
            border_width=self._border_width_val,
            corner_radius=corner_radius,
            font=font if font is not None else FONTS["body_semi"],
            cursor=cursor,
            hover=False,
            **kwargs,
        )
        self._bind_leaf_events()
        self._refresh_visual()
        register_hover_target(self,self._resync_hover)

        if tooltip_text:
            Tooltip(self,tooltip_text,delay_ms=500,side="bottom")
        elif str(kwargs.get("state","normal"))=="disabled":
            Tooltip(self,"Available in a later build",delay_ms=500,side="bottom")

    @property
    def selected(self)->bool:
        """Return whether button is currently selected."""
        return self._selected

    @property
    def hovered(self)->bool:
        """Return whether pointer is currently hovering this button."""
        return self._hovered

    def configure(self,**kwargs:Any)->Any:
        """Forward configuration and reset debounce when label or state changes."""
        if "text" in kwargs or "state" in kwargs:
            self._last_invoke_ts=0.0
        return super().configure(**kwargs)

    def set_variant(self,variant:str)->None:
        """Switch button visual preset dynamically (e.g. active tab)."""
        preset=_variant_colors(variant)
        self._fg_normal=preset["fg"]
        self._fg_hover=preset["hover"]
        self._fg_pressed=preset["pressed"]
        self._fg_selected=preset["selected"]
        self._fg_selected_hover=preset["selected_hover"]
        self._text_normal=preset["text"]
        self._text_selected=preset["selected_text"]
        self._border_normal=preset["border"]
        self._border_hover=preset["border_hover"]
        self._border_width_val=preset["border_width"]
        self._last_visual=None
        self._refresh_visual()
        return self._hovered

    @property
    def pressed(self)->bool:
        """Return whether pointer is currently pressing this button."""
        return self._pressed

    def set_selected(self,value:bool)->None:
        """Update selected state."""
        if self._selected!=value:
            self._selected=value
            self._refresh_visual()

    def _is_enabled(self)->bool:
        """Return True when button state is normal."""
        try:
            return str(self.cget("state"))!="disabled"
        except TclError:
            return False

    def _create_bindings(self,sequence:str|None=None)->None:
        """Preserve HoverButton leaf handlers across CTkButton configure calls."""
        if sequence is None or sequence in ("<Enter>","<Leave>","<ButtonPress-1>","<ButtonRelease-1>","<FocusOut>"):
            self._bind_leaf_events()

    def _bind_leaf_events(self)->None:
        """Bind each internal Tk leaf widget cleanly once without shadowing CTkButton."""
        if not hasattr(self,"_bound_leaves"):
            self._bound_leaves=set()
        for attr in ("_canvas","_text_label","_image_label"):
            node=getattr(self,attr,None)
            if node is None or id(node) in self._bound_leaves:
                continue
            self._bound_leaves.add(id(node))
            try:
                node.bind("<Enter>",self._hb_enter,add="+")
                node.bind("<Leave>",self._hb_leave,add="+")
                node.bind("<ButtonPress-1>",self._hb_press,add="+")
                node.bind("<ButtonRelease-1>",self._hb_release,add="+")
            except TclError:
                pass
        try:
            top=self.winfo_toplevel()
            if id(top) not in self._bound_leaves:
                self._bound_leaves.add(id(top))
                top.bind("<Deactivate>",self._hb_focus_out,add="+")
        except TclError:
            pass

    def _hb_enter(self,_event:Any=None)->None:
        """Apply hover appearance."""
        if not self._is_enabled():
            return
        if not self._hovered:
            self._hovered=True
            self._refresh_visual()

    def _hb_leave(self,event:Any=None)->None:
        """Clear hover and pressed when pointer exits button bounds."""
        if event is not None and pointer_inside(self,event):
            return
        if self._hovered or self._pressed:
            self._hovered=False
            self._pressed=False
            self._refresh_visual()

    def _hb_press(self,_event:Any=None)->None:
        """Apply pressed appearance."""
        if not self._is_enabled():
            return
        self._pressed=True
        self._refresh_visual()

    def _hb_release(self,event:Any=None)->None:
        """Fire command when released inside bounds after press."""
        was_pressed=self._pressed
        self._pressed=False
        inside=(event is None or pointer_inside(self,event)) and self._is_enabled()
        self._hovered=inside
        self._refresh_visual()
        if was_pressed and inside and self._command is not None:
            if self._debounce_ms>0:
                now=monotonic()
                if now-self._last_invoke_ts<(self._debounce_ms/1000.0):
                    return
                self._last_invoke_ts=now
            self._command()

    def _hb_focus_out(self,event:Any=None)->None:
        """Clear pressed state when window loses focus during press."""
        try:
            if not self.winfo_exists():
                return
            if event is not None and getattr(event,"widget",None) is not self.winfo_toplevel():
                return
        except TclError:
            return
        if self._pressed:
            self._pressed=False
            self._refresh_visual()

    def _resync_hover(self,px:int,py:int)->None:
        """Recompute hover state from pointer coordinates and clear pressed."""
        inside=coords_inside(self,px,py) and self._is_enabled()
        if self._pressed or self._hovered!=inside:
            self._pressed=False
            self._hovered=inside
            self._refresh_visual()

    def _refresh_visual(self)->None:
        """Synchronize fill, border, text, and cursor with interaction state."""
        try:
            if not self.winfo_exists():
                return
            enabled=self._is_enabled()
            if not enabled:
                fg=RAISED
                tc=DISABLED_TEXT
                bc=BORDER
            elif self._pressed and enabled:
                fg=self._fg_pressed
                tc=self._text_selected if self._selected else self._text_normal
                bc=self._border_hover
            elif self._selected:
                fg=self._fg_selected_hover if self._hovered else self._fg_selected
                tc=self._text_selected
                bc=self._border_hover if self._hovered else self._border_normal
            elif self._hovered and enabled:
                fg=self._fg_hover
                tc=self._text_normal
                bc=self._border_hover
            else:
                fg=self._fg_normal
                tc=self._text_normal
                bc=self._border_normal
            cur=self._user_cursor if enabled else "arrow"
            state=(fg,tc,bc,cur)
            if state==self._last_visual:
                return
            self._last_visual=state
            self.configure(
                fg_color=fg,
                text_color=tc,
                border_color=bc,
                cursor=cur,
            )
        except TclError:
            pass

def _variant_colors(variant:str)->dict[str,Any]:
    """Return Aurora Study palette mapping for a button variant."""
    if variant=="accent":
        return {
            "fg":ACCENT_BTN,
            "hover":ACCENT_HOVER,
            "pressed":ACCENT_PRESSED,
            "selected":ACCENT_PRESSED,
            "selected_hover":ACCENT_HOVER,
            "text":ACCENT_TEXT,
            "selected_text":ACCENT_TEXT,
            "border":ACCENT_BTN,
            "border_hover":ACCENT_HOVER,
            "border_width":0,
        }
    if variant=="hero_primary":
        return {
            "fg":("#FFFFFF","#FFFFFF"),
            "hover":("#F3F0FF","#EDE9FF"),
            "pressed":("#E4DCFF","#DCD4FF"),
            "selected":("#EDE9FF","#EDE9FF"),
            "selected_hover":("#FFFFFF","#FFFFFF"),
            "text":("#3E25AC","#3E25AC"),
            "selected_text":("#3E25AC","#3E25AC"),
            "border":("#FFFFFF","#FFFFFF"),
            "border_hover":("#EDE9FF","#EDE9FF"),
            "border_width":0,
        }
    if variant=="hero_secondary":
        return {
            "fg":("#4933B8","#2F2666"),
            "hover":("#3D28A3","#3B307D"),
            "pressed":("#301E85","#261E52"),
            "selected":("#3D28A3","#3B307D"),
            "selected_hover":("#4933B8","#2F2666"),
            "text":("#FFFFFF","#FFFFFF"),
            "selected_text":("#FFFFFF","#FFFFFF"),
            "border":("#A99BFF","#7D6FD4"),
            "border_hover":("#FFFFFF","#A99BFF"),
            "border_width":1,
        }
    if variant=="danger":
        return {
            "fg":DANGER_BTN,
            "hover":DANGER_HOVER,
            "pressed":DANGER_PRESSED,
            "selected":DANGER_PRESSED,
            "selected_hover":DANGER_HOVER,
            "text":ON_DANGER,
            "selected_text":ON_DANGER,
            "border":DANGER_BTN,
            "border_hover":DANGER_HOVER,
            "border_width":0,
        }
    if variant=="ghost":
        return {
            "fg":"transparent",
            "hover":HOVER,
            "pressed":PRESSED,
            "selected":RAISED,
            "selected_hover":HOVER,
            "text":TEXT,
            "selected_text":ACCENT_BTN,
            "border":BORDER,
            "border_hover":BORDER_STRONG,
            "border_width":0,
        }
    if variant=="surface":
        return {
            "fg":SURFACE,
            "hover":HOVER,
            "pressed":PRESSED,
            "selected":RAISED,
            "selected_hover":HOVER,
            "text":TEXT,
            "selected_text":ACCENT_BTN,
            "border":BORDER,
            "border_hover":BORDER_STRONG,
            "border_width":1,
        }
    return {
        "fg":RAISED,
        "hover":HOVER,
        "pressed":PRESSED,
        "selected":ACCENT_BTN,
        "selected_hover":ACCENT_HOVER,
        "text":TEXT,
        "selected_text":ACCENT_TEXT,
        "border":BORDER,
        "border_hover":BORDER_STRONG,
        "border_width":1,
    }
