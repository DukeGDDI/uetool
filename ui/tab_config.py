"""Config tab: edits uetool.toml / uetool.local.toml, plus keychain secrets."""
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import keychain
from .configstore import BASE, LOCAL, STEAM_APPS, ProjectConfig, steam_field
from .context import Context
from .widgets import muted, set_role

BUILD_CONFIGS = ["Shipping", "Development", "DebugGame", "Test"]
APP_TITLES = {"main": "Steam: main (store app)", "demo": "Steam: demo", "playtest": "Steam: playtest"}


class SecretRow(QWidget):
    """Write-only password box backed by the keychain."""

    def __init__(self, kind: str, ctx: Context, account_of):
        super().__init__()
        self.kind, self.ctx, self.account_of = kind, ctx, account_of
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.Password)
        self.save_btn = QPushButton("Save to keychain")
        self.clear_btn = QPushButton("Remove")
        self.status = muted()
        row.addWidget(self.edit, 1)
        row.addWidget(self.save_btn)
        row.addWidget(self.clear_btn)
        self.save_btn.clicked.connect(self.save)
        self.clear_btn.clicked.connect(self.clear)
        self.edit.textChanged.connect(self.update_state)

    def update_state(self):
        acct = self.account_of()
        ok = keychain.available()
        stored = bool(acct) and ok and keychain.has(self.kind, acct)
        self.edit.setPlaceholderText("Stored in your OS keychain" if stored else
                                     ("Not set" if ok else "No keychain available"))
        self.edit.setEnabled(ok and bool(acct) and self.isEnabled())
        self.save_btn.setEnabled(bool(self.edit.text()) and bool(acct) and ok)
        self.clear_btn.setEnabled(stored)
        self.status.setText("" if acct else "Enter the account name first.")

    def save(self):
        keychain.set(self.kind, self.account_of(), self.edit.text())
        self.edit.clear()
        self.update_state()
        self.ctx.config_changed.emit()

    def clear(self):
        keychain.delete(self.kind, self.account_of())
        self.update_state()
        self.ctx.config_changed.emit()


