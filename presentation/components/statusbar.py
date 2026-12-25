"""Slim 28 px status bar showing active user, database health, and version."""

from config import APP_VERSION
from customtkinter import CTkFrame,CTkLabel
from presentation.theme import BORDER,DANGER,FONTS,MUTED,pick,register_theme_listener,STATUSBAR_BG,STATUSBAR_HEIGHT,SUCCESS,TEXT,unregister_theme_listener
from tkinter import Frame,TclError
from typing import Any

class StatusBar(CTkFrame):
    """Footer strip displaying user, local SQLite health, and app version."""

    def __init__(self,master:Any,user_name:str="Guest",db_status:str="DB Ready",db_ok:bool=True)->None:
        """Create the 28 px status bar."""
        super().__init__(master,height=STATUSBAR_HEIGHT,fg_color=STATUSBAR_BG,corner_radius=0)
        self.grid_propagate(False)
        self.grid_columnconfigure(2,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._top_line=Frame(self,height=1,bg=pick(BORDER),bd=0,highlightthickness=0)
        self._top_line.place(relx=0.0,rely=0.0,relwidth=1.0,anchor="nw")
        register_theme_listener(self._on_theme_changed)
        self.bind("<Destroy>",lambda _e:unregister_theme_listener(self._on_theme_changed),add="+")

        self._user_lbl=CTkLabel(self,text=f"User: {user_name}",font=FONTS["caption"],text_color=TEXT)
        self._user_lbl.grid(row=0,column=0,padx=(16,14))

        db_wrap=CTkFrame(self,fg_color="transparent")
        db_wrap.grid(row=0,column=1)
        self._db_dot=CTkLabel(db_wrap,text="●",font=FONTS["caption"],text_color=SUCCESS if db_ok else DANGER)
        self._db_dot.grid(row=0,column=0,padx=(0,5))
        self._db_lbl=CTkLabel(db_wrap,text=db_status,font=FONTS["caption"],text_color=MUTED)
        self._db_lbl.grid(row=0,column=1)

        self._ver_lbl=CTkLabel(self,text=f"v{APP_VERSION}",font=FONTS["mono_small"],text_color=MUTED)
        self._ver_lbl.grid(row=0,column=3,padx=(12,8),sticky="e")

        self._clock_lbl=CTkLabel(self,text="",font=FONTS["mono_small"],text_color=MUTED)
        self._clock_lbl.grid(row=0,column=4,padx=(8,16),sticky="e")

    def set_user(self,user_name:str)->None:
        """Update displayed profile name."""
        self._user_lbl.configure(text=f"User: {user_name}")

    def set_db_status(self,text:str,ok:bool=True)->None:
        """Update database status dot and label."""
        self._db_dot.configure(text_color=SUCCESS if ok else DANGER)
        self._db_lbl.configure(text=text)

    def set_clock_text(self,text:str)->None:
        """Update right-side status bar date and time label."""
        self._clock_lbl.configure(text=text)

    def _on_theme_changed(self,mode:str)->None:
        """Update native 1px top border color on theme change."""
        try:
            if self._top_line.winfo_exists():
                self._top_line.configure(bg=pick(BORDER,mode))
        except TclError:
            pass
