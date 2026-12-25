"""Aurora Study design tokens, MDL2 icons, Pillow gradients, and live theme registry."""

from collections.abc import Callable
from customtkinter import CTkImage,get_appearance_mode,set_appearance_mode,set_default_color_theme
from PIL import Image,ImageDraw

THEME_MODES=("Dark","Light","System")
DEFAULT_THEME="Dark"

FONT_FAMILY="Segoe UI"
FONT_SEMIBOLD="Segoe UI Semibold"
MONO_FAMILY="Consolas"
ICON_FAMILY="Segoe MDL2 Assets"

# Tuple order follows CustomTkinter: (light_hex,dark_hex)
BG=("#F6F4FF","#0D0B1E")
SURFACE=("#FFFFFF","#16132E")
RAISED=("#EEEBFF","#1F1B3D")
HOVER=("#E6E1FF","#282352")
PRESSED=("#DAD2FF","#322B66")
BORDER=("#DDD8F5","#2E2A57")
BORDER_STRONG=("#C4BBEF","#4A438A")

TEXT=("#1B1740","#F1EFFF")
MUTED=("#6A648F","#9A96C4")
DISABLED_TEXT=("#9A94BF","#5D5885")

ACCENT=("#5B3FE0","#866BFF")
ACCENT_BTN=("#5B3FE0","#6948F2")
ACCENT_HOVER=("#4C31C7","#5B3FE0")
ACCENT_PRESSED=("#3E25AC","#4C31C7")
ACCENT_GLOW=("#7C5CFF","#7C5CFF")
ACCENT_SOFT=("#ECE8FF","#251E52")
ACCENT_TEXT=("#FFFFFF","#FFFFFF")

ACCENT2=("#0891B2","#22D3EE")
ACCENT2_TEXT=("#0E7490","#22D3EE")
ACCENT2_SOFT=("#E0F7FC","#102D3E")
SECONDARY=ACCENT2
SECONDARY_HOVER=("#0E7490","#06B6D4")
SECONDARY_SOFT=ACCENT2_SOFT

GOLD=("#B45309","#FBBF24")
GOLD_SOFT=("#FEF3C7","#332611")

SUCCESS=("#15803D","#22C55E")
SUCCESS_SOFT=("#DCFCE7","#122D25")
WARNING=("#B45309","#F59E0B")
WARNING_SOFT=("#FEF3C7","#332611")
DANGER=("#DC2626","#EF4444")
DANGER_BTN=("#DC2626","#DC2626")
DANGER_HOVER=("#B91C1C","#B91C1C")
DANGER_PRESSED=("#991B1B","#991B1B")
DANGER_SOFT=("#FEE2E2","#38192A")
ON_DANGER=("#FFFFFF","#FFFFFF")

RAIL_BG=("#EEEBFF","#100D24")
RAIL_HOVER=("#E3DDFF","#1E1940")
RAIL_PRESSED=("#D2C8FF","#2B2361")
RAIL_ACTIVE=("#5B3FE0","#261E5A")
RAIL_ACTIVE_ICON=("#FFFFFF","#C7B8FF")
RAIL_ACTIVE_TEXT=("#FFFFFF","#F1EFFF")

HEADER_BG=("#FFFFFF","#120F28")
STATUSBAR_BG=("#EEEBFF","#0A0817")
SEARCH_BG=("#F6F4FF","#1B1738")
SCRIM=("#DDD8F3","#070512")
HEATMAP_EMPTY=("#E6E1FF","#221E44")
HEATMAP_L1=("#C8BEFF","#3B2E8A")
HEATMAP_L2=("#9F8DFF","#5B3FE0")
HEATMAP_L3=("#6E50F5","#7C5CFF")
HEATMAP_L4=("#0891B2","#22D3EE")

RAIL_WIDTH=88
HEADER_HEIGHT=64
STATUSBAR_HEIGHT=28

RADIUS_SM=8
RADIUS_MD=12
RADIUS_LG=16
RADIUS_PILL=999

HERO_GRADIENT=(("#5B3FE0","#0891B2"),("#4C31C7","#0E7490"))
HERO_GLOW=(("#7C5CFF","#22D3EE"),("#7C5CFF","#22D3EE"))

