"""Ctrl+K Command Palette overlay with cached native rows and fast filtering."""

from collections.abc import Callable
from customtkinter import CTkEntry,CTkFrame,CTkLabel,StringVar
from presentation.components.interaction import bind_click,resync_hover
from presentation.navigation import CommandEntry
from presentation.theme import ACCENT,ACCENT_SOFT,BG,BORDER,BORDER_STRONG,FONTS,icon,icon_font,MUTED,pick,PRESSED,RADIUS_LG,RADIUS_MD,RAISED,register_theme_listener,SURFACE,TEXT,unregister_theme_listener
from tkinter import Frame,Label,Misc,TclError,Toplevel
from typing import Any

class CommandPalette(Toplevel):
    """Centered floating command palette filtering pages and shell actions."""

    def __init__(
        self,
        parent:Misc,
        entries:tuple[CommandEntry,...],
        on_close:Callable[[],None]|None=None,
        start_hidden:bool=False,
    )->None:
        """Display or pre-warm command palette overlay centered over parent."""
        super().__init__(parent)
        if start_hidden:
            self.withdraw()
        self._parent=parent
        self._all_entries=list(entries)
        self._filtered:list[CommandEntry]=list(entries)
        self._selected_idx=0
        self._row_pool:list[tuple[CommandEntry,Frame,Label,Label,Label,Label|None]]=[]
        self._row_widgets:list[Frame]=[]
        self._empty_lbl:Label|None=None
        self._on_close=on_close
        self._closed=False

        self.overrideredirect(True)
        self.attributes("-topmost",True)
        self.transient(parent)  # type: ignore[arg-type]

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
        shell.grid_rowconfigure(2,weight=1)

        top_bar=CTkFrame(shell,fg_color=BG,corner_radius=RADIUS_MD,height=46)
        top_bar.grid(row=0,column=0,sticky="ew",padx=14,pady=(14,10))
        top_bar.grid_propagate(False)
        top_bar.grid_columnconfigure(1,weight=1)
        top_bar.grid_rowconfigure(0,weight=1)

        CTkLabel(top_bar,text=icon("search"),font=icon_font(15),text_color=ACCENT).grid(row=0,column=0,padx=(12,8))

        self._query_var=StringVar(value="")
        self.search_entry=CTkEntry(
            top_bar,
            textvariable=self._query_var,
            placeholder_text="Type a page or action...",
            fg_color="transparent",
            border_width=0,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            font=FONTS["body"],
        )
        self.search_entry.grid(row=0,column=1,sticky="ew",padx=(0,8))

        CTkLabel(
            top_bar,
            text="Esc",
            font=FONTS["mono_small"],
            text_color=MUTED,
            fg_color=RAISED,
            corner_radius=6,
            padx=8,
            pady=2,
        ).grid(row=0,column=2,padx=(0,10))

        CTkFrame(shell,height=1,fg_color=BORDER,corner_radius=0).grid(row=1,column=0,sticky="ew",padx=14)

        self._results=Frame(shell,bg=pick(SURFACE),bd=0,highlightthickness=0)
        self._results.grid(row=2,column=0,sticky="nsew",padx=14,pady=8)
        self._results.grid_columnconfigure(0,weight=1)

        footer=CTkFrame(shell,fg_color="transparent",height=28)
        footer.grid(row=3,column=0,sticky="ew",padx=16,pady=(0,10))
        CTkLabel(
            footer,
            text="↑ / ↓ Select   •   Enter Run   •   Esc Close",
            font=FONTS["caption"],
            text_color=MUTED,
        ).pack(side="left")

        self._query_var.trace_add("write",lambda *_a:self._apply_filter())
        self.bind("<Escape>",lambda _e:self.close())
        self.bind("<Up>",lambda _e:self._move(-1))
        self.bind("<Down>",lambda _e:self._move(1))
        self.bind("<Return>",lambda _e:self.execute_selected())
        self.bind("<KP_Enter>",lambda _e:self.execute_selected())
        self.search_entry.bind("<Escape>",lambda _e:self.close())
        self.search_entry.bind("<Up>",lambda _e:self._move(-1))
        self.search_entry.bind("<Down>",lambda _e:self._move(1))
        self.search_entry.bind("<Return>",lambda _e:self.execute_selected())

        self._theme_cb=self._on_theme_changed
        register_theme_listener(self._theme_cb)
        self._build_row_pool()
        self._render_rows()
        if start_hidden:
            self._closed=True
        else:
            self.show()

    def _on_theme_changed(self,_mode:str)->None:
        """Repaint native palette rows on appearance mode switch."""
        try:
            if self.winfo_exists():
                self._results.configure(bg=pick(SURFACE))
                if self._empty_lbl is not None:
                    self._empty_lbl.configure(bg=pick(SURFACE),fg=pick(MUTED))
                self._highlight_rows()
        except TclError:
            pass

    def show(self)->None:
        """Center palette over parent, reset query, and focus search input."""
        self._closed=False
        width=560
        height=440
        px=self._parent.winfo_rootx()
        py=self._parent.winfo_rooty()
        pw=max(self._parent.winfo_width(),width)
        ph=max(self._parent.winfo_height(),height)
        x=px+(pw-width)//2
        y=py+max(64,int((ph-height)*0.20))
        self.geometry(f"{width}x{height}+{max(0,x)}+{max(0,y)}")
        if self._query_var.get():
            self._query_var.set("")
        else:
            self._apply_filter()
        try:
            self._results.configure(bg=pick(SURFACE))
            if self._empty_lbl is not None:
                self._empty_lbl.configure(bg=pick(SURFACE),fg=pick(MUTED))
            self.deiconify()
            self.lift()
            self.focus_force()
            self.search_entry.focus_set()
        except TclError:
            pass

    @property
    def filtered_entries(self)->list[CommandEntry]:
        """Return currently visible filtered command entries."""
        return list(self._filtered)

    @property
    def selected_index(self)->int:
        """Return currently highlighted row index."""
        return self._selected_idx

    def set_query(self,text:str)->None:
        """Programmatically update palette search query."""
        self._query_var.set(text)
        self._apply_filter()

    def _apply_filter(self)->None:
        """Filter command entries by query text across label, category, and description."""
        query=self._query_var.get().strip().lower()
        if not query:
            self._filtered=list(self._all_entries)
        else:
            self._filtered=[
                entry for entry in self._all_entries
                if query in entry.label.lower()
                or query in entry.description.lower()
                or query in entry.category.lower()
                or query in entry.key.lower()
            ]
        self._selected_idx=0
        self._render_rows()

    def _build_row_pool(self)->None:
        """Pre-build lightweight native rows once for sub-15ms open and filter."""
        surf=pick(SURFACE)
        self._empty_lbl=Label(
            self._results,
            text="No matching pages or actions.",
            font=FONTS["small"],
            fg=pick(MUTED),
            bg=surf,
            pady=24,
        )
        for entry in self._all_entries:
            row=Frame(
                self._results,
                height=38,
                bg=surf,
                bd=0,
                highlightthickness=1,
                highlightbackground=surf,
                highlightcolor=surf,
            )
            row.grid_propagate(False)
            row.grid_columnconfigure(1,weight=1)
            row.grid_rowconfigure(0,weight=1)

            ic=Label(row,text=icon(entry.icon_name),font=icon_font(14),fg=pick(MUTED),bg=surf,width=3)
            ic.grid(row=0,column=0,padx=(6,6))

            tw=Frame(row,bg=surf,bd=0,highlightthickness=0)
            tw.grid(row=0,column=1,sticky="ew")
            lbl=Label(tw,text=entry.label,font=FONTS["small_bold"],fg=pick(TEXT),bg=surf,anchor="w")
            lbl.pack(side="left")
            desc=Label(tw,text=f"  {entry.description}",font=FONTS["caption"],fg=pick(MUTED),bg=surf,anchor="w")
            desc.pack(side="left")

            sc:Label|None=None
            if entry.shortcut:
                sc=Label(
                    row,
                    text=f" {entry.shortcut} ",
                    font=FONTS["mono_small"],
                    fg=pick(MUTED),
                    bg=pick(RAISED),
                    padx=5,
                    pady=1,
                )
                sc.grid(row=0,column=2,padx=(6,8))

            def _make_hover(r_ref:Frame)->Callable[[bool],None]:
                def _on_h(hovered:bool)->None:
                    if r_ref in self._row_widgets and hovered:
                        self._selected_idx=self._row_widgets.index(r_ref)
                        self._highlight_rows()
                return _on_h

            def _make_press(r_ref:Frame)->Callable[[bool],None]:
                def _on_p(pressed:bool)->None:
                    if r_ref in self._row_widgets:
                        bg=pick(PRESSED) if pressed else pick(ACCENT_SOFT)
                        self._paint_row(r_ref,bg,pick(ACCENT),pick(ACCENT))
                return _on_p

            bind_click(
                row,
                command=lambda e=entry:self.execute_entry(e),
                on_hover=_make_hover(row),
                on_press=_make_press(row),
                cursor="hand2",
                tooltip_text=entry.description,
            )
            self._row_pool.append((entry,row,ic,lbl,desc,sc))

    def _paint_row(self,target_row:Frame,bg:str,border:str,icon_fg:str)->None:
        """Apply background, border, and foreground colors across one native row."""
        for _entry,row,ic,lbl,desc,sc in self._row_pool:
            if row is not target_row:
                continue
            row.configure(bg=bg,highlightbackground=border,highlightcolor=border)
            ic.configure(bg=bg,fg=icon_fg)
            lbl.master.configure(bg=bg)  # type: ignore[union-attr]
            lbl.configure(bg=bg,fg=pick(TEXT))
            desc.configure(bg=bg,fg=pick(MUTED))
            if sc is not None:
                sc.configure(bg=pick(RAISED),fg=pick(MUTED))
            break

    def _render_rows(self)->None:
        """Show matching cached rows via grid/grid_remove."""
        visible_set={id(e) for e in self._filtered}
        self._row_widgets.clear()
        if self._empty_lbl is not None:
            self._empty_lbl.grid_remove()

        vis_idx=0
        for entry,row,_ic,_lbl,_desc,_sc in self._row_pool:
            if id(entry) in visible_set and vis_idx<9:
                row.grid(row=vis_idx,column=0,sticky="ew",pady=1)
                self._row_widgets.append(row)
                vis_idx+=1
            else:
                row.grid_remove()

        if not self._row_widgets and self._empty_lbl is not None:
            self._empty_lbl.grid(row=0,column=0,sticky="ew")
        self._highlight_rows()

    def _highlight_rows(self)->None:
        """Apply selected state highlight exclusively to _selected_idx."""
        active_ids={id(w) for w in self._row_widgets}
        selected_row=self._row_widgets[self._selected_idx] if 0<=self._selected_idx<len(self._row_widgets) else None
        surf=pick(SURFACE)
        sel_bg=pick(ACCENT_SOFT)
        sel_bd=pick(ACCENT)
        mut=pick(MUTED)
        for _entry,row,_ic,_lbl,_desc,_sc in self._row_pool:
            if id(row) not in active_ids:
                continue
            try:
                if not row.winfo_exists():
                    continue
                if row is selected_row:
                    self._paint_row(row,sel_bg,sel_bd,sel_bd)
                else:
                    self._paint_row(row,surf,surf,mut)
            except TclError:
                pass

    def _move(self,delta:int)->str:
        """Move keyboard selection up or down."""
        if not self._filtered or not self._row_widgets:
            return "break"
        self._selected_idx=(self._selected_idx+delta)%len(self._row_widgets)
        self._highlight_rows()
        return "break"

    def execute_entry(self,entry:CommandEntry)->None:
        """Close palette and invoke selected command action."""
        if self._closed:
            return
        self.close()
        entry.action()

    def execute_selected(self)->str:
        """Run currently highlighted command entry."""
        if 0<=self._selected_idx<len(self._filtered):
            self.execute_entry(self._filtered[self._selected_idx])
        return "break"

    def close(self,destroy:bool=False)->None:
        """Hide cached command palette (or destroy on shutdown)."""
        if self._closed and not destroy:
            return
        self._closed=True
        if destroy:
            unregister_theme_listener(self._theme_cb)
        try:
            self.grab_release()
        except TclError:
            pass
        cb=self._on_close
        try:
            if destroy:
                if self.winfo_exists():
                    self.destroy()
            elif self.winfo_exists():
                self.withdraw()
        except TclError:
            pass
        resync_hover(self._parent)
        if cb is not None and not destroy:
            cb()
