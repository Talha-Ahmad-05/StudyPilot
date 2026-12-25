"""Fixed 88 px left Icon Rail with vertical tiles, glowing active bar, and tooltips."""

from collections.abc import Callable
from config import ASSETS_DIR,ICON_PATH
from customtkinter import CTkFrame,CTkImage,CTkLabel
from PIL import Image
from presentation.components.interaction import bind_click,Tooltip
from presentation.navigation import NAV_ITEMS
from presentation.theme import ACCENT_GLOW,BORDER,DANGER,DANGER_SOFT,FONTS,icon,icon_font,MUTED,RADIUS_MD,RAIL_ACTIVE,RAIL_ACTIVE_ICON,RAIL_ACTIVE_TEXT,RAIL_BG,RAIL_HOVER,RAIL_PRESSED,RAIL_WIDTH,TEXT
from tkinter import TclError
from typing import Any

class RailTile(CTkFrame):
    """Single clickable icon-above-caption rail tile with active glow bar."""

    def __init__(
        self,
        master:Any,
        key:str,
        icon_name:str,
        caption:str,
        tooltip_text:str,
        command:Callable[[],None],
        is_danger:bool=False,
    )->None:
        """Create a compact icon rail tile."""
        super().__init__(master,width=72,height=50,fg_color="transparent",corner_radius=RADIUS_MD)
        self.grid_propagate(False)
        self.key=key
        self._command=command
        self._is_danger=is_danger
        self._active=False
        self._hovered=False
        self._pressed=False
        self._anim_handle:int|None=None
        self._last_visual:tuple[Any,...]|None=None

        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._pill=CTkFrame(self,fg_color="transparent",corner_radius=RADIUS_MD)
        self._pill.grid(row=0,column=0,sticky="nsew",padx=(4,0))
        self._pill.grid_columnconfigure(0,weight=1)
        self._pill.grid_rowconfigure(0,weight=1)
        self._pill.grid_rowconfigure(1,weight=1)

        self._icon_lbl=CTkLabel(
            self._pill,
            text=icon(icon_name),
            font=icon_font(18),
            text_color=DANGER if is_danger else MUTED,
            height=22,
        )
        self._icon_lbl.grid(row=0,column=0,pady=(5,0),sticky="s")

        self._cap_lbl=CTkLabel(
            self._pill,
            text=caption,
            font=FONTS["caption"],
            text_color=DANGER if is_danger else MUTED,
            height=14,
        )
        self._cap_lbl.grid(row=1,column=0,pady=(0,5),sticky="n")

        self._glow_bar=CTkFrame(self,width=4,height=28,fg_color=ACCENT_GLOW,corner_radius=2)

        bind_click(
            self,
            command=self._command,
            on_hover=self._set_hovered,
            on_press=self._set_pressed,
            cursor="hand2",
        )
        self._tooltip=Tooltip(self,tooltip_text,delay_ms=320,side="right")
        self._refresh()

    @property
    def active(self)->bool:
        """Return whether this tile is currently selected."""
        return self._active

    @property
    def hovered(self)->bool:
        """Return whether pointer is hovering this tile."""
        return self._hovered

    @property
    def pressed(self)->bool:
        """Return whether this tile is currently pressed."""
        return self._pressed

    @property
    def indicator_visible(self)->bool:
        """Return True when the glowing left indicator bar is mapped inside this tile."""
        try:
            return bool(self._glow_bar.winfo_ismapped())
        except TclError:
            return False

    def set_active(self,value:bool)->None:
        """Toggle selected pill fill and glowing left indicator bar."""
        if self._active==value:
            return
        self._active=value
        self._refresh()

    def invoke(self)->None:
        """Programmatically activate this rail tile."""
        self._command()

    def _set_hovered(self,value:bool)->None:
        """Update hover visual flag."""
        self._hovered=value
        self._refresh()

    def _set_pressed(self,value:bool)->None:
        """Update pressed visual flag."""
        self._pressed=value
        self._refresh()

    def _refresh(self)->None:
        """Synchronize pill, glyph, caption, and glow bar with current state."""
        try:
            if not self.winfo_exists():
                return
            if self._active:
                bg=RAIL_PRESSED if self._pressed else RAIL_ACTIVE
                ic=RAIL_ACTIVE_ICON
                tc=RAIL_ACTIVE_TEXT
            elif self._pressed:
                bg=DANGER_SOFT if self._is_danger else RAIL_PRESSED
                ic=DANGER if self._is_danger else TEXT
                tc=DANGER if self._is_danger else TEXT
            elif self._hovered:
                bg=DANGER_SOFT if self._is_danger else RAIL_HOVER
                ic=DANGER if self._is_danger else TEXT
                tc=DANGER if self._is_danger else TEXT
            else:
                bg="transparent"
                ic=DANGER if self._is_danger else MUTED
                tc=DANGER if self._is_danger else MUTED
            state=(self._active,bg,ic,tc)
            if state==self._last_visual:
                return
            self._last_visual=state
            if self._active:
                self._glow_bar.place(x=0,rely=0.5,anchor="w")
            else:
                self._glow_bar.place_forget()
            self._pill.configure(fg_color=bg)
            self._icon_lbl.configure(text_color=ic)
            self._cap_lbl.configure(text_color=tc)
        except TclError:
            pass

