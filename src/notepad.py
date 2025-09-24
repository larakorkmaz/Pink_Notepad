# Lara Notepad Pro (PyQt5)
# -----------------------------------------------------------
# Full, from-scratch version (single file)
# Features:
# - Multi‑tab editor (each file in a tab)
# - Line numbers (gutter)
# - Markdown preview pane (toggle). Optional: `pip install markdown`
# - Auto‑save (interval) & external file auto‑reload (with prompt)
# - Cute "💕 Cute" theme with heart accents + Light/Dark/Pink
# - Recent Files, Find/Replace, Zoom, Word Wrap, Drag & Drop, Close-guard
#
# Pack to EXE:
#   pyinstaller --onefile --noconsole --icon=icon.ico main.py
# -----------------------------------------------------------

import os
import sys
from typing import Optional

# --- Robustness env flags (set before QApplication) ---
import os as _os
_os.environ.setdefault("QT_OPENGL", "software")
_os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "0")

from PyQt5.QtCore import Qt, QSettings, QRect, QSize, QFileSystemWatcher, QTimer
from PyQt5.QtGui import QIcon, QTextOption, QPainter, QColor, QFont, QTextDocument, QTextCursor
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QFileDialog, QMessageBox, QStatusBar, QLabel,
    QDialog, QGridLayout, QLineEdit, QPushButton, QCheckBox, QMenu, QAction,
    QWidget, QHBoxLayout, QSplitter, QTabWidget, QPlainTextEdit, QSizePolicy,
    QTextBrowser
)

# Optional Markdown support
try:
    import markdown  # type: ignore
except Exception:
    markdown = None

APP_ORG = "LaraKorkmaz"
APP_NAME = "LaraNotepadPro"
MAX_RECENTS = 8
DEFAULT_FONT_SIZE = 12


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, rel)


# ------------------ Find/Replace ------------------
class FindReplaceDialog(QDialog):
    def __init__(self, parent: QMainWindow):
        super().__init__(parent)
        self.setWindowTitle("Find / Replace")
        self.setModal(False)
        self.resize(420, 160)

        self.findEdit = QLineEdit()
        self.replaceEdit = QLineEdit()
        self.caseCheck = QCheckBox("Case sensitive")

        self.btnFindNext = QPushButton("Find Next")
        self.btnFindPrev = QPushButton("Find Previous")
        self.btnReplace = QPushButton("Replace")
        self.btnReplaceAll = QPushButton("Replace All")

        lay = QGridLayout(self)
        lay.addWidget(QLabel("Find:"), 0, 0)
        lay.addWidget(self.findEdit, 0, 1, 1, 3)
        lay.addWidget(QLabel("Replace:"), 1, 0)
        lay.addWidget(self.replaceEdit, 1, 1, 1, 3)
        lay.addWidget(self.caseCheck, 2, 0, 1, 4)
        lay.addWidget(self.btnFindPrev, 3, 0)
        lay.addWidget(self.btnFindNext, 3, 1)
        lay.addWidget(self.btnReplace, 3, 2)
        lay.addWidget(self.btnReplaceAll, 3, 3)

        self.btnFindNext.clicked.connect(self._find_next)
        self.btnFindPrev.clicked.connect(self._find_prev)
        self.btnReplace.clicked.connect(self._replace_one)
        self.btnReplaceAll.clicked.connect(self._replace_all)

    def _flags(self):
        flags = QTextDocument.FindFlags()
        if self.caseCheck.isChecked():
            flags |= QTextDocument.FindCaseSensitively
        return flags

    def _find_text(self, forward=True):
        text = self.findEdit.text()
        if not text:
            return
        flags = self._flags()
        if not forward:
            flags |= QTextDocument.FindBackward
        editor = self.parent().current_editor()
        if not editor:
            return
        found = editor.find(text, flags)
        if not found:
            cur = editor.textCursor()
            cur.movePosition(QTextCursor.Start if forward else QTextCursor.End)
            editor.setTextCursor(cur)
            editor.find(text, flags)

    def _find_next(self):
        self._find_text(True)

    def _find_prev(self):
        self._find_text(False)

    def _replace_one(self):
        editor = self.parent().current_editor()
        if not editor:
            return
        cursor = editor.textCursor()
        find_text = self.findEdit.text()
        replace_text = self.replaceEdit.text()
        if cursor.hasSelection() and cursor.selectedText() == find_text:
            cursor.insertText(replace_text)
        self._find_text(True)

    def _replace_all(self):
        editor = self.parent().current_editor()
        if not editor:
            return
        find_text = self.findEdit.text()
        replace_text = self.replaceEdit.text()
        if not find_text:
            return
        content = editor.toPlainText()
        new_content = content.replace(find_text, replace_text)
        editor.setPlainText(new_content)

