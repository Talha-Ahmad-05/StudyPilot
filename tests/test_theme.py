"""Tests for theme tokens, contrast, mode normalization, and settings store."""

from pathlib import Path
from presentation.settings_store import DEFAULT_SETTINGS,load_settings,save_settings
from presentation.theme import ACCENT,BG,COLORS,DANGER,FONTS,MUTED,normalize_theme_mode,pick,SECONDARY,SUCCESS,SURFACE,TEXT,THEME_MODES,toggle_mode,validate_tokens,WARNING

def _luminance(hex_color:str)->float:
    """Compute WCAG relative luminance for a #RRGGBB string."""
    raw=hex_color.lstrip("#")
    channels=[int(raw[i:i+2],16)/255.0 for i in (0,2,4)]
    lin=[c/12.92 if c<=0.03928 else ((c+0.055)/1.055)**2.4 for c in channels]
    return 0.2126*lin[0]+0.7152*lin[1]+0.0722*lin[2]

def _contrast(fg:str,bg:str)->float:
    """Compute WCAG contrast ratio between two hex colors."""
    l1,l2=max(_luminance(fg),_luminance(bg)),min(_luminance(fg),_luminance(bg))
    return (l1+0.05)/(l2+0.05)

def test_theme_tokens_valid_and_complete()->None:
    """Verify every color token contains valid light and dark hex values."""
    ok,msg=validate_tokens()
    assert ok is True,msg
    for key in ("bg","surface","raised","border","text","muted","accent","accent_hover","accent_pressed","secondary","success","warning","danger"):
        assert key in COLORS
    assert "Segoe UI"==FONTS["body"][0]
    assert "Consolas"==FONTS["mono"][0]

def test_theme_contrast_readable_in_both_modes()->None:
    """Verify text meets 4.5:1 and UI accent colors meet contrast thresholds."""
    for idx in (0,1):
        assert _contrast(TEXT[idx],BG[idx])>=4.5
        assert _contrast(TEXT[idx],SURFACE[idx])>=4.5
        assert _contrast(MUTED[idx],SURFACE[idx])>=4.5
        assert _contrast(ACCENT[idx],SURFACE[idx])>=4.5
        assert _contrast(SECONDARY[idx],SURFACE[idx])>=3.0
        assert _contrast(SUCCESS[idx],SURFACE[idx])>=4.5
        assert _contrast(WARNING[idx],SURFACE[idx])>=4.5
        assert _contrast(DANGER[idx],SURFACE[idx])>=4.5

def test_mode_helpers()->None:
    """Verify normalization, pick, and toggle helpers across theme modes."""
    assert THEME_MODES==("Dark","Light","System")
    assert normalize_theme_mode("light")=="Light"
    assert normalize_theme_mode("system")=="System"
    assert normalize_theme_mode("invalid")=="Dark"
    assert pick(BG,"Light")==BG[0]
    assert pick(BG,"Dark")==BG[1]
    assert toggle_mode("Dark")=="Light"
    assert toggle_mode("Light")=="Dark"

def test_settings_store_round_trip(tmp_path:Path)->None:
    """Verify JSON settings persist cleanly and recover from corruption."""
    target=tmp_path/"settings.json"
    assert load_settings(target)==DEFAULT_SETTINGS
    saved=save_settings({"theme_mode":"Light","animations_enabled":False,"sidebar_collapsed":True},target)
    assert saved is True
    loaded=load_settings(target)
    assert loaded=={"theme_mode":"Light","animations_enabled":False,"sidebar_collapsed":True}
    target.write_text("{bad json",encoding="utf-8")
    assert load_settings(target)==DEFAULT_SETTINGS
