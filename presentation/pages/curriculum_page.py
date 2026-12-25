"""Curriculum management page with course cards, themed Treeview, DAG view, and sheets."""

from collections.abc import Callable
from customtkinter import CTkFrame,CTkLabel,CTkOptionMenu,StringVar
from datetime import date,timedelta
from presentation.animations import AfterScheduler,AppState
from presentation.clock import format_date
from presentation.components.button import HoverButton
from presentation.components.card import Card
from presentation.components.dialog import ConfirmSheet,OverlaySheet,SheetManager
from presentation.components.interaction import bind_click,resync_hover
from presentation.pages.base_page import BasePage
from presentation.session import Session
from presentation.theme import ACCENT,ACCENT2_SOFT,ACCENT2_TEXT,ACCENT_BTN,ACCENT_SOFT,BG,BORDER,BORDER_STRONG,DANGER,DANGER_SOFT,FONTS,HOVER,icon,icon_font,MUTED,pick,PRESSED,RADIUS_LG,RADIUS_MD,RADIUS_PILL,RADIUS_SM,RAISED,register_theme_listener,resolve_mode,SURFACE,TEXT,unregister_theme_listener
from re import match as re_match
from service.exceptions import ValidationError
from tkinter import Canvas,Frame,TclError
from tkinter.ttk import Style,Treeview
from typing import Any

def _mastery_bar(value:float)->str:
    """Format mastery probability in [0,1] as a 10-cell bar plus percentage."""
    pct=max(0,min(100,int(round(value*100.0))))
    filled=max(0,min(10,int(round(value*10.0))))
    return f"{'█'*filled}{'░'*(10-filled)}  {pct:3d}%"

def _mastery_hex(value:float)->str:
    """Interpolate node fill color smoothly from red (0.0) -> amber (0.5) -> green (1.0)."""
    v=max(0.0,min(1.0,value))
    if v<0.5:
        t=v/0.5
        r,g,b=(int(220+(245-220)*t),int(38+(158-38)*t),int(38+(11-38)*t))
    else:
        t=(v-0.5)/0.5
        r,g,b=(int(245+(34-245)*t),int(158+(197-158)*t),int(11+(94-11)*t))
    return f"#{r:02X}{g:02X}{b:02X}"