# ------------------ Line Number Gutter ------------------
class LineNumberArea(QWidget):
    def __init__(self, editor: 'EditorWidget'):
        super().__init__(editor)
        self.editor = editor
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)

# ------------------ Editor Widget (one tab) ------------------
class EditorWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.path: Optional[str] = None
        self.last_disk_mtime: Optional[float] = None
        self._auto_save_enabled = False

        # Safe Mode (disable fancy features to isolate crashes)
        self.safe_mode = ("--safe" in sys.argv)

        self.editor = QPlainTextEdit()
        self.editor.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        font = QFont("Consolas")
        font.setPointSize(DEFAULT_FONT_SIZE)
        self.editor.setFont(font)

        # Line numbers
        if not self.safe_mode:
            self.lineNumberArea = LineNumberArea(self)
            self.editor.blockCountChanged.connect(self._update_line_number_area_width)
            self.editor.updateRequest.connect(self._update_line_number_area)
            self._update_line_number_area_width()
        else:
            self.lineNumberArea = None

        # Markdown preview
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(True)
        self.preview.setStyleSheet("background: #fff; border-left: 1px solid #ddd;")
        self.preview_visible = False

        self.splitter = QSplitter()
        self.splitter.addWidget(self.editor)
        self.splitter.addWidget(self.preview)
        self.preview.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        # Signals
        self.editor.textChanged.connect(self._maybe_render_markdown)

        # File watcher (external changes)
        self.watcher = QFileSystemWatcher()
        self.watcher.fileChanged.connect(self._on_file_changed_externally)

        # Auto-save timer
        self.auto_timer = QTimer(self)
        self.auto_timer.setInterval(60000)  # 60s
        self.auto_timer.timeout.connect(self.auto_save_if_needed)

    # ---------- Line numbers helpers ----------
    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.editor.blockCount()))))
        space = 3 + self.editor.fontMetrics().horizontalAdvance('9') * digits
        return space + 6

    def _update_line_number_area_width(self):
        if self.lineNumberArea:
            self.editor.setViewportMargins(self.line_number_area_width(), 0, 0, 0)
        else:
            self.editor.setViewportMargins(0, 0, 0, 0)

    def _update_line_number_area(self, rect, dy):
        if not self.lineNumberArea:
            return
        if dy:
            self.lineNumberArea.scroll(0, dy)
        else:
            self.lineNumberArea.update(0, rect.y(), self.lineNumberArea.width(), rect.height())
        if rect.contains(self.editor.viewport().rect()):
            self._update_line_number_area_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.lineNumberArea:
            cr = self.editor.contentsRect()
            self.lineNumberArea.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event):
        if not self.lineNumberArea:
            return
        painter = QPainter(self.lineNumberArea)
        painter.fillRect(event.rect(), QColor(245, 245, 245))

        block = self.editor.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = int(self.editor.blockBoundingGeometry(block).translated(self.editor.contentOffset()).top())
        height = int(self.editor.blockBoundingRect(block).height())
        bottom = top + height

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(blockNumber + 1)
                painter.setPen(QColor(150, 150, 150))
                fm = self.editor.fontMetrics()
                x = self.lineNumberArea.width() - fm.horizontalAdvance(number) - 6
                painter.drawText(x, bottom - fm.descent(), number)
            block = block.next()
            blockNumber += 1
            top = bottom
            if not block.isValid():
                break
            height = int(self.editor.blockBoundingRect(block).height())
            bottom = top + height

    # ---------- Markdown preview ----------
    def set_preview_visible(self, visible: bool):
        self.preview_visible = visible
        self.preview.setVisible(visible)
        if visible:
            self._maybe_render_markdown()

    def _maybe_render_markdown(self):
        if not self.preview_visible:
            return
        text = self.editor.toPlainText()
        if markdown:
            try:
                html = markdown.markdown(text, extensions=['fenced_code', 'tables'])
            except Exception:
                html = f"<pre>{text}</pre>"
        else:
            html = (
                "<div style='padding:12px;font-family:Inter,Segoe UI,Arial;'>"
                "<p><b>Markdown package not installed.</b><br>"
                "Run: <code>pip install markdown</code></p><hr><pre>" +
                (text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')) +
                "</pre></div>"
            )
        self.preview.setHtml(html)

    # ---------- Files ----------
    def load_from_path(self, path: str) -> bool:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                text = f.read()
        except Exception as e:
            QMessageBox.critical(self, "Open Failed", f"Could not open file:\n{e}")
            return False
        self.editor.setPlainText(text)
        self.path = path
        self._update_mtime()
        self._watch_path()
        self.editor.document().setModified(False)
        return True

    def save_to_path(self, path: Optional[str] = None) -> bool:
        if path is not None:
            self.path = path
        if not self.path:
            return False
        try:
            with open(self.path, 'w', encoding='utf-8') as f:
                f.write(self.editor.toPlainText())
        except Exception as e:
            QMessageBox.critical(self, "Save Failed", f"Could not save file:\n{e}")
            return False
        self._update_mtime()
        self.editor.document().setModified(False)
        return True

    def _update_mtime(self):
        try:
            self.last_disk_mtime = os.path.getmtime(self.path) if self.path else None
        except Exception:
            self.last_disk_mtime = None

    def _watch_path(self):
        self.watcher.removePaths(self.watcher.files())
        if self.path and os.path.exists(self.path):
            self.watcher.addPath(self.path)

    def _on_file_changed_externally(self, changed_path):
        if not self.path or changed_path != self.path:
            return
        try:
            mtime = os.path.getmtime(self.path)
        except Exception:
            return
        if self.last_disk_mtime and mtime != self.last_disk_mtime:
            if not self.editor.document().isModified():
                self.load_from_path(self.path)
            else:
                res = QMessageBox.question(self, "File Changed",
                    "The file was modified on disk. Reload and lose unsaved changes?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if res == QMessageBox.Yes:
                    self.load_from_path(self.path)

    # ---------- Auto‑save ----------
    def set_auto_save(self, enabled: bool, interval_ms: int = 60000):
        self._auto_save_enabled = enabled
        if enabled:
            self.auto_timer.setInterval(interval_ms)
            self.auto_timer.start()
        else:
            self.auto_timer.stop()

    def auto_save_if_needed(self):
        if self._auto_save_enabled and self.path and self.editor.document().isModified():
            self.save_to_path(self.path)

# ------------------ Main Window with Tabs ------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("💕 Lara Notepad Pro")
        self.resize(1100, 720)
        self.setAcceptDrops(True)

        self.settings = QSettings(APP_ORG, APP_NAME)
        self.findDialog = FindReplaceDialog(self)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tabs)
        self.new_tab()

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.lblPos = QLabel("Ln 1, Col 1")
        self.lblEnc = QLabel("UTF-8")
        self.lblMod = QLabel("")
        for w in (self.lblPos, self.lblEnc, self.lblMod):
            self.status.addPermanentWidget(w)

        # Menus
        self._build_actions()
        self._build_menus()
        self._apply_theme("Cute")

    # -------- Tabs --------
    def new_tab(self, path: Optional[str] = None, content: Optional[str] = None) -> int:
        w = EditorWidget()
        if content is not None:
            w.editor.setPlainText(content)
        if path:
            if not w.load_from_path(path):
                return -1
        w.editor.cursorPositionChanged.connect(self._update_cursor_pos)
        w.editor.textChanged.connect(self._on_text_changed)
        idx = self.tabs.addTab(w, os.path.basename(path) if path else "(untitled)")
        self.tabs.setCurrentIndex(idx)
        return idx

    def current_widget(self) -> Optional[EditorWidget]:
        w = self.tabs.currentWidget()
        return w if isinstance(w, EditorWidget) else None

    def current_editor(self) -> Optional[QPlainTextEdit]:
        w = self.current_widget()
        return w.editor if w else None

    def close_tab(self, index: int):
        w = self.tabs.widget(index)
        if isinstance(w, EditorWidget):
            if not self._maybe_save_editor(w):
                return
        self.tabs.removeTab(index)
        if self.tabs.count() == 0:
            self.new_tab()

    def _on_tab_changed(self, _index: int):
        self._update_title()
        self._update_cursor_pos()

    # -------- Menus & Actions --------
    def _build_actions(self):
        # File
        self.actNew = QAction("&New", self, triggered=self.file_new, shortcut="Ctrl+N")
        self.actOpen = QAction("&Open…", self, triggered=self.file_open, shortcut="Ctrl+O")
        self.actSave = QAction("&Save", self, triggered=self.file_save, shortcut="Ctrl+S")
        self.actSaveAs = QAction("Save &As…", self, triggered=self.file_save_as, shortcut="Ctrl+Shift+S")
        self.recentMenu = QMenu("Recent Files", self)
        self._rebuild_recent_menu()
        self.actExit = QAction("E&xit", self, triggered=self.close, shortcut="Ctrl+Q")

        # Edit
        self.actUndo = QAction("Undo", self, triggered=lambda: self.current_editor() and self.current_editor().undo(), shortcut="Ctrl+Z")
        self.actRedo = QAction("Redo", self, triggered=lambda: self.current_editor() and self.current_editor().redo(), shortcut="Ctrl+Y")
        self.actCut = QAction("Cut", self, triggered=lambda: self.current_editor() and self.current_editor().cut(), shortcut="Ctrl+X")
        self.actCopy = QAction("Copy", self, triggered=lambda: self.current_editor() and self.current_editor().copy(), shortcut="Ctrl+C")
        self.actPaste = QAction("Paste", self, triggered=lambda: self.current_editor() and self.current_editor().paste(), shortcut="Ctrl+V")
        self.actSelectAll = QAction("Select All", self, triggered=lambda: self.current_editor() and self.current_editor().selectAll(), shortcut="Ctrl+A")
        self.actFind = QAction("Find / Replace…", self, triggered=self._open_find_dialog, shortcut="Ctrl+F")

        # View
        self.actWrap = QAction("Toggle Word Wrap", self, checkable=True)
        self.actWrap.setChecked(True)
        self.actWrap.triggered.connect(self._toggle_wrap)
        self.actZoomIn = QAction("Zoom In", self, triggered=lambda: self.current_editor() and self.current_editor().zoomIn(1), shortcut="Ctrl++")
        self.actZoomOut = QAction("Zoom Out", self, triggered=lambda: self.current_editor() and self.current_editor().zoomOut(1), shortcut="Ctrl+-")
        self.actZoomReset = QAction("Reset Zoom", self, triggered=self._zoom_reset, shortcut="Ctrl+0")
        self.actPreview = QAction("Markdown Preview", self, checkable=True, checked=False)
        self.actPreview.triggered.connect(self._toggle_preview)

        # Themes
        self.actThemeLight = QAction("Light", self, checkable=True)
        self.actThemeDark = QAction("Dark", self, checkable=True)
        self.actThemePink = QAction("Pink", self, checkable=True)
        self.actThemeCute = QAction("Cute", self, checkable=True)
        self.themeGroup = [self.actThemeLight, self.actThemeDark, self.actThemePink, self.actThemeCute]
        for a in self.themeGroup:
            a.triggered.connect(lambda _=False, name=a.text(): self._apply_theme(name))
        self.actThemeCute.setChecked(True)

        # Auto-save
        self.actAutoSave = QAction("Auto‑save (60s)", self, checkable=True, checked=False)
        self.actAutoSave.triggered.connect(self._toggle_autosave)

        # About
        self.actAbout = QAction("About 💕", self, triggered=self._about)

    def _build_menus(self):
        mb = self.menuBar()
        mFile = mb.addMenu("&File")
        mFile.addAction(self.actNew)
        mFile.addAction(self.actOpen)
        mFile.addAction(self.actSave)
        mFile.addAction(self.actSaveAs)
        mFile.addMenu(self.recentMenu)
        mFile.addSeparator()
        mFile.addAction(self.actExit)

        mEdit = mb.addMenu("&Edit")
        mEdit.addAction(self.actUndo)
        mEdit.addAction(self.actRedo)
        mEdit.addSeparator()
        mEdit.addAction(self.actCut)
        mEdit.addAction(self.actCopy)
        mEdit.addAction(self.actPaste)
        mEdit.addSeparator()
        mEdit.addAction(self.actSelectAll)
        mEdit.addSeparator()
        mEdit.addAction(self.actFind)

        mView = mb.addMenu("&View")
        mView.addAction(self.actWrap)
        mView.addSeparator()
        mView.addAction(self.actPreview)
        mView.addSeparator()
        mView.addAction(self.actZoomIn)
        mView.addAction(self.actZoomOut)
        mView.addAction(self.actZoomReset)

        mTheme = mb.addMenu("&Theme")
        mTheme.addActions(self.themeGroup)

        mTools = mb.addMenu("&Tools")
        mTools.addAction(self.actAutoSave)

        mHelp = mb.addMenu("&Help")
        mHelp.addAction(self.actAbout)

    # -------- File ops --------
    def file_new(self):
        if not self._maybe_save_current():
            return
        self.new_tab()

    def file_open(self, path: Optional[str] = None):
        if not self._maybe_save_current():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open File", "", "Text Files (*.txt *.md);;All Files (*.*)")
        if not path:
            return
        idx = self.new_tab(path=path)
        if idx != -1:
            self._add_to_recent(path)

    def file_save(self):
        w = self.current_widget()
        if not w:
            return False
        if not w.path:
            return self.file_save_as()
        ok = w.save_to_path(w.path)
        if ok:
            self._update_title()
        return ok

    def file_save_as(self):
        w = self.current_widget()
        if not w:
            return False
        suggested = w.path or "untitled.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Save As", suggested, "Text Files (*.txt *.md);;All Files (*.*)")
        if not path:
            return False
        ok = w.save_to_path(path)
        if ok:
            self._add_to_recent(path)
            self._update_title()
            idx = self.tabs.currentIndex()
            self.tabs.setTabText(idx, os.path.basename(path))
        return ok

    # -------- Helpers --------
    def _maybe_save_current(self) -> bool:
        w = self.current_widget()
        if not w:
            return True
        return self._maybe_save_editor(w)

    def _maybe_save_editor(self, w: EditorWidget) -> bool:
        if not w.editor.document().isModified():
            return True
        m = QMessageBox(self)
        m.setIcon(QMessageBox.Warning)
        m.setWindowTitle("Save changes?")
        m.setText("The document has been modified.")
        m.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        m.setDefaultButton(QMessageBox.Save)
        res = m.exec_()
        if res == QMessageBox.Save:
            if not w.path:
                return self.file_save_as()
            return w.save_to_path(w.path)
        elif res == QMessageBox.Discard:
            return True
        return False

    def _rebuild_recent_menu(self):
        self.recentMenu.clear()
        recents = self._recent_files()
        if not recents:
            act = QAction("(No Recent Files)", self); act.setEnabled(False)
            self.recentMenu.addAction(act)
        else:
            for path in recents:
                a = QAction(path, self)
                a.triggered.connect(lambda _=False, p=path: self.file_open(p))
                self.recentMenu.addAction(a)
            self.recentMenu.addSeparator()
            clearAct = QAction("Clear Recent Files", self, triggered=self._clear_recents)
            self.recentMenu.addAction(clearAct)

    def _recent_files(self):
        return self.settings.value("recent", [], type=list)

    def _add_to_recent(self, path: str):
        recents = [p for p in self._recent_files() if p != path]
        recents.insert(0, path)
        recents = recents[:MAX_RECENTS]
        self.settings.setValue("recent", recents)
        self._rebuild_recent_menu()

    def _clear_recents(self):
        self.settings.setValue("recent", [])
        self._rebuild_recent_menu()

    # -------- View & Theme --------
    def _toggle_wrap(self, checked):
        ed = self.current_editor()
        if not ed:
            return
        mode = QTextOption.WrapAtWordBoundaryOrAnywhere if checked else QTextOption.NoWrap
        ed.setWordWrapMode(mode)

    def _toggle_preview(self, checked):
        w = self.current_widget()
        if w:
            w.set_preview_visible(checked)

    def _zoom_reset(self):
        ed = self.current_editor()
        if not ed:
            return
        f = ed.font()
        f.setPointSize(DEFAULT_FONT_SIZE)
        ed.setFont(f)

    def _apply_theme(self, name: str):
        for a in self.themeGroup:
            a.setChecked(a.text() == name)
        if name == "Dark":
            ss = (
                "QMainWindow { background: #121212; }\n"
                "QPlainTextEdit { background: #1e1e1e; color: #e6e6e6; border: 1px solid #333; }\n"
                "QMenuBar, QMenu { background: #1a1a1a; color: #e6e6e6; }\n"
                "QStatusBar { background: #1a1a1a; color: #ccc; }"
            )
        elif name == "Pink":
            ss = (
                "QMainWindow { background: #3b2237; }\n"
                "QPlainTextEdit { background: #f2e9e4; color: #22223b; border: 1px solid #b56576; }\n"
                "QMenuBar, QMenu { background: #f7cad0; color: #2b2d42; }\n"
                "QStatusBar { background: #f7cad0; color: #2b2d42; }"
            )
        elif name == "Cute":
            ss = (
                "QMainWindow { background: #ffeef4; }\n"
                "QPlainTextEdit { background: #fffafa; color: #3a2e39; border: 1px solid #ffc3d6; }\n"
                "QMenuBar, QMenu { background: #ffd9e8; color: #3a2e39; }\n"
                "QStatusBar { background: #ffd9e8; color: #3a2e39; }\n"
                "QTabBar::tab { padding:6px 12px; margin:2px; border-radius:10px; background:#ffcfe1; }\n"
                "QTabBar::tab:selected { background:#ffb3cf; }\n"
                "QSplitter::handle { background:#ffc3d6; }"
            )
        else:  # Light
            ss = (
                "QMainWindow { background: #f7f7f7; }\n"
                "QPlainTextEdit { background: #ffffff; color: #222; border: 1px solid #ddd; }\n"
                "QMenuBar, QMenu { background: #f0f0f0; color: #222; }\n"
                "QStatusBar { background: #f0f0f0; color: #333; }"
            )
        self.setStyleSheet(ss)
        self._update_title()

    # -------- Status/Title --------
    def _on_text_changed(self):
        ed = self.current_editor()
        if not ed:
            return
        self.lblMod.setText("*" if ed.document().isModified() else "")
        self._update_title()

    def _update_title(self):
        w = self.current_widget()
        path = w.path if w and w.path else "(untitled)"
        name = os.path.basename(path)
        star = "*" if w and w.editor.document().isModified() else ""
        self.setWindowTitle(f"{star}💕 {name} - Lara Notepad Pro")
        idx = self.tabs.currentIndex()
        if idx >= 0:
            self.tabs.setTabText(idx, (star + name))

    def _update_cursor_pos(self):
        ed = self.current_editor()
        if not ed or not hasattr(self, "lblPos"):
            return
        cur = ed.textCursor()
        self.lblPos.setText(f"Ln {cur.blockNumber()+1}, Col {cur.columnNumber()+1}")


    def _open_find_dialog(self):
        self.findDialog.show(); self.findDialog.raise_(); self.findDialog.activateWindow()

    # -------- Autosave --------
    def _toggle_autosave(self, checked):
        w = self.current_widget()
        if w:
            w.set_auto_save(checked, interval_ms=60000)
            self.status.showMessage("Auto‑save on (60s)" if checked else "Auto‑save off", 3000)

    # -------- DnD / Close --------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.file_open(path)

    def closeEvent(self, e):
        # Ask for each tab
        for i in range(self.tabs.count()-1, -1, -1):
            self.tabs.setCurrentIndex(i)
            if not self._maybe_save_current():
                e.ignore(); return
        e.accept()

    # -------- About --------
    def _about(self):
        QMessageBox.information(self, "About Lara Notepad Pro",
            "<h3>💕 Lara Notepad Pro</h3>"
            "<p>Multi‑tab notepad with line numbers, Markdown preview, auto‑save, and Cute theme.</p>"
            "<p><b>Tip:</b> For live Markdown, install <code>markdown</code>:\n"
            "<code>pip install markdown</code></p>")

# ------------------ App bootstrap ------------------

def main():
    # High-DPI safe attributes (must set before QApplication instance)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setOrganizationName(APP_ORG)
    app.setApplicationName(APP_NAME)
    if os.path.exists("icon.ico"):
        app.setWindowIcon(QIcon("icon.ico"))
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
    