class ConfigTab(QWidget):
    APPLE = ("apple_id", "team_id", "signing_identity")

    def __init__(self, ctx: Context):
        super().__init__()
        self.ctx = ctx
        self.edits: dict[str, QLineEdit | QComboBox] = {}
        self.msgs: dict[str, QLabel] = {}
        self._loading = False

        page = QWidget()
        outer = QVBoxLayout(page)

        shared = QGroupBox(f"{BASE} (committed)")
        f1 = QFormLayout(shared)
        self._add(f1, "build_config", "Build configuration", combo=True)
        self._add(f1, "stage_dir", "Stage directory")
        self.legacy_note = QLabel("uetool.toml still uses the old flat [steam] app_id layout, which the "
                                  "CLI refuses. Move the ids into the per-app tables below and delete "
                                  "the old keys.")
        self.legacy_note.setProperty("role", "err-box")
        self.legacy_note.setWordWrap(True)
        f1.addRow(self.legacy_note)
        outer.addWidget(shared)

        # One box per Steam app; any of them may be left empty.
        for app in STEAM_APPS:
            box = QGroupBox(f"{APP_TITLES[app]} — {BASE}")
            fa = QFormLayout(box)
            self._add(fa, steam_field(app, "app_id"), "App id")
            self._add(fa, steam_field(app, "depot_win_id"), "Windows depot id")
            self._add(fa, steam_field(app, "depot_mac_id"), "macOS depot id")
            fa.addRow(muted(f"Leave empty if this project has no {app} app."))
            outer.addWidget(box)

        # Epic Games Store: committed non-secret ids + a keychain secret.
        epic = QGroupBox(f"Epic Games Store — {BASE}")
        fe = QFormLayout(epic)
        self._add(fe, "epic_org_id", "Organization id")
        self._add(fe, "epic_product_id", "Product id")
        self._add(fe, "epic_artifact_id", "Artifact id")
        self._add(fe, "epic_client_id", "BPT Client id")
        self.epic_pw = SecretRow("epic", ctx, lambda: self.value("epic_client_id"))
        fe.addRow("BPT Client Secret", self.epic_pw)
        fe.addRow(muted("Leave empty if this project has no Epic target. The secret is never "
                        "written here; BuildPatchTool is located via the Epic SDK folder below."))
        outer.addWidget(epic)

        # Mac App Store: committed non-secret ids/paths; the .p8 is a file altool reads (no SecretRow).
        mas = QGroupBox(f"Mac App Store — {BASE}")
        fm = QFormLayout(mas)
        self._add(fm, "appstore_bundle_id", "Bundle id")
        self._add(fm, "appstore_app_sku", "App SKU")
        self._add(fm, "appstore_app_apple_id", "App Store app id (adamId)")
        self._add(fm, "appstore_team_id", "Team id (defaults to Apple team)")
        self._add(fm, "appstore_app_identity", "App signing identity")
        self._add(fm, "appstore_installer_identity", "Installer signing identity")
        self._add(fm, "appstore_provision_path", "Provisioning profile", pick_file=True)
        self._add(fm, "appstore_entitlements_path", "Entitlements plist (optional)", pick_file=True)
        self._add(fm, "appstore_asc_key_id", "ASC API key id")
        self._add(fm, "appstore_asc_issuer_id", "ASC issuer id")
        self._add(fm, "appstore_api_key_path", ".p8 key path (optional)", pick_file=True)
        fm.addRow(muted("macOS only. Leave empty if not shipping to the Mac App Store. The App "
                        "Store Connect key (.p8) is read by Apple's altool from "
                        "~/.appstoreconnect/private_keys — uetool never reads it."))
        outer.addWidget(mas)
        self.mas_box = mas

        local = QGroupBox(f"{LOCAL} (this machine only)")
        f2 = QFormLayout(local)
        self._add(f2, "ue_root", "Unreal Engine root (fallback)", browse=True)
        f2.addRow(muted("Usually empty: uetool builds with the engine the .uproject's EngineAssociation "
                        "names (5.7 → …/Epic Games/UE_5.7), so each branch uses its own engine. Set "
                        "this only for a source-built engine or when that version isn't installed."))
        self._add(f2, "steam_user", "Steam build account")
        self.steam_pw = SecretRow("steam", ctx, lambda: self.value("steam_user"))
        f2.addRow("Steam password", self.steam_pw)
        self._add(f2, "apple_id", "Apple ID (macOS)")
        self._add(f2, "team_id", "Apple team ID (macOS)")
        self._add(f2, "signing_identity", "Signing identity (macOS)")
        self.apple_pw = SecretRow("apple", ctx, lambda: self.value("apple_id"))
        f2.addRow("App-specific password (macOS)", self.apple_pw)
        self.apple_note = muted("Apple notarization settings apply to macOS builds only.")
        f2.addRow(self.apple_note)
        outer.addWidget(local)

        machine = QGroupBox("This machine (UI setting, passed to every run)")
        f4 = QFormLayout(machine)
        row = QHBoxLayout()
        self.sdk = QLineEdit()
        self.sdk.setPlaceholderText("UETOOL_STEAM_SDK: folder containing steamcmd")
        self.sdk.editingFinished.connect(lambda: self._set_sdk(self.sdk.text()))
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse_sdk)
        row.addWidget(self.sdk, 1)
        row.addWidget(b)
        f4.addRow("Steam SDK folder", row)
        erow = QHBoxLayout()
        self.esdk = QLineEdit()
        self.esdk.setPlaceholderText("UETOOL_EPIC_SDK: folder containing BuildPatchTool")
        self.esdk.editingFinished.connect(lambda: self._set_epic_sdk(self.esdk.text()))
        eb = QPushButton("Browse…")
        eb.clicked.connect(self._browse_epic_sdk)
        erow.addWidget(self.esdk, 1)
        erow.addWidget(eb)
        f4.addRow("Epic SDK folder", erow)
        outer.addWidget(machine)

        btns = QHBoxLayout()
        self.revert_btn = QPushButton("Revert")
        self.save_btn = QPushButton("Save")
        self.save_btn.setProperty("role", "primary")
        self.status = muted("Comments in the files are preserved. Passwords never touch these files.")
        self.revert_btn.clicked.connect(self.revert)
        self.save_btn.clicked.connect(self.save)
        btns.addWidget(self.revert_btn)
        btns.addWidget(self.save_btn)
        btns.addWidget(self.status, 1)
        outer.addLayout(btns)
        outer.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(page)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll)

        ctx.project_changed.connect(self.load)
        ctx.config_changed.connect(self._on_external_change)
        ctx.run_state_changed.connect(lambda _: self.update_state())
        ctx.goto_tab.connect(self._focus)
        self.load()

    # -- construction helpers ----------------------------------------------
    def _add(self, form: QFormLayout, name: str, label: str, combo=False, browse=False,
             pick_file=False):
        if combo:
            w = QComboBox()
            w.setEditable(True)
            w.addItems(BUILD_CONFIGS)
            w.currentTextChanged.connect(lambda t, n=name: self._edited(n, t))
        else:
            w = QLineEdit()
            w.textChanged.connect(lambda t, n=name: self._edited(n, t))
        self.edits[name] = w
        msg = QLabel()
        msg.setWordWrap(True)
        self.msgs[name] = msg
        box = QVBoxLayout()
        box.setSpacing(2)
        if browse or pick_file:
            r = QHBoxLayout()
            r.addWidget(w, 1)
            b = QPushButton("Browse…")
            b.clicked.connect(lambda *_: self._browse(name, pick_file))
            r.addWidget(b)
            box.addLayout(r)
        else:
            box.addWidget(w)
        box.addWidget(msg)
        form.addRow(label, box)

    def value(self, name: str) -> str:
        w = self.edits[name]
        return (w.currentText() if isinstance(w, QComboBox) else w.text()).strip()

    # -- state -------------------------------------------------------------
    def load(self):
        cfg = self.ctx.cfg
        self._loading = True
        for name, w in self.edits.items():
            v = cfg.get(name) if cfg else ""
            if isinstance(w, QComboBox):
                w.setCurrentText(v)
            else:
                w.setText(v)
        self.sdk.setText(self.ctx.steam_sdk)
        self.esdk.setText(self.ctx.epic_sdk)
        self._loading = False
        self.update_state()

    def _on_external_change(self):
        # A Setup-tab fix or secret change happened; reflect it without losing typing.
        if self.ctx.cfg and not self.ctx.cfg.dirty:
            self.load()
        else:
            self.update_state()

    def _edited(self, name: str, text: str):
        if self._loading or not self.ctx.cfg:
            return
        self.ctx.cfg.set(name, text)
        self.update_state()

    def update_state(self):
        cfg: ProjectConfig | None = self.ctx.cfg
        enabled = cfg is not None and not self.ctx.running
        problems = cfg.problems() if cfg else {}
        for name, w in self.edits.items():
            w.setEnabled(enabled)
            lvl, text = problems.get(name, ("", ""))
            w.setProperty("invalid", lvl == "error" or lvl == "warn")
            w.style().unpolish(w)
            w.style().polish(w)
            msg = self.msgs[name]
            msg.setText(text)
            msg.setVisible(bool(text))
            set_role(msg, "err" if lvl == "error" else "warn")
        self.legacy_note.setVisible(bool(cfg and cfg.legacy_steam_keys()))
        mac = self.ctx.host == "mac"
        for n in self.APPLE:
            self.edits[n].setEnabled(enabled and mac)
        self.apple_note.setVisible(not mac)
        # Mac App Store settings apply to macOS only; grey the whole group off-mac.
        self.mas_box.setEnabled(enabled and mac)
        self.steam_pw.setEnabled(enabled)
        self.apple_pw.setEnabled(enabled and mac)
        self.epic_pw.setEnabled(enabled)
        for row in (self.steam_pw, self.apple_pw, self.epic_pw):
            row.update_state()
        dirty = bool(cfg and cfg.dirty)
        self.save_btn.setEnabled(enabled and dirty and cfg.can_save())
        self.revert_btn.setEnabled(enabled and dirty)
        if self.ctx.running:
            self.status.setText("Locked while a run is in progress.")
        elif dirty:
            self.status.setText("Unsaved changes.")
        else:
            self.status.setText("Comments in the files are preserved. Passwords never touch these files.")

    def save(self):
        try:
            written = self.ctx.cfg.save()
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Save failed", str(e))
            return
        self.ctx.config_changed.emit()
        self.status.setText("Saved " + (", ".join(p.name for p in written) or "nothing to save"))

    def revert(self):
        self.ctx.cfg.revert()
        self.load()

    # -- misc --------------------------------------------------------------
    def _browse(self, name: str, pick_file: bool = False):
        cur = self.value(name)
        if cur and self.ctx.project and not Path(cur).is_absolute():
            cur = str(self.ctx.project / cur)   # open the dialog where a relative value points
        start = cur or str(self.ctx.project or Path.home())
        if pick_file:
            d, _ = QFileDialog.getOpenFileName(self, "Choose file", start)
        else:
            d = QFileDialog.getExistingDirectory(self, "Choose folder", start)
        if d:
            self.edits[name].setText(self._project_relative(d))

    def _project_relative(self, p: str) -> str:
        """Store a path inside the project relative to it (portable + committable); one outside
        (an engine root, a .p8 kept elsewhere) stays absolute."""
        proj = self.ctx.project
        if not proj:
            return p
        try:
            return Path(p).resolve().relative_to(Path(proj).resolve()).as_posix()
        except ValueError:
            return p

    def _browse_sdk(self):
        d = QFileDialog.getExistingDirectory(self, "Folder containing steamcmd (or the Steamworks SDK)",
                                             self.ctx.steam_sdk or str(self.ctx.project))
        if d:
            self.sdk.setText(d)
            self._set_sdk(d)

    def _set_sdk(self, text: str):
        if text.strip() != self.ctx.steam_sdk:
            self.ctx.steam_sdk = text

    def _browse_epic_sdk(self):
        d = QFileDialog.getExistingDirectory(self, "Folder containing BuildPatchTool",
                                             self.ctx.epic_sdk or str(self.ctx.project))
        if d:
            self.esdk.setText(d)
            self._set_epic_sdk(d)

    def _set_epic_sdk(self, text: str):
        if text.strip() != self.ctx.epic_sdk:
            self.ctx.epic_sdk = text

    def _focus(self, tab: str, field: str):
        if tab == "Config" and field in self.edits:
            self.edits[field].setFocus()
