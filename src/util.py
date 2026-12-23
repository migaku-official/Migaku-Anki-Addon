import os
from typing import Optional, List

import aqt
from aqt import colors
from aqt.qt import *
from aqt.theme import WidgetStyle, theme_manager

from .temp_storage import publish_file_atomically, temporary_workspace, tmp_path

addon_dir = os.path.dirname(__file__)
user_files_dir = os.path.join(addon_dir, "user_files")
addon_web_base = f'/_addons/{__name__.split(".")[0]}'


def addon_path(*path_parts):
    return os.path.join(addon_dir, *path_parts)


def user_path(*path_parts):
    return os.path.join(user_files_dir, *path_parts)


# assure that user_files exists
os.makedirs(user_path(), exist_ok=True)


def col_media_path(*path_parts):
    return os.path.join(aqt.mw.col.media.dir(), *path_parts)


def addon_web_uri(*path_parts):
    return addon_web_base + "/" + "/".join(path_parts)


def make_pixmap(*path_parts):
    path = addon_path("img", *path_parts)
    return QPixmap(path)


def make_icon(*path_parts):
    path = addon_path("img", *path_parts)
    return QIcon(path)


def default_icon():
    return make_icon("migaku_mark.svg")


def show_info(
    text: str, title: str = "Migaku", parent: Optional[QWidget] = None
) -> int:
    return show_msg_box(text, title, parent, QMessageBox.Icon.Information)


def show_warning(
    text: str, title: str = "Migaku", parent: Optional[QWidget] = None
) -> int:
    return show_msg_box(text, title, parent, QMessageBox.Icon.Warning)


def show_critical(
    text: str, title: str = "Migaku", parent: Optional[QWidget] = None
) -> int:
    return show_msg_box(text, title, parent, QMessageBox.Icon.Critical)


def show_question(
    text: str, title: str = "Migaku", parent: Optional[QWidget] = None
) -> int:
    return show_msg_box(
        text,
        title,
        parent,
        QMessageBox.Question,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )


def show_msg_box(
    text: str,
    title: str = "Migaku",
    parent: Optional[QWidget] = None,
    icon: QMessageBox.Icon = QMessageBox.Icon.NoIcon,
    buttons: Optional[List[QMessageBox.StandardButton]] = None,
) -> int:
    if parent is None:
        parent = aqt.mw.app.activeWindow() or aqt.mw

    mb = QMessageBox(parent)
    mb.setText(text)
    mb.setIcon(icon)
    mb.setWindowTitle(title)
    mb.setWindowIcon(default_icon())

    if buttons:
        default = None
        for btn in buttons:
            mb_btn = mb.addButton(btn)
            if not default:
                default = mb_btn
        mb.setDefaultButton(default)
    else:
        mb_btn = mb.addButton(QMessageBox.StandardButton.Ok)
        mb_btn.setDefault(True)

    return mb.exec()


def open_browser(text: str):
    browser = aqt.dialogs.open("Browser", aqt.mw)

    browser.form.searchEdit.lineEdit().setText(text)
    browser.onSearchActivated()
    # For newer Anki versions:
    #   aqt.dialogs.open('Browser', aqt.mw, search=(text,))

    raise_window(browser)


def raise_window(window: QWidget):
    window.setWindowState(
        (window.windowState() & ~Qt.WindowState.WindowMinimized)
        | Qt.WindowState.WindowActive
    )
    window.raise_()
    window.activateWindow()


# The ports the add-on can listen on, in the order it tries them. The Migaku apps have to look for Anki on the same ones.
PORTS = (44432, 34432, 24432)


def style_list_checkboxes(items: QListWidget):
    """
    Gives the checkboxes of a list a border that can be seen in dark mode, and a size that fits the list's rows.
    Anki's own widget style only covers checkboxes outside of lists.
    """
    if aqt.mw.pm.get_widget_style() != WidgetStyle.ANKI:
        return
    items.setStyleSheet(
        f"""
    QListView::indicator {{
        border: 1px solid {theme_manager.var(colors.FG_SUBTLE)};
        border-radius: 3px;
        background: {theme_manager.var(colors.CANVAS_ELEVATED)};
        width: 10px;
        height: 10px;
    }}
    QListView::indicator:checked {{
        image: url({theme_manager.themed_icon("mdi:check")});
    }}
    QListView::indicator:checked:disabled {{
        image: url({theme_manager.themed_icon("mdi:check-FG_DISABLED")});
    }}
        """
    )