COLORS:dict[str,tuple[str,str]]={
    "bg":BG,
    "surface":SURFACE,
    "raised":RAISED,
    "hover":HOVER,
    "pressed":PRESSED,
    "border":BORDER,
    "border_strong":BORDER_STRONG,
    "text":TEXT,
    "muted":MUTED,
    "disabled_text":DISABLED_TEXT,
    "accent":ACCENT,
    "accent_btn":ACCENT_BTN,
    "accent_hover":ACCENT_HOVER,
    "accent_pressed":ACCENT_PRESSED,
    "accent_glow":ACCENT_GLOW,
    "accent_soft":ACCENT_SOFT,
    "accent_text":ACCENT_TEXT,
    "accent2":ACCENT2,
    "accent2_text":ACCENT2_TEXT,
    "accent2_soft":ACCENT2_SOFT,
    "secondary":SECONDARY,
    "secondary_hover":SECONDARY_HOVER,
    "secondary_soft":SECONDARY_SOFT,
    "gold":GOLD,
    "gold_soft":GOLD_SOFT,
    "success":SUCCESS,
    "success_soft":SUCCESS_SOFT,
    "warning":WARNING,
    "warning_soft":WARNING_SOFT,
    "danger":DANGER,
    "danger_btn":DANGER_BTN,
    "danger_hover":DANGER_HOVER,
    "danger_pressed":DANGER_PRESSED,
    "danger_soft":DANGER_SOFT,
    "on_danger":ON_DANGER,
    "rail_bg":RAIL_BG,
    "rail_hover":RAIL_HOVER,
    "rail_pressed":RAIL_PRESSED,
    "rail_active":RAIL_ACTIVE,
    "header_bg":HEADER_BG,
    "statusbar_bg":STATUSBAR_BG,
    "search_bg":SEARCH_BG,
    "scrim":SCRIM,
}

# Verified codepoints present in Windows Segoe MDL2 Assets (segmdl2.ttf)
ICON_GLYPHS:dict[str,str]={
    "home":"\uE80F",
    "dashboard":"\uF0E2",
    "curriculum":"\uE82D",
    "practice":"\uE70F",
    "scheduler":"\uE787",
    "analytics":"\uE9D2",
    "insights":"\uE9D9",
    "settings":"\uE713",
    "shortcuts":"\uE765",
    "help":"\uE897",
    "exit":"\uE7E8",
    "logout":"\uF3B1",
    "trash":"\uE74D",
    "back":"\uE72B",
    "forward":"\uE72A",
    "search":"\uE721",
    "sun":"\uE706",
    "moon":"\uE708",
    "flame":"\uECAD",
    "calendar":"\uE787",
    "target":"\uE8C8",
    "clock":"\uE823",
    "check":"\uE73E",
    "plus":"\uE710",
    "play":"\uE768",
    "star":"\uE734",
    "close":"\uE8BB",
    "person":"\uE77B",
    "fullscreen":"\uE740",
    "bulb":"\uEA80",
    "bolt":"\uE945",
    "book":"\uE736",
    "chevron_right":"\uE76C",
    "shield":"\uEA18",
    "info":"\uE946",
    "spark":"\uE945",
}

def icon(name:str)->str:
    """Return a verified Segoe MDL2 Assets glyph character for the given name."""
    return ICON_GLYPHS.get(name,ICON_GLYPHS["info"])

def icon_font(size:int=18)->tuple[str,int]:
    """Return font tuple for rendering Segoe MDL2 Assets glyphs."""
    return (ICON_FAMILY,size)

def font(size:int=13,weight:str="normal",mono:bool=False,semibold:bool=False)->tuple[str,int,str]:
    """Return a platform font tuple using Segoe UI, Semibold, or Consolas."""
    if mono:
        return (MONO_FAMILY,size,weight)
    if semibold:
        return (FONT_SEMIBOLD,size,"normal")
    return (FONT_FAMILY,size,weight)

