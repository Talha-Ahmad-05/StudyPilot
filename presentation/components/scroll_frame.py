"""Lightweight Canvas-based vertical scroll container with slim themed scrollbar."""

from customtkinter import CTkFrame
from presentation.theme import ACCENT,BG,BORDER_STRONG,pick,RAISED,register_theme_listener,resolve_mode,SURFACE,unregister_theme_listener
from tkinter import Canvas,Frame,TclError,Text
from tkinter.ttk import Treeview
from typing import Any

_SCROLLBAR_W=10
_UNIT_PX=18

class CanvasScrollFrame(Frame):
    """Vertical scroll container using a Canvas, slim 10px scrollbar, and enter/leave wheel."""

    def __init__(
        self,
        master:Any,
        bg_token:Any=BG,
        fill_viewport:bool=True,
    )->None:
        """Create a themed vertical CanvasScrollFrame."""
        super().__init__(master,bg=pick(bg_token),bd=0,highlightthickness=0)
        self._bg_token=bg_token
        self._fill_viewport=fill_viewport
        self._can_scroll=False
        self._sync_job:str|None=None
        self._wheel_bind_id:str|None=None
        self._wheel_toplevel:Any=None
        self._wheel_accum=0.0
        self._vbar_hover=False
        self._vbar_dragging=False
        self._drag_start_y=0
        self._drag_start_top=0.0
        self._thumb_coords=(0.0,1.0)
        self._disposed=False

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._canvas=Canvas(
            self,
            bg=pick(bg_token),
            highlightthickness=0,
            bd=0,
            yscrollincrement=_UNIT_PX,
        )
        self._canvas.grid(row=0,column=0,sticky="nsew")

        self.content=CTkFrame(self._canvas,fg_color=bg_token,corner_radius=0)
        self.content.grid_columnconfigure(0,weight=1)
        self.content.grid_rowconfigure(0,weight=1)
        self._win_id=self._canvas.create_window((0,0),window=self.content,anchor="nw")

        self._vbar=Canvas(
            self,
            width=_SCROLLBAR_W,
            bg=pick(bg_token),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._vbar.bind("<Enter>",self._on_vbar_enter,add="+")
        self._vbar.bind("<Leave>",self._on_vbar_leave,add="+")
        self._vbar.bind("<ButtonPress-1>",self._on_vbar_press,add="+")
        self._vbar.bind("<B1-Motion>",self._on_vbar_drag,add="+")
        self._vbar.bind("<ButtonRelease-1>",self._on_vbar_release,add="+")
        self._vbar.bind("<Configure>",lambda _e:self._redraw_scrollbar(),add="+")

        self._canvas.bind("<Configure>",lambda _e:self._schedule_sync(),add="+")
        self.content.bind("<Configure>",lambda _e:self._schedule_sync(),add="+")
        self.bind("<Enter>",self._on_enter,add="+")
        self.bind("<Leave>",self._on_leave,add="+")
        self.bind("<Destroy>",lambda _e:self.dispose(),add="+")

        register_theme_listener(self._on_theme_changed)

    def _on_theme_changed(self,mode:str)->None:
        """Update Canvas and slim scrollbar colors on live theme change."""
        if self._disposed:
            return
        try:
            bg=pick(self._bg_token,mode)
            if self.winfo_exists():
                self.configure(bg=bg)
            if self._canvas.winfo_exists():
                self._canvas.configure(bg=bg)
            if self._vbar.winfo_exists():
                self._vbar.configure(bg=bg)
            self._redraw_scrollbar(mode)
        except TclError:
            pass

    def _schedule_sync(self)->None:
        """Debounce scrollregion and viewport-height synchronization."""
        if self._disposed:
            return
        if self._sync_job is not None:
            try:
                self.after_cancel(self._sync_job)
            except TclError:
                pass
            self._sync_job=None
        try:
            self._sync_job=self.after(16,self._sync_geometry)
        except TclError:
            pass

    def _sync_geometry(self)->None:
        """Update inner window dimensions, scrollregion, and scrollbar visibility."""
        self._sync_job=None
        if self._disposed:
            return
        try:
            if not self._canvas.winfo_exists() or not self.content.winfo_exists():
                return
            cw=self._canvas.winfo_width()
            ch=self._canvas.winfo_height()
            if cw<=1 or ch<=1:
                return
            req_h=max(1,self.content.winfo_reqheight())
            target_h=max(ch,req_h) if self._fill_viewport else req_h

            y0,_y1=self._canvas.yview()
            self._canvas.itemconfigure(self._win_id,width=cw,height=target_h)
            self._canvas.configure(scrollregion=(0,0,cw,target_h))

            can_scroll=target_h>(ch+2)
            self._can_scroll=can_scroll
            if can_scroll:
                if not self._vbar.winfo_ismapped():
                    self._vbar.grid(row=0,column=1,sticky="ns",padx=(2,2),pady=4)
                max_top=max(0.0,1.0-(ch/float(target_h)))
                self._canvas.yview_moveto(min(max_top,max(0.0,y0)))
            else:
                if self._vbar.winfo_ismapped():
                    self._vbar.grid_forget()
                self._canvas.yview_moveto(0.0)
            self._redraw_scrollbar()
        except TclError:
            pass

    def _redraw_scrollbar(self,mode:str|None=None)->None:
        """Draw the slim 10px themed thumb matching current yview fraction."""
        if self._disposed or not self._can_scroll:
            return
        try:
            if not self._vbar.winfo_exists() or not self._vbar.winfo_ismapped():
                return
            m=mode if mode is not None else resolve_mode()
            h=max(1,self._vbar.winfo_height())
            w=max(1,self._vbar.winfo_width())
            top,bot=self._canvas.yview()
            span=max(0.08,bot-top)
            y0=max(2,int(round(top*h)))
            y1=min(h-2,max(y0+22,int(round((top+span)*h))))
            if y1>h-2:
                y1=h-2
                y0=max(2,y1-22)
            self._thumb_coords=(top,bot)

            cv=self._vbar
            cv.delete("all")
            track=pick(SURFACE if self._bg_token is BG else RAISED,m)
            thumb=pick(ACCENT if (self._vbar_hover or self._vbar_dragging) else BORDER_STRONG,m)
            cv.create_rectangle(2,2,w-2,h-2,fill=track,outline="")
            cv.create_rectangle(2,y0,w-2,y1,fill=thumb,outline="")
        except TclError:
            pass

    def _on_vbar_enter(self,_event:Any=None)->None:
        self._vbar_hover=True
        self._redraw_scrollbar()

    def _on_vbar_leave(self,_event:Any=None)->None:
        self._vbar_hover=False
        self._redraw_scrollbar()

    def _on_vbar_press(self,event:Any)->None:
        """Start thumb drag or jump to clicked track position."""
        if not self._can_scroll:
            return
        try:
            h=max(1,self._vbar.winfo_height())
            top,bot=self._canvas.yview()
            span=max(0.05,bot-top)
            y_frac=max(0.0,min(1.0,float(event.y)/float(h)))
            if not (top<=y_frac<=bot):
                self._canvas.yview_moveto(max(0.0,min(1.0-span,y_frac-(span/2.0))))
                top,_=self._canvas.yview()
            self._vbar_dragging=True
            self._drag_start_y=int(event.y)
            self._drag_start_top=top
            self._redraw_scrollbar()
        except TclError:
            pass

    def _on_vbar_drag(self,event:Any)->None:
        """Move scroll position smoothly while dragging thumb."""
        if not self._vbar_dragging or not self._can_scroll:
            return
        try:
            h=max(1,self._vbar.winfo_height())
            top,bot=self._canvas.yview()
            span=max(0.05,bot-top)
            dy=(int(event.y)-self._drag_start_y)/float(h)
            new_top=max(0.0,min(1.0-span,self._drag_start_top+dy))
            self._canvas.yview_moveto(new_top)
            self._redraw_scrollbar()
        except TclError:
            pass

    def _on_vbar_release(self,_event:Any=None)->None:
        self._vbar_dragging=False
        self._redraw_scrollbar()

    def _pointer_inside(self)->bool:
        """Return True when the pointer is within this scroll frame's bounds."""
        try:
            if not self.winfo_exists() or not self.winfo_ismapped():
                return False
            px,py=self.winfo_pointerx(),self.winfo_pointery()
            x0,y0=self.winfo_rootx(),self.winfo_rooty()
            return x0<=px<x0+self.winfo_width() and y0<=py<y0+self.winfo_height()
        except TclError:
            return False

    def _on_enter(self,_event:Any=None)->None:
        """Bind <MouseWheel> on toplevel while pointer hovers inside this container."""
        if self._disposed or self._wheel_bind_id is not None:
            return
        try:
            top=self.winfo_toplevel()
            self._wheel_toplevel=top
            self._wheel_bind_id=top.bind("<MouseWheel>",self._on_mousewheel,add="+")
        except TclError:
            pass

    def _on_leave(self,_event:Any=None)->None:
        """Unbind <MouseWheel> when pointer leaves this container."""
        if self._pointer_inside():
            return
        self._unbind_wheel()

    def _unbind_wheel(self)->None:
        """Detach active toplevel <MouseWheel> binding cleanly."""
        if self._wheel_bind_id is not None and self._wheel_toplevel is not None:
            try:
                self._wheel_toplevel.unbind("<MouseWheel>",self._wheel_bind_id)
            except TclError:
                pass
        self._wheel_bind_id=None
        self._wheel_toplevel=None

    def _nested_scroller_consumes(self,widget:Any,delta:int)->bool:
        """Return True if a nested scrollable descendant can scroll in delta's direction."""
        cur=widget
        while cur is not None and cur is not self:
            if isinstance(cur,CanvasScrollFrame) and cur is not self:
                if cur._can_scroll:
                    top,bot=cur._canvas.yview()
                    if (delta>0 and top>0.001) or (delta<0 and bot<0.999):
                        return True
            elif isinstance(cur,(Treeview,Text)):
                try:
                    top,bot=cur.yview()
                    if bot-top<0.999 and ((delta>0 and top>0.001) or (delta<0 and bot<0.999)):
                        return True
                except TclError:
                    pass
            try:
                cur=cur.master
            except TclError:
                break
        return False

    def _on_mousewheel(self,event:Any)->None:
        """Scroll 3 units per 120 delta, trackpad-friendly, respecting nested scrollers."""
        if self._disposed or not self._can_scroll or not self._pointer_inside():
            return
        delta=int(getattr(event,"delta",0))
        if delta==0:
            return
        w=getattr(event,"widget",None)
        if w is not None and self._nested_scroller_consumes(w,delta):
            return
        self._wheel_accum+=(-delta/120.0)*3.0
        steps=int(self._wheel_accum)
        if steps==0 and abs(self._wheel_accum)>=0.35:
            steps=-1 if delta>0 else 1
        self._wheel_accum-=steps
        if steps!=0:
            self._canvas.yview_scroll(steps,"units")
            self._redraw_scrollbar()

    def scroll_to_top(self)->None:
        """Reset scroll position to the top of the viewport."""
        if self._disposed:
            return
        try:
            self._canvas.yview_moveto(0.0)
            self._redraw_scrollbar()
        except TclError:
            pass

    def handle_key(self,keysym:str)->bool:
        """Handle Page Up/Down, Home, End, Up/Down keyboard scrolling."""
        if self._disposed or not self._can_scroll:
            return False
        try:
            if keysym=="Prior":
                self._canvas.yview_scroll(-1,"pages")
            elif keysym=="Next":
                self._canvas.yview_scroll(1,"pages")
            elif keysym=="Home":
                self._canvas.yview_moveto(0.0)
            elif keysym=="End":
                self._canvas.yview_moveto(1.0)
            elif keysym=="Up":
                self._canvas.yview_scroll(-3,"units")
            elif keysym=="Down":
                self._canvas.yview_scroll(3,"units")
            else:
                return False
            self._redraw_scrollbar()
            return True
        except TclError:
            return False

    def dispose(self)->None:
        """Cancel pending geometry sync, unbind wheel, and unregister theme listener."""
        if self._disposed:
            return
        self._disposed=True
        if self._sync_job is not None:
            try:
                self.after_cancel(self._sync_job)
            except TclError:
                pass
            self._sync_job=None
        self._unbind_wheel()
        unregister_theme_listener(self._on_theme_changed)
