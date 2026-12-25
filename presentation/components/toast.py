"""Non-blocking stacked toast notifications with auto-dismiss, hover-pause, and click-to-dismiss."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.animations import AfterScheduler
from presentation.theme import ACCENT,BORDER,DANGER,FONTS,icon,icon_font,RADIUS_MD,SUCCESS,SURFACE,TEXT,WARNING
from time import monotonic
from tkinter import Misc,TclError
from typing import Any

_MAX_TOASTS=3
_DEFAULT_MS=4000
_WARN_ERR_MS=6000

class _ToastEntry:
    """Single toast card owning its widget, timer handle, and hover-pause state."""

    def __init__(
        self,
        root:Misc,
        scheduler:AfterScheduler,
        message:str,
        kind:str,
        duration_ms:int,
        on_dismiss:Callable[["_ToastEntry"],None],
    )->None:
        """Create and bind a single dismissible toast notification card."""
        self.root=root
        self.scheduler=scheduler
        self.message=message
        self.kind=kind
        self.duration_ms=duration_ms
        self.remaining_ms=duration_ms
        self.started_at=monotonic()
        self.paused=False
        self.closed=False
        self.job_id:str|None=None
        self._on_dismiss=on_dismiss

        if kind=="success":
            stripe,ic_name=SUCCESS,"check"
        elif kind=="warning":
            stripe,ic_name=WARNING,"warning"
        elif kind in ("error","danger"):
            stripe,ic_name=DANGER,"warning"
        else:
            stripe,ic_name=ACCENT,"info"

        self.card=CTkFrame(
            root,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_MD,
            cursor="hand2",
        )
        bar=CTkFrame(self.card,width=4,height=24,fg_color=stripe,corner_radius=2)
        bar.pack(side="left",padx=(10,8),pady=8)
        ic_lbl=CTkLabel(self.card,text=icon(ic_name),font=icon_font(14),text_color=stripe,cursor="hand2")
        ic_lbl.pack(side="left",padx=(0,8),pady=8)
        msg_lbl=CTkLabel(self.card,text=message,font=FONTS["small"],text_color=TEXT,cursor="hand2")
        msg_lbl.pack(side="left",padx=(0,14),pady=8)

        for w in (self.card,bar,ic_lbl,msg_lbl):
            w.bind("<ButtonRelease-1>",self._on_click,add="+")
            w.bind("<Enter>",self._on_enter,add="+")
            w.bind("<Leave>",self._on_leave,add="+")

        self._schedule_timer(self.remaining_ms)

    def _schedule_timer(self,delay_ms:int)->None:
        """Schedule auto-dismiss timer for this toast."""
        self.cancel_timer()
        if self.closed:
            return
        self.started_at=monotonic()
        self.remaining_ms=max(100,delay_ms)
        self.job_id=self.scheduler.schedule(self.remaining_ms,self._expire)

    def cancel_timer(self)->None:
        """Cancel pending auto-dismiss job."""
        if self.job_id is not None:
            self.scheduler.cancel(self.job_id)
            self.job_id=None

    def _expire(self)->None:
        """Dismiss toast when its timer fires."""
        self.job_id=None
        if not self.closed and not self.paused:
            self._on_dismiss(self)

    def _on_click(self,_event:Any=None)->None:
        """Dismiss toast immediately when clicked."""
        if not self.closed:
            self._on_dismiss(self)

    def _pointer_inside(self)->bool:
        """Return True when pointer is inside the toast card bounding box."""
        try:
            if not self.card.winfo_exists():
                return False
            px,py=self.card.winfo_pointerx(),self.card.winfo_pointery()
            x0,y0=self.card.winfo_rootx(),self.card.winfo_rooty()
            return x0<=px<x0+self.card.winfo_width() and y0<=py<y0+self.card.winfo_height()
        except TclError:
            return False

    def _on_enter(self,_event:Any=None)->None:
        """Pause auto-dismiss timer while pointer hovers over toast."""
        if self.closed or self.paused:
            return
        self.paused=True
        elapsed_ms=int(round((monotonic()-self.started_at)*1000.0))
        self.remaining_ms=max(400,self.remaining_ms-elapsed_ms)
        self.cancel_timer()

    def _on_leave(self,_event:Any=None)->None:
        """Resume auto-dismiss timer when pointer leaves toast bounds."""
        if self.closed or not self.paused or self._pointer_inside():
            return
        self.paused=False
        self._schedule_timer(self.remaining_ms)

    def destroy(self)->None:
        """Cancel timer and destroy toast widget."""
        self.closed=True
        self.cancel_timer()
        try:
            if self.card.winfo_exists():
                self.card.destroy()
        except TclError:
            pass

class ToastManager:
    """Stacked bottom-right toast manager capped at 3 simultaneous notifications."""

    def __init__(self,root:Misc,scheduler:AfterScheduler)->None:
        """Create toast manager bound to root window."""
        self._root=root
        self._scheduler=scheduler
        self._entries:list[_ToastEntry]=[]

    def show(self,message:str,kind:str="info",duration_ms:int|None=None)->None:
        """Show a toast notification, deduplicating identical messages and capping at 3."""
        if duration_ms is None:
            delay=_WARN_ERR_MS if kind in ("error","danger","warning") else _DEFAULT_MS
        else:
            delay=max(500,int(duration_ms))

        for existing in list(self._entries):
            if existing.message==message:
                self._remove_entry(existing)

        while len(self._entries)>=_MAX_TOASTS:
            oldest=self._entries[0]
            self._remove_entry(oldest)

        try:
            entry=_ToastEntry(
                self._root,
                self._scheduler,
                message=message,
                kind=kind,
                duration_ms=delay,
                on_dismiss=self._remove_entry,
            )
        except TclError:
            return
        self._entries.append(entry)
        self._relayout()

    def _remove_entry(self,entry:_ToastEntry)->None:
        """Dismiss a single toast and relayout remaining stack."""
        if entry in self._entries:
            self._entries.remove(entry)
        entry.destroy()
        self._relayout()

    def _relayout(self)->None:
        """Position active toast cards in bottom-right stack."""
        for idx,entry in enumerate(reversed(self._entries)):
            try:
                if entry.card.winfo_exists():
                    entry.card.place(relx=1.0,rely=1.0,x=-24,y=-(42+idx*50),anchor="se")
                    entry.card.lift()
            except TclError:
                pass

    def clear_all(self)->None:
        """Dismiss all active toasts and cancel every timer handle."""
        entries=list(self._entries)
        self._entries.clear()
        for entry in entries:
            entry.destroy()

    def hide(self)->None:
        """Dismiss all active toasts (compatibility alias for clear_all)."""
        self.clear_all()
