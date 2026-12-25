"""In-window popover menu anchored below header chips with click-outside dismiss."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.components.button import HoverButton
from presentation.components.interaction import resync_hover
from presentation.theme import ACCENT,ACCENT_SOFT,BORDER,BORDER_STRONG,DANGER,FONTS,icon,icon_font,MUTED,RADIUS_LG,RADIUS_MD,RAISED,SURFACE,TEXT
from tkinter import Misc,TclError
from typing import Any

class PopoverMenu(CTkFrame):
    """Floating in-window dropdown menu with optional header and HoverButton items."""

    def __init__(
        self,
        root:Misc,
        anchor:Misc,
        items:list[tuple[str,str,Callable[[],None],bool]],
        header_title:str|None=None,
        header_subtitle:str|None=None,
        width:int=236,
        on_close:Callable[[],None]|None=None,
    )->None:
        """Create and place popover menu below anchor widget."""
        super().__init__(
            root,
            width=width,
            fg_color=SURFACE,
            border_color=BORDER_STRONG,
            border_width=1,
            corner_radius=RADIUS_LG,
        )
        self.app=root
        self._on_close=on_close
        self._closed=False
        self.item_buttons:list[HoverButton]=[]

        self.grid_columnconfigure(0,weight=1)
        row_idx=0
        if header_title:
            head=CTkFrame(self,fg_color=RAISED,corner_radius=RADIUS_MD)
            head.grid(row=row_idx,column=0,sticky="ew",padx=8,pady=(8,4))
            head.grid_columnconfigure(0,weight=1)
            CTkLabel(head,text=header_title,font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(
                row=0,column=0,sticky="w",padx=10,pady=(7,0)
            )
            if header_subtitle:
                CTkLabel(head,text=header_subtitle,font=FONTS["caption"],text_color=MUTED,anchor="w").grid(
                    row=1,column=0,sticky="w",padx=10,pady=(0,7)
                )
            row_idx+=1
            CTkFrame(self,height=1,fg_color=BORDER,corner_radius=0).grid(
                row=row_idx,column=0,sticky="ew",padx=10,pady=(2,4)
            )
            row_idx+=1

        for idx,(label,glyph_name,cmd,is_danger) in enumerate(items):
            def _run(c:Callable[[],None]=cmd)->None:
                self.close()
                c()

            btn=HoverButton(
                self,
                text=f"{icon(glyph_name)}   {label}" if glyph_name else label,
                command=_run,
                variant="danger_ghost" if is_danger else "ghost",
                height=34,
                anchor="w",
                corner_radius=RADIUS_MD,
                font=FONTS["small_bold"],
            )
            pad_top=8 if (idx==0 and row_idx==0) else 2
            pad_bot=8 if idx==len(items)-1 else 2
            btn.grid(row=row_idx,column=0,sticky="ew",padx=8,pady=(pad_top,pad_bot))
            self.item_buttons.append(btn)
            row_idx+=1

        try:
            rx=anchor.winfo_rootx()-root.winfo_rootx()
            ry=anchor.winfo_rooty()-root.winfo_rooty()
            aw=max(1,anchor.winfo_width())
            ah=max(1,anchor.winfo_height())
            rw=max(width+16,root.winfo_width())
            px=max(12,min(rx+aw-width,rw-width-12))
            py=ry+ah+6
            self.place(x=px,y=py)
            self.lift()
        except TclError:
            pass

        self._outside_bind_id=self.app.bind("<ButtonPress-1>",self._on_root_click,add="+")
        resync_hover(self.app)

    def _on_root_click(self,event:Any)->None:
        """Close popover when clicking outside its bounds."""
        if self._closed:
            return
        try:
            x0=self.winfo_rootx()
            y0=self.winfo_rooty()
            inside=x0<=event.x_root<x0+self.winfo_width() and y0<=event.y_root<y0+self.winfo_height()
            if not inside:
                self.close()
        except TclError:
            self.close()

    def close(self)->None:
        """Unbind outside click listener and destroy popover."""
        if self._closed:
            return
        self._closed=True
        try:
            if getattr(self,"_outside_bind_id",None):
                self.app.unbind("<ButtonPress-1>",self._outside_bind_id)
        except TclError:
            pass
        try:
            if self.winfo_exists():
                self.destroy()
        except TclError:
            pass
        resync_hover(self.app)
        if self._on_close is not None:
            self._on_close()