FONTS:dict[str,tuple[str,int,str]]={
    "display":font(34,"bold"),
    "h1":font(24,"bold"),
    "h2":font(18,semibold=True),
    "title":font(24,"bold"),
    "heading":font(18,semibold=True),
    "subheading":font(14,semibold=True),
    "body":font(13,"normal"),
    "body_bold":font(13,"bold"),
    "body_semi":font(13,semibold=True),
    "small":font(12,"normal"),
    "small_bold":font(12,semibold=True),
    "caption":font(11,"normal"),
    "caption_bold":font(11,"bold"),
    "kpi":font(28,"bold"),
    "mono":font(12,"normal",mono=True),
    "mono_small":font(11,"normal",mono=True),
}

_THEME_LISTENERS:list[Callable[[str],None]]=[]
_COLOR_THEME_INIT=False

def register_theme_listener(callback:Callable[[str],None])->None:
    """Register a callback invoked whenever appearance mode changes."""
    if callback not in _THEME_LISTENERS:
        _THEME_LISTENERS.append(callback)

def unregister_theme_listener(callback:Callable[[str],None])->None:
    """Remove a previously registered theme change callback."""
    if callback in _THEME_LISTENERS:
        _THEME_LISTENERS.remove(callback)

def notify_theme_change(mode:str|None=None)->None:
    """Invoke every registered listener with the resolved Dark or Light mode."""
    effective=resolve_mode(mode)
    for listener in list(_THEME_LISTENERS):
        try:
            listener(effective)
        except Exception:
            pass

def clear_theme_listeners()->None:
    """Remove all registered theme listeners during shutdown."""
    _THEME_LISTENERS.clear()

def normalize_theme_mode(mode:str)->str:
    """Normalize a theme mode string to Dark, Light, or System."""
    cleaned=(mode or DEFAULT_THEME).strip().capitalize()
    return cleaned if cleaned in THEME_MODES else DEFAULT_THEME

def apply_theme(mode:str)->str:
    """Apply CustomTkinter appearance mode live and notify canvas listeners."""
    global _COLOR_THEME_INIT
    normalized=normalize_theme_mode(mode)
    if not _COLOR_THEME_INIT:
        set_default_color_theme("blue")
        _COLOR_THEME_INIT=True
    set_appearance_mode(normalized)
    notify_theme_change(normalized)
    return normalized

def resolve_mode(mode:str|None=None)->str:
    """Resolve current effective appearance mode to Dark or Light."""
    if mode is not None:
        normalized=normalize_theme_mode(mode)
        if normalized in ("Dark","Light"):
            return normalized
    current=str(get_appearance_mode()).capitalize()
    return "Light" if current=="Light" else "Dark"

def pick(token:tuple[str,str],mode:str|None=None)->str:
    """Select light or dark hex string from a color tuple."""
    return token[0] if resolve_mode(mode)=="Light" else token[1]

def toggle_mode(current_mode:str)->str:
    """Return opposite concrete appearance mode for quick toggling."""
    return "Light" if resolve_mode(current_mode)=="Dark" else "Dark"

def _hex_to_rgb(hex_color:str)->tuple[int,int,int]:
    """Convert #RRGGBB hex string into an RGB 3-tuple."""
    raw=hex_color.lstrip("#")
    return (int(raw[0:2],16),int(raw[2:4],16),int(raw[4:6],16))