class _CourseFormSheet(OverlaySheet):
    """Modal sheet for creating a course with YYYY-MM-DD exam date and quick presets."""

    def __init__(
        self,
        manager:SheetManager,
        on_create:Callable[[str,str,str|None],None],
        on_error:Callable[[str],None],
    )->None:
        """Create new-course overlay sheet."""
        super().__init__(
            manager,
            title="New Course",
            subtitle="Create a course and optional exam target date",
            width=480,
            height=430,
            icon_name="book",
        )
        self._on_create=on_create
        self._on_error=on_error
        self._saved=False
        self._dirty_confirmed=False

        from customtkinter import CTkEntry
        self._code_var=StringVar(value="")
        self._name_var=StringVar(value="")
        self._date_var=StringVar(value="")

        CTkLabel(self.body,text="Course Code",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.code_entry=CTkEntry(self.body,textvariable=self._code_var,placeholder_text="e.g. CS-272",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.code_entry.grid(row=1,column=0,sticky="ew",pady=(4,10))

        CTkLabel(self.body,text="Course Name",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=2,column=0,sticky="w")
        self.name_entry=CTkEntry(self.body,textvariable=self._name_var,placeholder_text="e.g. Artificial Intelligence",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.name_entry.grid(row=3,column=0,sticky="ew",pady=(4,10))

        CTkLabel(self.body,text="Exam Date (YYYY-MM-DD, optional)",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=4,column=0,sticky="w")
        date_row=CTkFrame(self.body,fg_color="transparent")
        date_row.grid(row=5,column=0,sticky="ew",pady=(4,8))
        date_row.grid_columnconfigure(0,weight=1)
        self.date_entry=CTkEntry(date_row,textvariable=self._date_var,placeholder_text="YYYY-MM-DD",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.date_entry.grid(row=0,column=0,sticky="ew",padx=(0,8))
        self.two_weeks_btn=HoverButton(
            date_row,
            text="+2 weeks",
            command=lambda:self._set_preset(14),
            variant="surface",
            width=86,
            height=36,
            font=FONTS["caption_bold"],
        )
        self.two_weeks_btn.grid(row=0,column=1,padx=(0,6))
        self.one_month_btn=HoverButton(
            date_row,
            text="+1 month",
            command=lambda:self._set_preset(30),
            variant="surface",
            width=86,
            height=36,
            font=FONTS["caption_bold"],
        )
        self.one_month_btn.grid(row=0,column=2)

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,anchor="w")
        self._err_lbl.grid(row=6,column=0,sticky="w",pady=(2,0))

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.save_btn=HoverButton(self.footer,text="Create Course",command=self.save,variant="accent",width=130,height=34)
        self.save_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self.register_focusable(self.code_entry,self.name_entry,self.date_entry,self.save_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def _set_preset(self,days:int)->None:
        """Populate exam date entry with today + days."""
        self._date_var.set((date.today()+timedelta(days=days)).isoformat())

    def _has_unsaved(self)->bool:
        return bool(self._code_var.get().strip() or self._name_var.get().strip() or self._date_var.get().strip())

    def save(self)->None:
        """Validate course inputs and invoke creation callback."""
        code=self._code_var.get().strip()
        name=self._name_var.get().strip()
        raw_date=self._date_var.get().strip()
        exam_date:str|None=None
        if raw_date:
            if not re_match(r"^\d{4}-\d{2}-\d{2}$",raw_date):
                self._err_lbl.configure(text="Exam date must use YYYY-MM-DD format.")
                return
            try:
                date.fromisoformat(raw_date)
                exam_date=raw_date
            except ValueError:
                self._err_lbl.configure(text="Invalid calendar date.")
                return
        try:
            self._saved=True
            self._on_create(code,name,exam_date)
            self.close()
        except ValidationError as exc:
            self._saved=False
            self._err_lbl.configure(text=str(exc))
            self._on_error(str(exc))

    def on_enter(self)->None:
        """Submit form on Enter."""
        self.save()

    def close(self)->None:
        """Prompt confirmation when closing with unsaved input."""
        if not self._closed and not self._saved and not self._dirty_confirmed and self._has_unsaved():
            def _confirm_discard()->None:
                self._dirty_confirmed=True
                self.close()

            ConfirmSheet(
                self._manager,
                title="Discard changes?",
                message="Unsaved course details will be lost.",
                ok_text="OK",
                cancel_text="Cancel",
                danger=False,
                on_ok=_confirm_discard,
            )
            return
        super().close()

class _CourseLibrarySheet(OverlaySheet):
    """Modal sheet listing all Course Library JSON templates with Add to my courses."""

    def __init__(
        self,
        manager:SheetManager,
        templates:list[dict[str,Any]],
        existing_codes:set[str],
        on_add:Callable[[str],None],
        on_error:Callable[[str],None],
    )->None:
        """Create Course Library sheet displaying subjects, counts, and difficulty breakdown."""
        super().__init__(
            manager,
            title="Course Library",
            subtitle="Add a pre-built subject curriculum and 200-question bank",
            width=600,
            height=500,
            icon_name="curriculum",
        )
        self.add_btns:dict[str,HoverButton]={}
        self._on_add=on_add
        self._on_error=on_error

        self.body.grid_rowconfigure(0,weight=1)
        scroll=self.body
        scroll.grid_columnconfigure(0,weight=1)

        if not templates:
            CTkLabel(scroll,text="No valid course templates found in data/question_bank/.",font=FONTS["body"],text_color=MUTED).grid(
                row=0,column=0,pady=24
            )
        for idx,tpl in enumerate(templates):
            row_card=CTkFrame(scroll,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
            row_card.grid(row=idx,column=0,sticky="ew",pady=(0,8))
            row_card.grid_columnconfigure(0,weight=1)

            name=str(tpl["name"])
            code=str(tpl["code"])
            diffs=tpl.get("difficulty_counts",{1:0,2:0,3:0})
            CTkLabel(row_card,text=f"{name}  ({code})",font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(
                row=0,column=0,sticky="w",padx=14,pady=(10,2)
            )
            CTkLabel(
                row_card,
                text=(
                    f"{tpl['topic_count']} topics  •  {tpl['question_count']} questions  "
                    f"(Easy {diffs.get(1,0)} / Medium {diffs.get(2,0)} / Hard {diffs.get(3,0)})"
                ),
                font=FONTS["caption"],
                text_color=MUTED,
                anchor="w",
            ).grid(row=1,column=0,sticky="w",padx=14,pady=(0,10))

            already=code in existing_codes
            btn=HoverButton(
                row_card,
                text="Added" if already else "Add to my courses",
                command=lambda tname=name:self._handle_add(tname),
                variant="secondary" if already else "accent",
                width=148,
                height=32,
                font=FONTS["caption_bold"],
            )
            btn.grid(row=0,column=1,rowspan=2,padx=(8,14),pady=10,sticky="e")
            self.add_btns[name]=btn

        self.close_btn=HoverButton(self.footer,text="Close",command=self.close,variant="secondary",width=96,height=34)
        self.close_btn.grid(row=0,column=0,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)
        self.register_focusable(self.close_btn,*self.add_btns.values(),self.close_x_btn)
        manager.push(self)

    def _handle_add(self,name:str)->None:
        """Attempt to add selected template and handle duplicate/malformed errors cleanly."""
        try:
            self._on_add(name)
            self.close()
        except ValidationError as exc:
            self._on_error(str(exc))

class _TopicFormSheet(OverlaySheet):
    """Modal sheet for adding a topic with dirty-close confirmation."""

    def __init__(
        self,
        manager:SheetManager,
        on_save:Callable[[str,float],None],
        on_error:Callable[[str],None],
    )->None:
        """Create topic form overlay sheet."""
        super().__init__(
            manager,
            title="Add Topic",
            subtitle="Add a weighted syllabus topic to the selected course",
            width=450,
            height=340,
            icon_name="plus",
        )
        self._on_save=on_save
        self._on_error=on_error
        self._saved=False
        self._dirty_confirmed=False

        from customtkinter import CTkEntry
        self._name_var=StringVar(value="")
        self._weight_var=StringVar(value="5")

        CTkLabel(self.body,text="Topic Name",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.name_entry=CTkEntry(self.body,textvariable=self._name_var,placeholder_text="e.g. Constraint Propagation",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.name_entry.grid(row=1,column=0,sticky="ew",pady=(4,10))

        CTkLabel(self.body,text="Exam Weight",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=2,column=0,sticky="w")
        self.weight_entry=CTkEntry(self.body,textvariable=self._weight_var,placeholder_text="1 - 20",height=36,fg_color=RAISED,border_color=BORDER,text_color=TEXT)
        self.weight_entry.grid(row=3,column=0,sticky="ew",pady=(4,8))

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,anchor="w")
        self._err_lbl.grid(row=4,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.save_btn=HoverButton(self.footer,text="Save Topic",command=self.save,variant="accent",width=116,height=34)
        self.save_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self.register_focusable(self.name_entry,self.weight_entry,self.save_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def save(self)->None:
        """Validate topic name/weight and persist via service callback."""
        name=self._name_var.get().strip()
        try:
            weight=float(self._weight_var.get().strip())
        except ValueError:
            self._err_lbl.configure(text="Weight must be a positive number.")
            return
        try:
            self._saved=True
            self._on_save(name,weight)
            self.close()
        except ValidationError as exc:
            self._saved=False
            self._err_lbl.configure(text=str(exc))
            self._on_error(str(exc))

    def on_enter(self)->None:
        """Save topic on Enter."""
        self.save()

    def close(self)->None:
        """Confirm discard if topic name was entered and unsaved."""
        if not self._closed and not self._saved and not self._dirty_confirmed and bool(self._name_var.get().strip()):
            def _confirm_discard()->None:
                self._dirty_confirmed=True
                self.close()

            ConfirmSheet(
                self._manager,
                title="Discard topic?",
                message="Unsaved topic input will be discarded.",
                ok_text="OK",
                cancel_text="Cancel",
                danger=False,
                on_ok=_confirm_discard,
            )
            return
        super().close()

class _PrereqFormSheet(OverlaySheet):
    """Modal sheet for linking prerequisite -> topic with cycle error display."""

    def __init__(
        self,
        manager:SheetManager,
        topics:list[dict[str,Any]],
        default_topic_id:int|None,
        on_link:Callable[[int,int],None],
        on_error:Callable[[str],None],
    )->None:
        """Create prerequisite-link overlay sheet."""
        super().__init__(
            manager,
            title="Add Prerequisite",
            subtitle="Require a prerequisite topic before unlocking its dependent",
            width=480,
            height=350,
            icon_name="shield",
        )
        self._on_link=on_link
        self._on_error=on_error
        self._name_to_id={str(t["name"]):int(t["id"]) for t in topics}
        names=[str(t["name"]) for t in topics]
        default_dep=next((str(t["name"]) for t in topics if int(t["id"])==default_topic_id),names[-1] if names else "")
        default_pre=names[0] if names else ""

        self._pre_var=StringVar(value=default_pre)
        self._dep_var=StringVar(value=default_dep)

        CTkLabel(self.body,text="Prerequisite Topic (must learn first)",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")
        self.pre_menu=CTkOptionMenu(self.body,variable=self._pre_var,values=names,fg_color=RAISED,button_color=ACCENT_BTN,text_color=TEXT,height=34)
        self.pre_menu.grid(row=1,column=0,sticky="ew",pady=(4,10))

        CTkLabel(self.body,text="Dependent Topic (unlocked after)",font=FONTS["small_bold"],text_color=TEXT,anchor="w").grid(row=2,column=0,sticky="w")
        self.dep_menu=CTkOptionMenu(self.body,variable=self._dep_var,values=names,fg_color=RAISED,button_color=ACCENT_BTN,text_color=TEXT,height=34)
        self.dep_menu.grid(row=3,column=0,sticky="ew",pady=(4,8))

        self._err_lbl=CTkLabel(self.body,text="",font=FONTS["small"],text_color=DANGER,wraplength=410,justify="left",anchor="w")
        self._err_lbl.grid(row=4,column=0,sticky="w")

        self.cancel_btn=HoverButton(self.footer,text="Cancel",command=self.close,variant="secondary",width=92,height=34)
        self.cancel_btn.grid(row=0,column=0,sticky="e",padx=(0,8))
        self.save_btn=HoverButton(self.footer,text="Link Prerequisite",command=self.save,variant="accent",width=140,height=34)
        self.save_btn.grid(row=0,column=1,sticky="e")
        self.footer.grid_columnconfigure(0,weight=1)

        self.register_focusable(self.save_btn,self.cancel_btn,self.close_x_btn)
        manager.push(self)

    def save(self)->None:
        """Attempt prerequisite link and show friendly cycle error on ValidationError."""
        pre_id=self._name_to_id.get(self._pre_var.get())
        dep_id=self._name_to_id.get(self._dep_var.get())
        if pre_id is None or dep_id is None:
            return
        try:
            self._on_link(dep_id,pre_id)
            self.close()
        except ValidationError as exc:
            self._err_lbl.configure(text=str(exc))
            self._on_error(str(exc))

    def on_enter(self)->None:
        """Submit link on Enter."""
        self.save()

class CurriculumPage(BasePage):
    """Course and topic DAG management page with Treeview and interactive Canvas graph."""

    def __init__(
        self,
        master:Any,
        on_navigate:Callable[[str],None],
        session:Session,
        sheet_manager:SheetManager,
        app_state:AppState,
        scheduler:AfterScheduler,
        show_toast:Callable[[str,str],None],
    )->None:
        """Create the Curriculum page wired to Session services."""
        super().__init__(master,page_key="curriculum")
        self._on_navigate=on_navigate
        self._session=session
        self._sheets=sheet_manager
        self._app_state=app_state
        self._scheduler=scheduler
        self._show_toast=show_toast

        self._view_mode="tree"
        self._selected_topic_id:int|None=None
        self._course_cards:dict[int,CTkFrame]={}
        self._course_card_meta:dict[int,tuple[CTkLabel,CTkLabel,Any]]={}
        self._tree_nodes:list[dict[str,Any]]=[]
        self._mastery_map:dict[int,float]={}
        self._node_bboxes:dict[int,tuple[float,float,float,float]]={}
        self._graph_size=(0,0)
        self._graph_resize_job:str|None=None
        self._tree_chunk_job:str|None=None
        self._dirty_graph=False

        self.grid_columnconfigure(0,weight=0)
        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(0,weight=1)

        self._build_left_courses()
        self._build_right_workspace()

        self._unsubs=[
            self._session.subscribe("login",lambda _u:self.refresh()),
            self._session.subscribe("course_changed",lambda _c:self.refresh()),
            self._session.subscribe("data_changed",lambda _d:self.refresh()),
        ]
        register_theme_listener(self._on_theme_changed)
        self._apply_tree_style(resolve_mode())

    def _build_left_courses(self)->None:
        """Build left column hosting course cards and New Course / Course Library actions."""
        left=CTkFrame(self,width=318,fg_color=BG,corner_radius=0)
        left.grid(row=0,column=0,sticky="nsew",padx=(22,10),pady=18)
        left.grid_propagate(False)
        left.grid_columnconfigure(0,weight=1)
        left.grid_rowconfigure(2,weight=1)

        head=CTkFrame(left,fg_color="transparent")
        head.grid(row=0,column=0,sticky="ew",pady=(0,10))
        head.grid_columnconfigure(0,weight=1)
        CTkLabel(head,text="Courses",font=FONTS["h2"],text_color=TEXT,anchor="w").grid(row=0,column=0,sticky="w")

        btn_row=CTkFrame(left,fg_color="transparent")
        btn_row.grid(row=1,column=0,sticky="ew",pady=(0,10))
        btn_row.grid_columnconfigure(0,weight=1)
        btn_row.grid_columnconfigure(1,weight=1)

        self.new_course_btn=HoverButton(
            btn_row,
            text="New Course",
            command=self.open_new_course_sheet,
            variant="accent",
            height=34,
            corner_radius=RADIUS_MD,
            font=FONTS["small_bold"],
        )
        self.new_course_btn.grid(row=0,column=0,sticky="ew",padx=(0,6))

        self.library_btn=HoverButton(
            btn_row,
            text="Course Library",
            command=self.open_course_library_sheet,
            variant="secondary",
            height=34,
            corner_radius=RADIUS_MD,
            font=FONTS["caption_bold"],
        )
        self.library_btn.grid(row=0,column=1,sticky="ew")

        self._course_canvas=Canvas(left,bg=pick(BG),highlightthickness=0,bd=0)
        self._course_canvas.grid(row=2,column=0,sticky="nsew")
        self._course_list=Frame(self._course_canvas,bg=pick(BG),bd=0,highlightthickness=0)
        self._course_list.grid_columnconfigure(0,weight=1)
        self._course_win_id=self._course_canvas.create_window((0,0),window=self._course_list,anchor="nw")
        self._course_list.bind(
            "<Configure>",
            lambda _e:self._course_canvas.configure(scrollregion=self._course_canvas.bbox("all")),
            add="+",
        )
        self._course_canvas.bind(
            "<Configure>",
            lambda e:self._course_canvas.itemconfigure(self._course_win_id,width=max(1,int(e.width))),
            add="+",
        )
        self._course_canvas.bind(
            "<MouseWheel>",
            lambda e:self._course_canvas.yview_scroll(int(-1*(e.delta/120)),"units"),
            add="+",
        )

    def _build_right_workspace(self)->None:
        """Build right detail panel with toolbar, Treeview, Canvas DAG, and empty state."""
        right_card=Card(self)
        right_card.grid(row=0,column=1,sticky="nsew",padx=(6,22),pady=18)
        right_card.grid_columnconfigure(0,weight=1)
        right_card.grid_rowconfigure(2,weight=1)

        toolbar=CTkFrame(right_card,fg_color="transparent")
        toolbar.grid(row=0,column=0,sticky="ew",padx=18,pady=(16,8))
        toolbar.grid_columnconfigure(0,weight=1)

        title_col=CTkFrame(toolbar,fg_color="transparent")
        title_col.grid(row=0,column=0,sticky="w")
        self._course_title_lbl=CTkLabel(title_col,text="No Course Selected",font=FONTS["h2"],text_color=TEXT,anchor="w")
        self._course_title_lbl.grid(row=0,column=0,sticky="w")
        self._course_sub_lbl=CTkLabel(title_col,text="Create a course or open the Course Library to begin.",font=FONTS["caption"],text_color=MUTED,anchor="w")
        self._course_sub_lbl.grid(row=1,column=0,sticky="w")

        view_toggle=CTkFrame(toolbar,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        view_toggle.grid(row=0,column=1,sticky="e")
        self.tree_view_btn=HoverButton(
            view_toggle,
            text="Tree View",
            command=lambda:self.set_view_mode("tree"),
            variant="accent",
            width=92,
            height=30,
            corner_radius=RADIUS_SM,
            font=FONTS["caption_bold"],
        )
        self.tree_view_btn.grid(row=0,column=0,padx=3,pady=3)
        self.graph_view_btn=HoverButton(
            view_toggle,
            text="Graph View",
            command=lambda:self.set_view_mode("graph"),
            variant="ghost",
            width=92,
            height=30,
            corner_radius=RADIUS_SM,
            font=FONTS["caption_bold"],
        )
        self.graph_view_btn.grid(row=0,column=1,padx=(0,3),pady=3)

        actions=CTkFrame(right_card,fg_color="transparent")
        actions.grid(row=1,column=0,sticky="ew",padx=18,pady=(0,10))

        self.add_topic_btn=HoverButton(
            actions,
            text="Add Topic",
            command=self.open_add_topic_sheet,
            variant="accent",
            height=32,
            width=102,
            font=FONTS["caption_bold"],
            tooltip_text="Add a new topic to this course",
        )
        self.add_topic_btn.grid(row=0,column=0,padx=(0,6))

        self.edit_topic_btn=HoverButton(
            actions,
            text="Edit",
            command=None,
            variant="surface",
            height=32,
            width=70,
            font=FONTS["caption_bold"],
            state="disabled",
            tooltip_text="Available in a later build",
        )
        self.edit_topic_btn.grid(row=0,column=1,padx=(0,6))

        self.add_prereq_btn=HoverButton(
            actions,
            text="Add Prerequisite",
            command=self.open_prereq_sheet,
            variant="secondary",
            height=32,
            width=128,
            font=FONTS["caption_bold"],
            tooltip_text="Link a prerequisite topic",
        )
        self.add_prereq_btn.grid(row=0,column=2,padx=(0,6))

        self.set_exam_btn=HoverButton(
            actions,
            text="Set Exam Date",
            command=None,
            variant="surface",
            height=32,
            width=114,
            font=FONTS["caption_bold"],
            state="disabled",
            tooltip_text="Available in a later build",
        )
        self.set_exam_btn.grid(row=0,column=3,padx=(0,6))

        self.delete_course_btn=HoverButton(
            actions,
            text="Delete",
            command=self.confirm_delete_course,
            variant="danger_ghost",
            height=32,
            width=82,
            font=FONTS["caption_bold"],
            tooltip_text="Delete selected course",
        )
        self.delete_course_btn.grid(row=0,column=4)

        self._content_host=CTkFrame(right_card,fg_color="transparent")
        self._content_host.grid(row=2,column=0,sticky="nsew",padx=18,pady=(0,18))
        self._content_host.grid_columnconfigure(0,weight=1)
        self._content_host.grid_rowconfigure(0,weight=1)

        self._tree_frame=CTkFrame(self._content_host,fg_color=SURFACE,border_color=BORDER,border_width=1,corner_radius=RADIUS_MD)
        self._tree_frame.grid_columnconfigure(0,weight=1)
        self._tree_frame.grid_rowconfigure(0,weight=1)

        self._tree=Treeview(
            self._tree_frame,
            columns=("topic","weight","prereqs","mastery"),
            show="headings",
            selectmode="browse",
            style="Aurora.Treeview",
        )
        self._tree.heading("topic",text="Topic",anchor="w")
        self._tree.heading("weight",text="Weight",anchor="center")
        self._tree.heading("prereqs",text="Prerequisites",anchor="w")
        self._tree.heading("mastery",text="Mastery",anchor="w")
        self._tree.column("topic",width=240,minwidth=160,anchor="w")
        self._tree.column("weight",width=70,minwidth=60,anchor="center")
        self._tree.column("prereqs",width=200,minwidth=120,anchor="w")
        self._tree.column("mastery",width=170,minwidth=140,anchor="w")
        self._tree.grid(row=0,column=0,sticky="nsew",padx=2,pady=2)
        self._tree.bind("<<TreeviewSelect>>",self._on_tree_select,add="+")

        self._graph_canvas=Canvas(self._content_host,highlightthickness=0,bd=0,bg=pick(SURFACE))
        self._graph_canvas.bind("<Configure>",self._on_graph_configure,add="+")
        self._graph_canvas.bind("<ButtonRelease-1>",self._on_graph_click,add="+")

        self._empty_box=CTkFrame(self._content_host,fg_color=RAISED,border_color=BORDER,border_width=1,corner_radius=RADIUS_LG)
        self._empty_box.grid_columnconfigure(0,weight=1)
        self._empty_box.grid_rowconfigure(0,weight=1)
        emp_in=CTkFrame(self._empty_box,fg_color="transparent")
        emp_in.grid(row=0,column=0,padx=24,pady=24)
        CTkLabel(emp_in,text=icon("curriculum"),font=icon_font(30),text_color=ACCENT).pack(pady=(0,8))
        CTkLabel(emp_in,text="No courses yet",font=FONTS["h2"],text_color=TEXT).pack()
        CTkLabel(
            emp_in,
            text="Create a custom course or browse the 6-subject Course Library.",
            font=FONTS["small"],
            text_color=MUTED,
            justify="center",
            wraplength=360,
        ).pack(pady=(4,14))
        self.empty_library_btn=HoverButton(
            emp_in,
            text="Course Library",
            command=self.open_course_library_sheet,
            variant="accent",
            height=36,
            width=180,
            font=FONTS["small_bold"],
        )
        self.empty_library_btn.pack()

    def _apply_tree_style(self,mode:str)->None:
        """Apply borderless, focus-ring-free Aurora styling to ttk.Treeview."""
        style=Style()
        try:
            style.theme_use("clam")
        except TclError:
            pass
        surf=pick(SURFACE,mode)
        raised=pick(RAISED,mode)
        text_c=pick(TEXT,mode)
        muted_c=pick(MUTED,mode)
        sel_bg=pick(ACCENT_BTN,mode)
        style.configure(
            "Aurora.Treeview",
            background=surf,
            fieldbackground=surf,
            foreground=text_c,
            borderwidth=0,
            relief="flat",
            rowheight=32,
            font=FONTS["small"],
        )
        style.layout("Aurora.Treeview",[("Treeview.treearea",{"sticky":"nswe"})])
        style.map(
            "Aurora.Treeview",
            background=[("selected",sel_bg)],
            foreground=[("selected","#FFFFFF")],
        )
        style.configure(
            "Aurora.Treeview.Heading",
            background=raised,
            foreground=muted_c,
            borderwidth=0,
            relief="flat",
            font=FONTS["caption_bold"],
        )
        style.map("Aurora.Treeview.Heading",background=[("active",raised)])

    def _on_theme_changed(self,mode:str)->None:
        """Restyle Treeview, course list canvas, and DAG canvas when theme mode changes."""
        bg_col=pick(BG,mode)
        try:
            self._course_canvas.configure(bg=bg_col)
            self._course_list.configure(bg=bg_col)
        except TclError:
            pass
        self._apply_tree_style(mode)
        if self._view_mode=="graph":
            self._render_graph()

    def set_view_mode(self,mode:str)->None:
        """Switch between Treeview and Canvas prerequisite DAG."""
        self._view_mode=mode
        self.tree_view_btn.set_variant("accent" if mode=="tree" else "ghost")
        self.graph_view_btn.set_variant("accent" if mode=="graph" else "ghost")
        self._sync_view_host()

    def _sync_view_host(self)->None:
        """Show empty state, Treeview, or Graph canvas matching course state."""
        cid=self._session.current_course_id
        self._empty_box.grid_forget()
        self._tree_frame.grid_forget()
        self._graph_canvas.grid_forget()
        if cid is None:
            self._empty_box.grid(row=0,column=0,sticky="nsew")
        elif self._view_mode=="graph":
            self._graph_canvas.grid(row=0,column=0,sticky="nsew")
            self._render_graph()
        else:
            self._tree_frame.grid(row=0,column=0,sticky="nsew")

    def _on_tree_select(self,_event:Any)->None:
        """Track selected topic ID from Treeview selection."""
        sel=self._tree.selection()
        if sel:
            try:
                self._selected_topic_id=int(sel[0])
            except ValueError:
                self._selected_topic_id=None

    def _on_graph_configure(self,event:Any)->None:
        """Debounce DAG canvas redraw on resize."""
        w=max(160,int(getattr(event,"width",0)))
        h=max(160,int(getattr(event,"height",0)))
        if abs(w-self._graph_size[0])<8 and abs(h-self._graph_size[1])<8:
            return
        self._graph_size=(w,h)
        if self._app_state.resizing:
            self._dirty_graph=True
            return
        if self._graph_resize_job is not None:
            self._scheduler.cancel(self._graph_resize_job)
        self._graph_resize_job=self._scheduler.schedule(180,self._render_graph)

    def _on_graph_click(self,event:Any)->None:
        """Select clicked DAG node in both graph and Treeview."""
        x=float(getattr(event,"x",0))
        y=float(getattr(event,"y",0))
        for tid,(x1,y1,x2,y2) in self._node_bboxes.items():
            if x1<=x<=x2 and y1<=y<=y2:
                self._selected_topic_id=tid
                iid=str(tid)
                if self._tree.exists(iid):
                    self._tree.selection_set(iid)
                    self._tree.see(iid)
                self._render_graph()
                return

    def _render_graph(self)->None:
        """Render layered topological prerequisite DAG colored by mastery."""
        self._graph_resize_job=None
        self._dirty_graph=False
        try:
            if not self._graph_canvas.winfo_exists():
                return
            mode=resolve_mode()
            cv=self._graph_canvas
            cv.configure(bg=pick(SURFACE,mode))
            cv.delete("all")
            self._node_bboxes.clear()
            if not self._tree_nodes:
                cv.create_text(200,120,text="Add topics to view the prerequisite graph.",fill=pick(MUTED,mode),font=("Segoe UI",11))
                return

            w=max(480,self._graph_size[0] or cv.winfo_width())
            h=max(320,self._graph_size[1] or cv.winfo_height())

            layers:dict[int,int]={}
            for node in self._tree_nodes:
                tid=int(node["id"])
                pres=[int(p) for p in node.get("prerequisites",[]) if int(p) in layers]
                layers[tid]=(1+max(layers[p] for p in pres)) if pres else 0

            by_layer:dict[int,list[dict[str,Any]]]={}
            for node in self._tree_nodes:
                by_layer.setdefault(layers[int(node["id"])],[]).append(node)

            n_layers=max(by_layer.keys())+1
            box_w=min(156,max(106,(w-48)//max(1,n_layers)-26))
            box_h=38
            x_step=(w-40-box_w)/max(1,n_layers-1) if n_layers>1 else 0

            centers:dict[int,tuple[float,float]]={}
            for l_idx in range(n_layers):
                group=by_layer.get(l_idx,[])
                cx=20+box_w/2+(l_idx*x_step if n_layers>1 else (w-40-box_w)/2)
                y_gap=(h-28)/max(1,len(group))
                for r_idx,node in enumerate(group):
                    tid=int(node["id"])
                    cy=14+y_gap*(r_idx+0.5)
                    centers[tid]=(cx,cy)

            edge_col=pick(BORDER_STRONG,mode)
            for node in self._tree_nodes:
                tid=int(node["id"])
                tx,ty=centers[tid]
                for pid in node.get("prerequisites",[]):
                    if int(pid) in centers:
                        px,py=centers[int(pid)]
                        cv.create_line(
                            px+box_w/2,py,tx-box_w/2,ty,
                            fill=edge_col,width=1.6,arrow="last",smooth=True,
                        )

            sel_border=pick(ACCENT,mode)
            norm_border=pick(BORDER,mode)
            for node in self._tree_nodes:
                tid=int(node["id"])
                cx,cy=centers[tid]
                x1,y1,x2,y2=cx-box_w/2,cy-box_h/2,cx+box_w/2,cy+box_h/2
                self._node_bboxes[tid]=(x1,y1,x2,y2)
                eff=self._mastery_map.get(tid,0.2)
                fill_c=_mastery_hex(eff)
                is_sel=(tid==self._selected_topic_id)
                cv.create_rectangle(
                    x1,y1,x2,y2,
                    fill=fill_c,
                    outline=sel_border if is_sel else norm_border,
                    width=3 if is_sel else 1,
                )
                label=str(node["name"])
                short=label if len(label)<=17 else f"{label[:15]}.."
                cv.create_text(cx,cy,text=short,fill="#FFFFFF",font=("Segoe UI",9,"bold"))
        except TclError:
            pass

    def refresh(self)->None:
        """Reload courses, topics, mastery, and active view from services."""
        user=self._session.current_user
        if user is None:
            for child in self._course_list.winfo_children():
                child.destroy()
            self._course_cards.clear()
            self._course_card_meta.clear()
            self._tree_nodes=[]
            self._mastery_map={}
            self._sync_view_host()
            return

        courses=self._session.curriculum.list_courses(user.id)
        active_cid=self._session.current_course_id
        course_ids=[int(c["id"]) for c in courses]
        rebuilt=False

        if course_ids!=list(self._course_cards.keys()):
            rebuilt=True
            for child in self._course_list.winfo_children():
                child.destroy()
            self._course_cards.clear()
            self._course_card_meta.clear()
            for idx,course in enumerate(courses):
                cid=int(course["id"])
                card=CTkFrame(
                    self._course_list,
                    fg_color=SURFACE,
                    border_color=BORDER,
                    border_width=1,
                    corner_radius=RADIUS_MD,
                )
                card.grid(row=idx,column=0,sticky="ew",pady=(0,8))
                card.grid_columnconfigure(0,weight=1)
                CTkLabel(card,text=str(course["code"]),font=FONTS["caption_bold"],text_color=ACCENT,anchor="w").grid(
                    row=0,column=0,sticky="w",padx=12,pady=(10,0)
                )
                pct_lbl=CTkLabel(card,text="0%",font=FONTS["caption_bold"],text_color=ACCENT2_TEXT,anchor="e")
                pct_lbl.grid(row=0,column=1,sticky="e",padx=12,pady=(10,0))
                CTkLabel(card,text=str(course["name"]),font=FONTS["body_semi"],text_color=TEXT,anchor="w").grid(
                    row=1,column=0,columnspan=2,sticky="w",padx=12,pady=(2,2)
                )
                sub_lbl=CTkLabel(card,text="",font=FONTS["caption"],text_color=MUTED,anchor="w")
                sub_lbl.grid(row=2,column=0,columnspan=2,sticky="w",padx=12,pady=(0,10))
                bind_click(
                    card,
                    command=lambda target_cid=cid:self._session.select_course(target_cid),
                    on_hover=lambda h,c=card,target_cid=cid:c.configure(fg_color=ACCENT_SOFT if target_cid==self._session.current_course_id else (HOVER if h else SURFACE)),
                    on_press=lambda p,c=card,target_cid=cid:c.configure(fg_color=PRESSED if p else (ACCENT_SOFT if target_cid==self._session.current_course_id else HOVER)),
                    cursor="hand2",
                    tooltip_text=f"Select {course['code']}",
                )
                self._course_cards[cid]=card
                self._course_card_meta[cid]=(pct_lbl,sub_lbl,course)

        for course in courses:
            cid=int(course["id"])
            topics=self._session.curriculum.list_topics(cid)
            readiness=self._session.analytics.readiness(user.id,cid)
            selected=(cid==active_cid)
            card=self._course_cards[cid]
            pct_lbl,sub_lbl,_old=self._course_card_meta[cid]
            card.configure(
                fg_color=ACCENT_SOFT if selected else SURFACE,
                border_color=ACCENT if selected else BORDER,
                border_width=2 if selected else 1,
            )
            pct_lbl.configure(text=f"{int(round(readiness*100))}%")
            exam_str=format_date(course["exam_date"]) if course["exam_date"] else "No exam date"
            sub_lbl.configure(text=f"{len(topics)} topics  •  {exam_str}")

        if self._tree_chunk_job is not None:
            self._scheduler.cancel(self._tree_chunk_job)
            self._tree_chunk_job=None

        self._tree.delete(*self._tree.get_children())
        course=self._session.current_course()
        has_course=(course is not None)
        self.add_topic_btn.configure(state="normal" if has_course else "disabled")
        self.delete_course_btn.configure(state="normal" if has_course else "disabled")

        if course is None:
            self._course_title_lbl.configure(text="No Course Selected")
            self._course_sub_lbl.configure(text="Create a course or open the Course Library to begin.")
            self._tree_nodes=[]
            self._mastery_map={}
            self.add_prereq_btn.configure(state="disabled")
            self._sync_view_host()
            resync_hover(self)
            return

        cid=int(course["id"])
        self._course_title_lbl.configure(text=f"{course['code']} — {course['name']}")
        exam_disp=format_date(course["exam_date"]) if course["exam_date"] else "Not set"
        self._course_sub_lbl.configure(text=f"Exam date: {exam_disp}")

        self._tree_nodes=self._session.curriculum.topic_tree(cid)
        mastery_rows=self._session.analytics.mastery_by_topic(user.id,cid)
        self._mastery_map={int(r["topic_id"]):float(r["effective_mastery"]) for r in mastery_rows}
        name_by_id={int(n["id"]):str(n["name"]) for n in self._tree_nodes}

        self.add_prereq_btn.configure(state="normal" if len(self._tree_nodes)>=2 else "disabled")

        rows_payload:list[tuple[str,tuple[str,str,str,str]]]=[]
        for node in self._tree_nodes:
            tid=int(node["id"])
            pre_names=", ".join(name_by_id.get(int(p),str(p)) for p in node.get("prerequisites",[])) or "-"
            eff=self._mastery_map.get(tid,0.2)
            rows_payload.append((str(tid),(str(node["name"]),f"{float(node['weight']):g}",pre_names,_mastery_bar(eff))))

        self._insert_tree_chunk(rows_payload,0,chunk_size=20)

        self._sync_view_host()
        if rebuilt:
            resync_hover(self)

    def _insert_tree_chunk(
        self,
        rows_payload:list[tuple[str,tuple[str,str,str,str]]],
        start:int,
        chunk_size:int=20,
    )->None:
        """Insert up to chunk_size Treeview rows and yield remaining rows via schedule_idle."""
        self._tree_chunk_job=None
        end=min(len(rows_payload),start+chunk_size)
        for iid,vals in rows_payload[start:end]:
            try:
                self._tree.insert("","end",iid=iid,values=vals)
            except TclError:
                return
        if end<len(rows_payload):
            self._tree_chunk_job=self._scheduler.schedule_idle(
                lambda:self._insert_tree_chunk(rows_payload,end,chunk_size)
            )

    def open_new_course_sheet(self)->_CourseFormSheet|None:
        """Open modal sheet to create a new course."""
        user=self._session.current_user
        if user is None:
            return None

        def _create(code:str,name:str,exam_date:str|None)->None:
            cid=self._session.curriculum.create_course(user.id,code,name,exam_date=exam_date)
            self._session.select_course(cid)
            self._show_toast(f"Created course {code}.","success")

        return _CourseFormSheet(
            self._sheets,
            on_create=_create,
            on_error=lambda msg:self._show_toast(msg,"error"),
        )

    def open_course_library_sheet(self)->_CourseLibrarySheet|None:
        """Open Course Library sheet listing all 6 pre-built subject templates."""
        user=self._session.current_user
        if user is None:
            return None
        templates=self._session.curriculum.list_templates()
        existing_codes={str(c["code"]) for c in self._session.curriculum.list_courses(user.id)}

        def _add(tpl_name:str)->None:
            cid=self._session.curriculum.add_from_template(user.id,tpl_name)
            self._session.select_course(cid)
            self._session.notify_data_changed()
            self._show_toast(f"Added '{tpl_name}' to your courses.","success")

        return _CourseLibrarySheet(
            self._sheets,
            templates=templates,
            existing_codes=existing_codes,
            on_add=_add,
            on_error=lambda msg:self._show_toast(msg,"error"),
        )

    def open_add_topic_sheet(self)->_TopicFormSheet|None:
        """Open modal sheet to add a topic to the selected course."""
        cid=self._session.current_course_id
        if cid is None:
            return None

        def _save(name:str,weight:float)->None:
            self._session.curriculum.add_topic(cid,name,weight=weight)
            self._session.notify_data_changed()
            self._show_toast(f"Added topic '{name}'.","success")

        return _TopicFormSheet(
            self._sheets,
            on_save=_save,
            on_error=lambda msg:self._show_toast(msg,"error"),
        )

    def open_prereq_sheet(self)->_PrereqFormSheet|None:
        """Open modal sheet to add a prerequisite link with cycle detection."""
        if len(self._tree_nodes)<2:
            self._show_toast("Add at least two topics before linking prerequisites.","warning")
            return None

        def _link(topic_id:int,prereq_id:int)->None:
            self._session.curriculum.add_prerequisite(topic_id,prereq_id)
            self._session.notify_data_changed()
            self._show_toast("Added prerequisite link.","success")

        return _PrereqFormSheet(
            self._sheets,
            topics=self._tree_nodes,
            default_topic_id=self._selected_topic_id,
            on_link=_link,
            on_error=lambda msg:self._show_toast(msg,"error"),
        )

    def confirm_delete_course(self)->ConfirmSheet|None:
        """Confirm and delete the currently selected course."""
        course=self._session.current_course()
        if course is None:
            return None
        cid=int(course["id"])

        def _do_delete()->None:
            self._session.curriculum.delete_course(cid)
            self._session.clear_current_course()
            self._session.notify_data_changed()
            self._show_toast(f"Deleted course {course['code']}.","info")

        return ConfirmSheet(
            self._sheets,
            title="Delete course?",
            message=f"Delete {course['code']} ({course['name']}) and all its topics, history, and schedule?",
            ok_text="Delete",
            cancel_text="Cancel",
            danger=True,
            on_ok=_do_delete,
        )

    def on_show(self)->None:
        """Refresh curriculum view when navigated to."""
        self.refresh()

    def on_resize_settled(self)->None:
        """Redraw DAG canvas if a resize happened while AppState.resizing was active."""
        if self._dirty_graph and self._view_mode=="graph":
            self._render_graph()

    def dispose(self)->None:
        """Unsubscribe from session/theme observers and cancel timers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        unregister_theme_listener(self._on_theme_changed)
        if self._graph_resize_job is not None:
            self._scheduler.cancel(self._graph_resize_job)
            self._graph_resize_job=None
        if self._tree_chunk_job is not None:
            self._scheduler.cancel(self._tree_chunk_job)
            self._tree_chunk_job=None
