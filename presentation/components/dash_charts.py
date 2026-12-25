"""Themed Matplotlib chart card using Agg backend and FigureCanvasTkAgg with debounced redraws."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from matplotlib import use as mpl_use
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from presentation.animations import AfterScheduler,AppState
from presentation.theme import BORDER,FONTS,MUTED,pick,RADIUS_LG,register_theme_listener,resolve_mode,SURFACE,TEXT,unregister_theme_listener
from tkinter import TclError
from typing import Any

mpl_use("Agg")

class ThemedChartCard(CTkFrame):
    """Card hosting a Matplotlib FigureCanvasTkAgg redrawn only on data, theme, or >=8px resize."""

    def __init__(
        self,
        master:Any,
        title:str,
        subtitle:str,
        draw_fn:Callable[[Figure,str],None],
        app_state:AppState|None=None,
        scheduler:AfterScheduler|None=None,
    )->None:
        """Create themed chart card with guarded resize and visibility redraws."""
        super().__init__(
            master,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        self._draw_fn=draw_fn
        self._app_state=app_state
        self._scheduler=scheduler
        self._last_size=(0,0)
        self._resize_job:str|None=None
        self._dirty=True

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(1,weight=1)

        head=CTkFrame(self,fg_color="transparent")
        head.grid(row=0,column=0,sticky="ew",padx=16,pady=(12,4))
        head.grid_columnconfigure(0,weight=1)
        CTkLabel(head,text=title,font=FONTS["subheading"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        CTkLabel(head,text=subtitle,font=FONTS["caption"],text_color=MUTED,anchor="w").grid(row=1,column=0,sticky="w")

        self._host=CTkFrame(self,fg_color=SURFACE,corner_radius=0)
        self._host.grid(row=1,column=0,sticky="nsew",padx=10,pady=(0,10))
        self._host.grid_columnconfigure(0,weight=1)
        self._host.grid_rowconfigure(0,weight=1)

        self._figure:Figure|None=None
        self._mpl_canvas:FigureCanvasTkAgg|None=None
        self._widget:Any=None
        self._host.bind("<Configure>",self._on_configure,add="+")
        register_theme_listener(self._on_theme_changed)

    def _on_theme_changed(self,_mode:str)->None:
        """Redraw chart immediately on theme switch regardless of scroll/visibility."""
        self.mark_dirty_and_redraw()

    def ensure_canvas(self)->bool:
        """Construct Figure and FigureCanvasTkAgg once with themed background and initial draw."""
        if self._figure is not None and self._widget is not None:
            return True
        try:
            if not self._host.winfo_exists():
                return False
            mode=resolve_mode()
            surf=pick(SURFACE,mode)
            self._figure=Figure(figsize=(4.4,2.3),dpi=96,facecolor=surf)
            self._mpl_canvas=FigureCanvasTkAgg(self._figure,master=self._host)
            self._widget=self._mpl_canvas.get_tk_widget()
            self._widget.configure(highlightthickness=0,bd=0,bg=surf,highlightbackground=surf)
            self._widget.grid(row=0,column=0,sticky="nsew")
            self._draw_fn(self._figure,mode)
            self._mpl_canvas.draw()
            self._dirty=False
            return True
        except TclError:
            return False

    def _on_configure(self,event:Any)->None:
        """Debounce chart redraws on >= 8 px container size change."""
        w=max(160,int(getattr(event,"width",0)))
        h=max(120,int(getattr(event,"height",0)))
        if abs(w-self._last_size[0])<8 and abs(h-self._last_size[1])<8:
            return
        self._last_size=(w,h)
        if self._app_state is not None and self._app_state.resizing:
            self._dirty=True
            return
        self._schedule_redraw()

    def _is_visible(self)->bool:
        """Return True when the chart widget is mapped and visible."""
        try:
            return bool(self.winfo_exists() and self.winfo_ismapped())
        except TclError:
            return False

    def _schedule_redraw(self)->None:
        """Debounce resize redraws by 200 ms."""
        if self._scheduler is not None:
            if self._resize_job is not None:
                self._scheduler.cancel(self._resize_job)
            self._resize_job=self._scheduler.schedule(200,self.redraw)
        else:
            self.redraw()

    def mark_dirty_and_redraw(self)->None:
        """Mark data/theme stale and redraw with draw_idle even if off-screen."""
        self._dirty=True
        self.redraw()

    def redraw_if_dirty(self)->None:
        """Flush deferred redraw when page becomes visible or resize settles."""
        if self._dirty:
            self.redraw()

    def redraw(self)->None:
        """Render figure using active theme tokens and current widget dimensions."""
        self._resize_job=None
        self._dirty=False
        try:
            if not self.ensure_canvas():
                return
            if self._widget is None or self._figure is None or self._mpl_canvas is None:
                return
            if not self._widget.winfo_exists():
                return
            mode=resolve_mode()
            surf=pick(SURFACE,mode)
            self._widget.configure(bg=surf,highlightbackground=surf)
            w,h=self._last_size
            if w>80 and h>80:
                dpi=float(self._figure.get_dpi() or 96.0)
                self._figure.set_size_inches(max(2.2,w/dpi),max(1.6,h/dpi),forward=False)
            self._figure.clear()
            self._figure.patch.set_facecolor(surf)
            self._draw_fn(self._figure,mode)
            self._mpl_canvas.draw_idle()
        except TclError:
            pass

    def dispose(self)->None:
        """Cancel pending resize timers and unregister theme listener."""
        unregister_theme_listener(self._on_theme_changed)
        if self._resize_job is not None and self._scheduler is not None:
            self._scheduler.cancel(self._resize_job)
            self._resize_job=None
