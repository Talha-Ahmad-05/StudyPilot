"""Base page class and Aurora Study feature-page layout."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.theme import ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_SOFT,BG,FONTS,icon,icon_font,MUTED,RADIUS_MD,RAISED,TEXT
from typing import Any

class BasePage(CTkFrame):
    """Base container for every routed page inside the Aurora Study shell."""

    def __init__(self,master:Any,page_key:str)->None:
        """Create a base page bound to a route key."""
        super().__init__(master,fg_color=BG,corner_radius=0)
        self.page_key=page_key
        self.grid_columnconfigure(0,weight=1)

    def on_show(self)->None:
        """Hook invoked whenever the router displays this page."""

    def on_hide(self)->None:
        """Hook invoked whenever the router leaves this page."""

    def on_theme_change(self,mode:str)->None:
        """Hook invoked when appearance mode changes live."""
        _unused=mode

    def dispose(self)->None:
        """Optional cleanup hook called on shutdown."""

    def is_dirty(self)->bool:
        """Return True when the page has unsaved edits."""
        return False

    def discard(self)->None:
        """Discard unsaved edits before leaving the page."""

class FeatureInfoPage(BasePage):
    """Restyled Aurora Study page with banner CTA and 3 proposal-grounded info cards."""

    def __init__(
        self,
        master:Any,
        page_key:str,
        icon_name:str,
        title:str,
        badge_text:str,
        summary:str,
        cta_label:str,
        cta_command:Callable[[],None],
        info_cards:tuple[tuple[str,str,str],...],
        empty_note:str,
    )->None:
        """Create a clean Aurora Study feature page with real navigation CTA."""
        super().__init__(master,page_key=page_key)
        self.grid_rowconfigure(2,weight=1)

        banner=Card(self)
        banner.grid(row=0,column=0,sticky="ew",padx=24,pady=(20,14))
        banner.grid_columnconfigure(1,weight=1)

        ic_box=CTkFrame(banner,width=52,height=52,fg_color=ACCENT_SOFT,corner_radius=RADIUS_MD)
        ic_box.grid(row=0,column=0,padx=(20,16),pady=20,sticky="nw")
        ic_box.grid_propagate(False)
        ic_box.grid_columnconfigure(0,weight=1)
        ic_box.grid_rowconfigure(0,weight=1)
        CTkLabel(ic_box,text=icon(icon_name),font=icon_font(22),text_color=ACCENT).grid(row=0,column=0)

        text_col=CTkFrame(banner,fg_color="transparent")
        text_col.grid(row=0,column=1,sticky="ew",pady=18)
        text_col.grid_columnconfigure(0,weight=1)

        head_row=CTkFrame(text_col,fg_color="transparent")
        head_row.grid(row=0,column=0,sticky="w")
        CTkLabel(head_row,text=title,font=FONTS["h1"],text_color=TEXT).grid(row=0,column=0,sticky="w")
        CTkLabel(
            head_row,
            text=badge_text,
            font=FONTS["caption_bold"],
            text_color=ACCENT2_TEXT,
            fg_color=ACCENT2_SOFT,
            corner_radius=6,
            padx=9,
            pady=3,
        ).grid(row=0,column=1,padx=(12,0))

        CTkLabel(
            text_col,
            text=summary,
            font=FONTS["body"],
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=680,
        ).grid(row=1,column=0,sticky="w",pady=(6,0))

        self.cta_btn=HoverButton(
            banner,
            text=cta_label,
            command=cta_command,
            variant="accent",
            height=38,
            corner_radius=RADIUS_MD,
        )
        self.cta_btn.grid(row=0,column=2,padx=(16,22),pady=20,sticky="e")

        cards_grid=CTkFrame(self,fg_color="transparent")
        cards_grid.grid(row=1,column=0,sticky="ew",padx=24,pady=(0,14))
        col_count=max(1,len(info_cards))
        for col in range(col_count):
            cards_grid.grid_columnconfigure(col,weight=1,uniform="fcard")

        for col,(card_icon,card_title,card_body) in enumerate(info_cards):
            info_card=Card(cards_grid)
            info_card.grid(
                row=0,
                column=col,
                sticky="nsew",
                padx=(0 if col==0 else 7,0 if col==col_count-1 else 7),
            )
            info_card.grid_columnconfigure(0,weight=1)

            chip=CTkFrame(info_card,width=38,height=38,fg_color=RAISED,corner_radius=RADIUS_MD)
            chip.grid(row=0,column=0,sticky="w",padx=18,pady=(18,10))
            chip.grid_propagate(False)
            chip.grid_columnconfigure(0,weight=1)
            chip.grid_rowconfigure(0,weight=1)
            CTkLabel(chip,text=icon(card_icon),font=icon_font(17),text_color=ACCENT).grid(row=0,column=0)

            CTkLabel(
                info_card,
                text=card_title,
                font=FONTS["h2"],
                text_color=TEXT,
                anchor="w",
            ).grid(row=1,column=0,sticky="w",padx=18,pady=(0,6))

            CTkLabel(
                info_card,
                text=card_body,
                font=FONTS["small"],
                text_color=MUTED,
                anchor="w",
                justify="left",
                wraplength=280,
            ).grid(row=2,column=0,sticky="nw",padx=18,pady=(0,18))

        status_card=Card(self,fg_color=RAISED)
        status_card.grid(row=2,column=0,sticky="new",padx=24,pady=(0,20))
        status_card.grid_columnconfigure(1,weight=1)

        CTkLabel(
            status_card,
            text=icon("info"),
            font=icon_font(16),
            text_color=ACCENT,
        ).grid(row=0,column=0,padx=(18,10),pady=16)

        CTkLabel(
            status_card,
            text=empty_note,
            font=FONTS["small"],
            text_color=TEXT,
            anchor="w",
            justify="left",
            wraplength=760,
        ).grid(row=0,column=1,sticky="w",padx=(0,18),pady=16)