def _make_gradient_pil(width:int,height:int,start_hex:str,end_hex:str,radius:int=16,glow_alpha:int=36)->Image.Image:
    """Build a smooth rounded diagonal gradient RGBA image in memory."""
    w=max(16,width)
    h=max(16,height)
    sw=96
    sh=max(24,int(round(sw*(h/w))))
    c1=_hex_to_rgb(start_hex)
    c2=_hex_to_rgb(end_hex)
    small=Image.new("RGBA",(sw,sh))
    px=small.load()
    for y in range(sh):
        fy=y/max(1,sh-1)
        for x in range(sw):
            fx=x/max(1,sw-1)
            t=min(1.0,max(0.0,0.68*fx+0.32*fy))
            r=int(c1[0]+(c2[0]-c1[0])*t)
            g=int(c1[1]+(c2[1]-c1[1])*t)
            b=int(c1[2]+(c2[2]-c1[2])*t)
            px[x,y]=(r,g,b,255)
    base=small.resize((w,h),Image.Resampling.BICUBIC)
    if glow_alpha>0:
        overlay=Image.new("RGBA",(w,h),(0,0,0,0))
        od=ImageDraw.Draw(overlay,"RGBA")
        od.ellipse((int(w*0.62),-int(h*0.45),int(w*1.12),int(h*0.95)),fill=(255,255,255,glow_alpha))
        od.ellipse((-int(w*0.12),int(h*0.45),int(w*0.34),int(h*1.45)),fill=(255,255,255,max(10,glow_alpha//2)))
        base=Image.alpha_composite(base,overlay)
    mask=Image.new("L",(w,h),0)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),radius=radius,fill=255)
    out=Image.new("RGBA",(w,h),(0,0,0,0))
    out.paste(base,(0,0),mask)
    return out

def gradient_ctk_image(
    width:int,
    height:int,
    light_colors:tuple[str,str],
    dark_colors:tuple[str,str],
    radius:int=RADIUS_LG,
)->CTkImage:
    """Create a dual-mode Pillow CTkImage gradient without touching disk."""
    img_light=_make_gradient_pil(width,height,light_colors[0],light_colors[1],radius=radius,glow_alpha=34)
    img_dark=_make_gradient_pil(width,height,dark_colors[0],dark_colors[1],radius=radius,glow_alpha=28)
    return CTkImage(light_image=img_light,dark_image=img_dark,size=(width,height))

def _luminance(hex_color:str)->float:
    """Compute WCAG relative luminance for a #RRGGBB string."""
    raw=hex_color.lstrip("#")
    channels=[int(raw[i:i+2],16)/255.0 for i in (0,2,4)]
    lin=[c/12.92 if c<=0.03928 else ((c+0.055)/1.055)**2.4 for c in channels]
    return 0.2126*lin[0]+0.7152*lin[1]+0.0722*lin[2]

def contrast_ratio(fg_hex:str,bg_hex:str)->float:
    """Compute WCAG contrast ratio between two hex colors."""
    l1,l2=max(_luminance(fg_hex),_luminance(bg_hex)),min(_luminance(fg_hex),_luminance(bg_hex))
    return (l1+0.05)/(l2+0.05)

def audit_contrast(min_ratio:float=4.5)->tuple[bool,str]:
    """Assert text, muted, and accent-button contrast meets min_ratio in both modes."""
    checks=(
        ("text/bg",TEXT,BG),
        ("text/surface",TEXT,SURFACE),
        ("text/raised",TEXT,RAISED),
        ("muted/bg",MUTED,BG),
        ("muted/surface",MUTED,SURFACE),
        ("muted/raised",MUTED,RAISED),
        ("accent_text/accent_btn",ACCENT_TEXT,ACCENT_BTN),
        ("accent_text/accent_hover",ACCENT_TEXT,ACCENT_HOVER),
        ("on_danger/danger_btn",ON_DANGER,DANGER_BTN),
    )
    for label,fg_pair,bg_pair in checks:
        for idx,mode_name in enumerate(("Light","Dark")):
            ratio=contrast_ratio(fg_pair[idx],bg_pair[idx])
            if ratio<min_ratio:
                return (False,f"{label} [{mode_name}] contrast {ratio:.2f} < {min_ratio:.1f}")
    return (True,"OK")

def validate_tokens()->tuple[bool,str]:
    """Validate that every color token is a valid (light,dark) hex pair."""
    if not COLORS:
        return (False,"COLORS map is empty")
    for name,pair in COLORS.items():
        if not isinstance(pair,tuple) or len(pair)!=2:
            return (False,f"Token {name} must be a 2-tuple")
        for idx,val in enumerate(pair):
            if not isinstance(val,str) or len(val)!=7 or not val.startswith("#"):
                return (False,f"Token {name}[{idx}] invalid hex: {val!r}")
            try:
                int(val[1:],16)
            except ValueError:
                return (False,f"Token {name}[{idx}] non-hex value: {val!r}")
    return audit_contrast(4.5)
