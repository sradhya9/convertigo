"""Light and dark theme definitions with Windows system theme detection."""

from __future__ import annotations

from dataclasses import dataclass
import sys

from PySide6.QtGui import QColor


@dataclass(frozen=True)
class ThemePalette:
    """Color tokens used by QPainter radial menu, floating cards, and dialogs."""

    is_dark: bool
    ring_bg: QColor
    ring_border: QColor
    slice_bg: QColor
    slice_hover_bg: QColor
    text_primary: QColor
    text_secondary: QColor
    center_badge_bg: QColor
    center_badge_border: QColor
    shadow_color: QColor
    window_bg_hex: str
    card_bg_hex: str
    surface_subtle_hex: str
    input_bg_hex: str
    border_hex: str
    text_hex: str
    muted_text_hex: str
    accent_hex: str
    hover_bg_hex: str


LIGHT_PALETTE = ThemePalette(
    is_dark=False,
    ring_bg=QColor(250, 251, 254, 238),
    ring_border=QColor(208, 215, 226, 240),
    slice_bg=QColor(242, 245, 250, 215),
    slice_hover_bg=QColor(255, 255, 255, 252),
    text_primary=QColor(22, 27, 36),
    text_secondary=QColor(92, 102, 118),
    center_badge_bg=QColor(255, 255, 255, 244),
    center_badge_border=QColor(205, 213, 225, 240),
    shadow_color=QColor(15, 23, 42, 58),
    window_bg_hex="#F4F7FB",
    card_bg_hex="#FFFFFF",
    surface_subtle_hex="#EEF2F8",
    input_bg_hex="#F8FAFC",
    border_hex="#D6DFEC",
    text_hex="#151B26",
    muted_text_hex="#5E6B80",
    accent_hex="#2563EB",
    hover_bg_hex="#E8EFFB",
)

DARK_PALETTE = ThemePalette(
    is_dark=True,
    ring_bg=QColor(24, 28, 38, 240),
    ring_border=QColor(68, 78, 98, 230),
    slice_bg=QColor(35, 41, 55, 220),
    slice_hover_bg=QColor(48, 56, 74, 250),
    text_primary=QColor(241, 245, 252),
    text_secondary=QColor(162, 173, 192),
    center_badge_bg=QColor(28, 33, 45, 244),
    center_badge_border=QColor(74, 86, 110, 235),
    shadow_color=QColor(0, 0, 0, 125),
    window_bg_hex="#141824",
    card_bg_hex="#1B2030",
    surface_subtle_hex="#232A3E",
    input_bg_hex="#151A28",
    border_hex="#2F3952",
    text_hex="#EEF2F9",
    muted_text_hex="#9AA6BD",
    accent_hex="#3B82F6",
    hover_bg_hex="#28324A",
)


def is_windows_dark_mode() -> bool:
    """Read Windows AppsUseLightTheme setting from HKCU."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except OSError:
        return False


def resolve_palette(theme_mode: str = "system") -> ThemePalette:
    """Return LIGHT_PALETTE or DARK_PALETTE based on preference ('system', 'light', 'dark')."""
    normalized = (theme_mode or "system").lower()
    if normalized == "dark":
        return DARK_PALETTE
    if normalized == "light":
        return LIGHT_PALETTE
    return DARK_PALETTE if is_windows_dark_mode() else LIGHT_PALETTE


def adjust_hex_color(hex_color: str, factor: float = 1.12) -> str:
    """Return a slightly brighter or darker hex color for hover/pressed states."""
    c = QColor(hex_color)
    if not c.isValid():
        return hex_color
    r = max(0, min(255, int(c.red() * factor)))
    g = max(0, min(255, int(c.green() * factor)))
    b = max(0, min(255, int(c.blue() * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"
