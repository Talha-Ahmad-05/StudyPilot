"""Borderless Aurora Study splash screen with cached gradient and shared Ticker."""

from collections.abc import Callable
from config import APP_NAME,APP_VERSION,ASSETS_DIR,ICON_PATH
from customtkinter import CTkFrame,CTkToplevel
from PIL import Image,ImageDraw,ImageFilter,ImageTk
from presentation.animations import AfterScheduler,Ticker
from presentation.theme import _make_gradient_pil,ACCENT,ACCENT2,BORDER_STRONG,MUTED,pick,RADIUS_LG,resolve_mode,SURFACE,TEXT
from tkinter import Canvas,Misc,TclError
from typing import Any

class SplashScreen(CTkToplevel):
    """Borderless centered Aurora Study splash (~1.5 s) driven by shared Ticker."""

    def __init__(
        self,
        master:Misc,
        scheduler:AfterScheduler,
        ticker:Ticker,
        on_done:Callable[[],None],
        duration_ms:int=1500,
    )->None:
        """Display splash screen in active mode and invoke on_done after duration_ms."""
        super().__init__(master)
        self.withdraw()
        self._scheduler=scheduler
        self._ticker=ticker
        self._on_done=on_done
        self._closed=False
        self._anim_handle:int|None=None
        self._bg_cache:dict[tuple[int,int,str],Any]={}
        self._bg_photo:Any=None
        self._progress=0.05
        self._canvas_size=(0,0)
        self._bar_fill_id:int|None=None
        self._bar_coords=(0,0,0,0)

        self.overrideredirect(True)
        self.attributes("-topmost",True)
        self.configure(fg_color=SURFACE)

        width=460
        height=296
        sw=self.winfo_screenwidth()
        sh=self.winfo_screenheight()
        x=(sw-width)//2
        y=(sh-height)//2
        self.geometry(f"{width}x{height}+{max(0,x)}+{max(0,y)}")

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(0,weight=1)

        shell=CTkFrame(
            self,
            fg_color=SURFACE,
            border_color=BORDER_STRONG,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        shell.grid(row=0,column=0,sticky="nsew")
        shell.grid_columnconfigure(0,weight=1)
        shell.grid_rowconfigure(0,weight=1)

        self._canvas=Canvas(shell,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._canvas.grid(row=0,column=0,sticky="nsew",padx=2,pady=2)
        self._canvas.bind("<Configure>",self._on_canvas_configure,add="+")
        self._canvas_size=(width-4,height-4)
        self._redraw(width-4,height-4)
        self.deiconify()
        self.lift()

        if duration_ms<=0:
            self._set_progress(1.0)
            self._scheduler.schedule(10,self._finish)
            return

        self._anim_handle=self._ticker.start(
            0.05,
            1.0,
            max(120,duration_ms-80),
            on_step=self._set_progress,
            on_done=lambda:self._scheduler.schedule(60,self._finish),
        )

    def _on_canvas_configure(self,event:Any)->None:
        """Re-render splash canvas only when size changes by at least 4 px."""
        w=int(getattr(event,"width",0))
        h=int(getattr(event,"height",0))
        if w>40 and h>40 and (abs(w-self._canvas_size[0])>=4 or abs(h-self._canvas_size[1])>=4):
            self._canvas_size=(w,h)
            self._redraw(w,h)

    def _get_backdrop(self,w:int,h:int,mode:str)->Any:
        """Return cached gradient+logo ImageTk.PhotoImage keyed by (w,h,mode)."""
        key=(w,h,mode)
        cached=self._bg_cache.get(key)
        if cached is not None:
            return cached

        is_light=mode=="Light"
        grad_pair=("#F7F5FF","#E5DFFF") if is_light else ("#161136","#291C64")
        bg_pil=_make_gradient_pil(w,h,grad_pair[0],grad_pair[1],radius=max(10,int(w*0.032)),glow_alpha=24)

        cx=w//2
        cy=int(h*0.30)
        logo_px=max(64,int(h*0.28))

        halo=Image.new("RGBA",(w,h),(0,0,0,0))
        hd=ImageDraw.Draw(halo,"RGBA")
        r_outer=int(logo_px*0.92)
        r_inner=int(logo_px*0.62)
        halo_col=(124,92,255,68) if is_light else (34,211,238,74)
        hd.ellipse((cx-r_outer,cy-r_outer,cx+r_outer,cy+r_outer),fill=halo_col)
        hd.ellipse((cx-r_inner,cy-r_inner,cx+r_inner,cy+r_inner),fill=(124,92,255,88))
        halo=halo.filter(ImageFilter.GaussianBlur(radius=max(12,logo_px//4)))
        composed=Image.alpha_composite(bg_pil,halo)

        logo_src=ASSETS_DIR/"images"/"logo.jpg"
        if not logo_src.is_file():
            logo_src=ICON_PATH
        if logo_src.is_file():
            with Image.open(logo_src) as raw_logo:
                logo_img=raw_logo.convert("RGBA").resize((logo_px,logo_px),Image.Resampling.LANCZOS)
            composed.alpha_composite(logo_img,(cx-logo_px//2,cy-logo_px//2))

        photo=ImageTk.PhotoImage(composed)
        self._bg_cache[key]=photo
        return photo

    def _redraw(self,w:int,h:int)->None:
        """Draw cached splash backdrop and create lightweight bar items."""
        try:
            if self._closed or not self._canvas.winfo_exists():
                return
            mode=resolve_mode()
            is_light=mode=="Light"
            self._bg_photo=self._get_backdrop(w,h,mode)
            cv=self._canvas
            cv.configure(bg=pick(SURFACE))
            cv.delete("all")
            cv.create_image(0,0,image=self._bg_photo,anchor="nw")

            cx=w//2
            cv.create_text(cx,int(h*0.54),text=APP_NAME,fill=pick(TEXT),font=("Segoe UI",22,"bold"))
            cv.create_text(
                cx,
                int(h*0.65),
                text="Adaptive Exam-Preparation Planner",
                fill=pick(ACCENT),
                font=("Segoe UI Semibold",11,"normal"),
            )

            bar_w=int(w*0.62)
            bar_h=max(4,int(h*0.018))
            bx1=cx-bar_w//2
            bx2=cx+bar_w//2
            by1=int(h*0.79)
            by2=by1+bar_h
            self._bar_coords=(bx1,by1,bx2,by2)
            track_col="#D8D2F2" if is_light else "#2B2454"
            fill_col=ACCENT[0] if is_light else ACCENT2[1]
            cv.create_rectangle(bx1,by1,bx2,by2,fill=track_col,outline="")
            fill_x2=bx1+max(bar_h,int(bar_w*self._progress))
            self._bar_fill_id=cv.create_rectangle(bx1,by1,fill_x2,by2,fill=fill_col,outline="")

            cv.create_text(
                cx,
                int(h*0.88),
                text=f"Initializing workspace  •  v{APP_VERSION}",
                fill=pick(MUTED),
                font=("Segoe UI",9,"normal"),
            )
        except TclError:
            pass

    def _set_progress(self,value:float)->None:
        """Update progress rectangle coordinates with zero image rebuilding."""
        self._progress=max(0.0,min(1.0,value))
        try:
            if not self._closed and self._bar_fill_id is not None and self._canvas.winfo_exists():
                bx1,by1,bx2,by2=self._bar_coords
                bar_w=max(1,bx2-bx1)
                fill_x2=bx1+max(4,int(bar_w*self._progress))
                self._canvas.coords(self._bar_fill_id,bx1,by1,fill_x2,by2)
        except TclError:
            pass

    def _finish(self)->None:
        """Close splash and reveal main window."""
        if self._closed:
            return
        self._closed=True
        if self._anim_handle is not None:
            self._ticker.cancel(self._anim_handle)
            self._anim_handle=None
        self._bg_photo=None
        self._bg_cache.clear()
        cb=self._on_done
        try:
            if self.winfo_exists():
                self.destroy()
        except TclError:
            pass
        cb()

    def force_close(self)->None:
        """Destroy splash immediately without firing on_done."""
        self._closed=True
        if self._anim_handle is not None:
            self._ticker.cancel(self._anim_handle)
            self._anim_handle=None
        self._bg_photo=None
        self._bg_cache.clear()
        try:
            if self.winfo_exists():
                self.destroy()
        except TclError:
            pass