class IconRail(CTkFrame):
    """Fixed 88 px left navigation rail hosting logo, pages, and utility tiles."""

    def __init__(
        self,
        master:Any,
        on_navigate:Callable[[str],None],
        on_shortcuts:Callable[[],None],
        on_settings:Callable[[],None],
        on_exit:Callable[[],None],
        on_sign_out:Callable[[],None]|None=None,
    )->None:
        """Create the Aurora Study left Icon Rail."""
        super().__init__(master,width=RAIL_WIDTH,fg_color=RAIL_BG,corner_radius=0)
        self.grid_propagate(False)
        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(2,weight=1)

        self._on_navigate=on_navigate
        self._tiles:dict[str,RailTile]={}
        self._active_key="home"
        self._logo_img:CTkImage|None=None

        logo_wrap=CTkFrame(self,fg_color="transparent",cursor="hand2")
        logo_wrap.grid(row=0,column=0,pady=(14,10))
        logo_lbl=CTkLabel(logo_wrap,text="",width=40,height=40)
        logo_src=ASSETS_DIR/"images"/"logo.jpg"
        if not logo_src.is_file():
            logo_src=ICON_PATH
        if logo_src.is_file():
            with Image.open(logo_src) as raw_logo:
                pil_logo=raw_logo.convert("RGBA")
            self._logo_img=CTkImage(light_image=pil_logo,dark_image=pil_logo,size=(38,38))
            logo_lbl.configure(image=self._logo_img)
        logo_lbl.pack()
        bind_click(logo_wrap,command=lambda:self._on_navigate("home"),cursor="hand2")
        Tooltip(logo_wrap,"StudyPilot Home  (Ctrl+1)",delay_ms=320,side="right")

        top_div=CTkFrame(self,width=48,height=1,fg_color=BORDER,corner_radius=0)
        top_div.grid(row=1,column=0,pady=(0,8))

        nav_stack=CTkFrame(self,fg_color="transparent")
        nav_stack.grid(row=2,column=0,sticky="n",pady=2)
        nav_stack.grid_columnconfigure(0,weight=1)

        for idx,item in enumerate(NAV_ITEMS):
            tile=RailTile(
                nav_stack,
                key=item.key,
                icon_name=item.icon_name,
                caption=item.rail_label,
                tooltip_text=f"{item.label}  ({item.shortcut})",
                command=lambda k=item.key:self._on_navigate(k),
            )
            tile.grid(row=idx,column=0,pady=2,padx=6)
            self._tiles[item.key]=tile

        bot_div=CTkFrame(self,width=48,height=1,fg_color=BORDER,corner_radius=0)
        bot_div.grid(row=3,column=0,pady=(6,6))

        util_stack=CTkFrame(self,fg_color="transparent")
        util_stack.grid(row=4,column=0,sticky="s",pady=(0,12))
        util_stack.grid_columnconfigure(0,weight=1)

        self.shortcuts_tile=RailTile(
            util_stack,
            key="shortcuts",
            icon_name="shortcuts",
            caption="Keys",
            tooltip_text="Keyboard Shortcuts  (F1)",
            command=on_shortcuts,
        )
        self.shortcuts_tile.grid(row=0,column=0,pady=2,padx=6)

        self.settings_tile=RailTile(
            util_stack,
            key="settings",
            icon_name="settings",
            caption="Settings",
            tooltip_text="Settings & Theme  (Ctrl+,)",
            command=on_settings,
        )
        self.settings_tile.grid(row=1,column=0,pady=2,padx=6)

        self.sign_out_tile=RailTile(
            util_stack,
            key="sign_out",
            icon_name="logout",
            caption="Sign Out",
            tooltip_text="Sign Out  (Ctrl+Shift+L)",
            command=on_sign_out if on_sign_out is not None else (lambda:None),
            is_danger=True,
        )
        self.sign_out_tile.grid(row=2,column=0,pady=2,padx=6)

        self.exit_tile=RailTile(
            util_stack,
            key="exit",
            icon_name="exit",
            caption="Exit",
            tooltip_text="Exit StudyPilot  (Ctrl+Q)",
            command=on_exit,
            is_danger=True,
        )
        self.exit_tile.grid(row=3,column=0,pady=2,padx=6)

        right_edge=CTkFrame(self,width=1,fg_color=BORDER,corner_radius=0)
        right_edge.place(relx=1.0,rely=0.0,relheight=1.0,anchor="ne")

        self.set_active("home")

    @property
    def active_key(self)->str:
        """Return currently highlighted page key."""
        return self._active_key

    @property
    def tiles(self)->dict[str,RailTile]:
        """Return mapping of page navigation rail tiles."""
        return self._tiles

    def set_active(self,key:str)->None:
        """Highlight exclusively the tile matching the active route."""
        self._active_key=key
        for tile_key,tile in self._tiles.items():
            tile.set_active(tile_key==key)

    def get_active_count(self)->int:
        """Return number of page tiles currently marked active."""
        return sum(1 for tile in self._tiles.values() if tile.active)
