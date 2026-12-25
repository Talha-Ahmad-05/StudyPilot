"""Single-handler composite click bindings, hover resync, and tooltips."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.theme import BORDER,FONTS,pick,RADIUS_SM,RAISED,TEXT
from tkinter import Misc,TclError,Toplevel
from typing import Any

_HOVER_TARGETS:dict[int,tuple[Misc,Callable[[int,int],None]]]={}
_RESYNC_JOBS:dict[int,str]={}

def _collect_raw_targets(root_widget:Misc)->list[Misc]:
    """Collect deduplicated inner Tk widgets without triggering CTk double-binds."""
    seen:set[int]=set()
    out:list[Misc]=[]

    def _add(node:Any)->None:
        if node is None:
            return
        nid=id(node)
        if nid not in seen:
            seen.add(nid)
            out.append(node)

    def _walk(node:Misc)->None:
        # CTk containers delegate .bind() to internal widgets, so bind raw Tk leaves directly
        added_internal=False
        for attr in ("_canvas","_label","_text_label","_image_label"):
            inner=getattr(node,attr,None)
            if inner is not None:
                _add(inner)
                added_internal=True
        if not added_internal:
            _add(node)
        try:
            for child in node.winfo_children():
                if id(child) not in seen:
                    _walk(child)
        except TclError:
            pass

    _walk(root_widget)
    return out

def coords_inside(widget:Misc,x_root:int,y_root:int)->bool:
    """Return True when root coordinates fall inside widget bounds."""
    try:
        if not widget.winfo_exists() or not widget.winfo_ismapped():
            return False
        x0=widget.winfo_rootx()
        y0=widget.winfo_rooty()
        return x0<=x_root<x0+widget.winfo_width() and y0<=y_root<y0+widget.winfo_height()
    except TclError:
        return False

def pointer_inside(widget:Misc,event:Any)->bool:
    """Return True if event screen coordinates lie inside widget bounds."""
    if event is None or not hasattr(event,"x_root"):
        return False
    try:
        return coords_inside(widget,int(event.x_root),int(event.y_root))
    except (ValueError,TypeError):
        return False

def register_hover_target(widget:Misc,resync_cb:Callable[[int,int],None])->None:
    """Register widget callback to recompute hover and clear pressed on layout changes."""
    wid=id(widget)
    _HOVER_TARGETS[wid]=(widget,resync_cb)

    def _on_destroy(event:Any=None)->None:
        if event is None or getattr(event,"widget",None) is widget:
            _HOVER_TARGETS.pop(wid,None)

    raw_host=getattr(widget,"_canvas",widget)
    try:
        raw_host.bind("<Destroy>",_on_destroy,add="+")
    except TclError:
        pass

def clear_hover_targets()->None:
    """Clear hover registry on application shutdown."""
    _HOVER_TARGETS.clear()
    _RESYNC_JOBS.clear()

def resync_hover(root:Misc)->None:
    """Schedule one idle pass recomputing hover from pointer coords and clearing pressed."""
    rid=id(root)
    if rid in _RESYNC_JOBS:
        return
    try:
        if not root.winfo_exists():
            return
    except TclError:
        return

    def _run()->None:
        _RESYNC_JOBS.pop(rid,None)
        try:
            if not root.winfo_exists():
                return
            px=root.winfo_pointerx()
            py=root.winfo_pointery()
        except TclError:
            return
        for wid,(widget,cb) in list(_HOVER_TARGETS.items()):
            try:
                if not widget.winfo_exists():
                    _HOVER_TARGETS.pop(wid,None)
                    continue
                cb(px,py)
            except TclError:
                _HOVER_TARGETS.pop(wid,None)

    try:
        _RESYNC_JOBS[rid]=root.after_idle(_run)
    except TclError:
        pass

def bind_click(
    widget:Misc,
    command:Callable[[],None]|None,
    on_hover:Callable[[bool],None]|None=None,
    on_press:Callable[[bool],None]|None=None,
    is_enabled:Callable[[],bool]|None=None,
    cursor:str="hand2",
    tooltip_text:str|None=None,
)->None:
    """Bind click, hover, and press once per descendant with instance-owned state."""
    state={"hovered":False,"pressed":False}
    widget._is_bind_click=True  # type: ignore[attr-defined]
    widget._bind_click_command=command  # type: ignore[attr-defined]
    widget._bind_click_enabled=is_enabled  # type: ignore[attr-defined]
    if tooltip_text:
        widget._tooltip_text=tooltip_text  # type: ignore[attr-defined]

    def _enabled()->bool:
        return True if is_enabled is None else bool(is_enabled())

    def _handle_enter(_event:Any=None)->None:
        if not _enabled():
            return
        if not state["hovered"]:
            state["hovered"]=True
            if on_hover is not None:
                on_hover(True)

    def _handle_leave(event:Any=None)->None:
        if event is not None and pointer_inside(widget,event):
            return
        was_p=state["pressed"]
        was_h=state["hovered"]
        state["pressed"]=False
        state["hovered"]=False
        if was_p and on_press is not None:
            on_press(False)
        if was_h and on_hover is not None:
            on_hover(False)

    def _handle_press(_event:Any=None)->None:
        if not _enabled():
            return
        state["pressed"]=True
        if on_press is not None:
            on_press(True)

    def _handle_release(event:Any=None)->None:
        was_pressed=state["pressed"]
        state["pressed"]=False
        if on_press is not None:
            on_press(False)
        inside=(event is None or pointer_inside(widget,event)) and _enabled()
        state["hovered"]=inside
        if on_hover is not None:
            on_hover(inside)
        if was_pressed and inside and command is not None:
            command()

    def _handle_focus_out(event:Any=None)->None:
        try:
            if not widget.winfo_exists():
                return
            if event is not None and getattr(event,"widget",None) is not widget.winfo_toplevel():
                return
        except TclError:
            return
        if state["pressed"]:
            state["pressed"]=False
            if on_press is not None:
                on_press(False)

    def _resync(px:int,py:int)->None:
        inside=coords_inside(widget,px,py) and _enabled()
        was_p=state["pressed"]
        was_h=state["hovered"]
        state["pressed"]=False
        state["hovered"]=inside
        if was_p and on_press is not None:
            on_press(False)
        if was_h!=inside and on_hover is not None:
            on_hover(inside)

    for target in _collect_raw_targets(widget):
        try:
            target.bind("<Enter>",_handle_enter,add="+")
            target.bind("<Leave>",_handle_leave,add="+")
            target.bind("<ButtonPress-1>",_handle_press,add="+")
            target.bind("<ButtonRelease-1>",_handle_release,add="+")
            target.configure(cursor=cursor)  # type: ignore[call-arg]
        except TclError:
            pass
    try:
        widget.winfo_toplevel().bind("<Deactivate>",_handle_focus_out,add="+")
    except TclError:
        pass

    register_hover_target(widget,_resync)

class Tooltip:
    """Floating themed tooltip anchored near a widget on pointer hover."""

    def __init__(self,widget:Misc,text:str,delay_ms:int=500,side:str="right")->None:
        """Attach hover tooltip behavior once per raw inner widget."""
        self._widget=widget
        self._text=text
        self._delay_ms=delay_ms
        self._side=side
        self._after_id:str|None=None
        self._win:Toplevel|None=None
        widget._tooltip_text=text  # type: ignore[attr-defined]
        for target in _collect_raw_targets(widget):
            try:
                target.bind("<Enter>",self._schedule,add="+")
                target.bind("<Leave>",self._on_leave,add="+")
                target.bind("<ButtonPress-1>",self.hide,add="+")
                target.bind("<ButtonPress>",self.hide,add="+")
                target.bind("<FocusOut>",self.hide,add="+")
                target.bind("<Destroy>",self._on_destroy,add="+")
            except TclError:
                pass

    def set_text(self,text:str)->None:
        """Update tooltip text."""
        self._text=text
        self._widget._tooltip_text=text  # type: ignore[attr-defined]

    def _on_destroy(self,event:Any=None)->None:
        """Hide tooltip when host widget is destroyed."""
        if event is None or getattr(event,"widget",None) is self._widget:
            self.hide()

    def _schedule(self,_event:Any=None)->None:
        """Queue delayed tooltip display."""
        if self._after_id is not None or self._win is not None:
            return
        try:
            if not self._widget.winfo_exists():
                return
            self._after_id=self._widget.after(self._delay_ms,self.show)
        except TclError:
            pass

    def _on_leave(self,event:Any=None)->None:
        """Cancel or dismiss tooltip once pointer exits widget bounds."""
        if event is not None and pointer_inside(self._widget,event):
            return
        self.hide()

    def show(self)->None:
        """Render floating tooltip window near the anchor widget."""
        self._after_id=None
        if self._win is not None or not self._text:
            return
        try:
            if not self._widget.winfo_exists() or not self._widget.winfo_ismapped():
                return
            win=Toplevel(self._widget,takefocus=0)
            win.overrideredirect(True)
            win.attributes("-topmost",True)
            try:
                win.attributes("-disabled",True)
            except TclError:
                pass
            bg_hex=pick(RAISED)
            win.configure(bg=bg_hex)
            frame=CTkFrame(win,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_SM)
            frame.pack(fill="both",expand=True)
            lbl=CTkLabel(frame,text=self._text,font=FONTS["caption_bold"],text_color=TEXT,padx=10,pady=4)
            lbl.pack()
            tw=max(76,len(self._text)*7+26)
            th=28
            px=self._widget.winfo_pointerx()
            py=self._widget.winfo_pointery()
            if px>0 and py>0:
                x=px+16
                y=py+16
            else:
                x=self._widget.winfo_rootx()+self._widget.winfo_width()+16
                y=self._widget.winfo_rooty()+self._widget.winfo_height()+16
            sw=self._widget.winfo_screenwidth()
            sh=self._widget.winfo_screenheight()
            x=max(4,min(x,sw-tw-4))
            y=max(4,min(y,sh-th-4))
            win.geometry(f"+{x}+{y}")
            self._win=win
        except TclError:
            self.hide()

    def hide(self,_event:Any=None)->None:
        """Cancel pending timer and destroy tooltip window."""
        if self._after_id is not None:
            try:
                self._widget.after_cancel(self._after_id)
            except TclError:
                pass
            self._after_id=None
        if self._win is not None:
            win=self._win
            self._win=None
            try:
                if win.winfo_exists():
                    win.destroy()
            except TclError:
                pass
