import os
from pathlib import Path

from ui import doctor as d
from ui.configstore import LOCAL, ProjectConfig


def run(project, sdk="", epic_sdk="", host="mac", home=None, environ=None, engines=(),
        secrets_=(), py=(3, 13, 1)):
    cfg = ProjectConfig(project)
    return {r.key: r for r in d.run_checks(
        project, cfg, sdk, epic_sdk=epic_sdk, host=host, home=home or project / "home",
        environ=environ or {}, py_version=py, engines=list(engines),
        has_secret=lambda k, a: (k, a) in secrets_)}


def epic_toml(project, **override):
    ids = {"org_id": "o-x", "product_id": "p", "artifact_id": "a", "client_id": "c", **override}
    body = "[epic]\n" + "".join(f'{k} = "{v}"\n' for k, v in ids.items() if v)
    p = project / "uetool.toml"
    p.write_text(p.read_text() + "\n" + body)


def make_bpt(root: Path) -> Path:
    sub = root / "Engine" / "Binaries" / ("Win64" if os.name == "nt" else "Mac")
    sub.mkdir(parents=True)
    (sub / ("BuildPatchTool.exe" if os.name == "nt" else "BuildPatchTool")).write_text("")
    return root


def make_engine(root: Path) -> Path:
    from core.paths import runuat_path
    p = runuat_path(root)
    p.parent.mkdir(parents=True)
    p.write_text("")
    return root


def make_sdk(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / ("steamcmd.exe" if os.name == "nt" else "steamcmd.sh")).write_text("")
    return root


def test_python_version(project):
    assert run(project)["python"].status == d.PASS
    assert run(project, py=(3, 10, 0))["python"].status == d.FAIL


def test_uproject(project):
    assert run(project)["uproject"].status == d.PASS
    (project / "Other.uproject").write_text("{}")
    assert run(project)["uproject"].status == d.FAIL
    for u in project.glob("*.uproject"):
        u.unlink()
    assert run(project)["uproject"].status == d.FAIL


def test_ue_root_states(project, tmp_path):
    eng = tmp_path / "Epic/UE_5.7"
    r = run(project, engines=[eng])["ue_root"]
    assert r.status == d.FIX and r.action.kind == "set_field" and r.action.data["value"] == str(eng)
    assert run(project)["ue_root"].status == d.FAIL
    make_engine(eng)
    (project / LOCAL).write_text(f'[engine]\nue_root = "{eng}"\n')
    assert run(project)["ue_root"].status == d.PASS
    (project / LOCAL).write_text('[engine]\nue_root = "/nope"\n')
    assert run(project)["ue_root"].status == d.FAIL
    assert run(project, engines=[eng])["ue_root"].status == d.FIX


def test_find_engines_sorted(tmp_path):
    root = tmp_path / "Epic Games"
    for n in ("UE_5.4", "UE_5.10", "UE_5.7"):
        (root / n).mkdir(parents=True)
    assert [p.name for p in d.find_engines("mac", roots=[root])] == ["UE_5.10", "UE_5.7", "UE_5.4"]


def test_engine_follows_uproject_association(project, tmp_path):
    eng57 = make_engine(tmp_path / "Epic/UE_5.7")
    eng58 = make_engine(tmp_path / "Epic/UE_5.8")
    (project / "Fake.uproject").write_text('{"EngineAssociation": "5.7"}')
    r = run(project, engines=[eng58, eng57])["ue_root"]
    assert r.status == d.PASS and "UE_5.7" in r.detail and "EngineAssociation 5.7" in r.detail
    # a stale toml pin of another version is ignored, and the check says so
    (project / LOCAL).write_text(f'[engine]\nue_root = "{eng58}"\n')
    r = run(project, engines=[eng58, eng57])["ue_root"]
    assert r.status == d.PASS and str(eng57) in r.detail and "ignored" in r.detail
    # declared version not installed, no fallback: FAIL that names the missing engine
    (project / LOCAL).write_text("")
    r = run(project, engines=[eng58])["ue_root"]
    assert r.status == d.FAIL and "UE_5.7 is not installed" in r.detail
    # ... with a fallback pin it passes on the pin and says why
    (project / LOCAL).write_text(f'[engine]\nue_root = "{eng58}"\n')
    r = run(project, engines=[eng58])["ue_root"]
    assert r.status == d.PASS and str(eng58) in r.detail and "Falling back" in r.detail
    # the env override beats everything
    r = run(project, environ={"UETOOL_UE_ROOT": str(eng58)}, engines=[eng58, eng57])["ue_root"]
    assert r.status == d.PASS and "UETOOL_UE_ROOT" in r.detail


def test_steamcmd(project, tmp_path, monkeypatch):
    monkeypatch.setattr(d.shutil, "which", lambda c: None)
    r = run(project)["steamcmd"]
    assert r.status == d.FAIL and r.action.kind == "pick_sdk"
    assert run(project, sdk=str(tmp_path / "empty"))["steamcmd"].status == d.FAIL
    sdk = make_sdk(tmp_path / "sdk")
    assert run(project, sdk=str(sdk))["steamcmd"].status == d.PASS
    assert run(project, environ={"UETOOL_STEAM_SDK": str(sdk)})["steamcmd"].status == d.PASS


def test_steam_login_cached(project, tmp_path):
    sdk = make_sdk(tmp_path / "sdk")
    (project / LOCAL).write_text('[steam]\nuser = "Builder"\n')
    r = run(project, sdk=str(sdk), host="mac")["steam_login"]
    assert r.status == d.FIX and r.action.kind == "steam_login" and r.action.data["command"][-1] == "Builder"
    vdf = project / "home/Library/Application Support/Steam/config/config.vdf"
    vdf.parent.mkdir(parents=True)
    vdf.write_text('"InstallConfigStore"\n{\n "Accounts"\n {\n  "builder"\n  {\n   "SteamID" "1"\n  }\n }\n}')
    assert run(project, sdk=str(sdk), host="mac")["steam_login"].status == d.PASS
    vdf.write_text('"Accounts" { "someoneelse" { } }')
    assert run(project, sdk=str(sdk), host="mac")["steam_login"].status == d.FIX


def test_steam_login_na_without_user(project):
    assert run(project)["steam_login"].status == d.NA


def test_account_cached_does_not_match_substring():
    assert d.account_cached('"bob" { }', "bob") and not d.account_cached('"bobby" { }', "bob")


def test_steam_ids_and_user(project):
    r = run(project, host="win")["steam_ids"]
    assert r.status == d.FIX and "No Steam app" in r.detail
    (project / "uetool.toml").write_text('[steam.main]\napp_id = "5"\ndepot_win_id = "6"\n')
    assert run(project, host="win")["steam_ids"].status == d.PASS
    r = run(project, host="mac")["steam_ids"]
    assert r.status == d.FIX and "depot_mac_id" in r.detail and "main" in r.detail
    (project / "uetool.toml").write_text(
        '[steam.main]\napp_id = "5"\ndepot_win_id = "6"\n'
        '[steam.playtest]\napp_id = "7"\ndepot_win_id = "8"\ndepot_mac_id = "9"\n')
    r = run(project, host="win")["steam_ids"]
    assert r.status == d.PASS and r.detail == "main 5, playtest 7"
    assert run(project, host="mac")["steam_ids"].status == d.FIX      # main lacks a mac depot
    assert run(project)["steam_user"].status == d.FIX


def test_steam_legacy_layout_fails(project):
    (project / "uetool.toml").write_text('[steam]\napp_id = "5"\ndepot_win_id = "6"\n')
    r = run(project, host="win")["steam_ids"]
    assert r.status == d.FAIL and "old flat" in r.detail


def test_apple_only_on_mac(project):
    assert run(project, host="win")["apple"].status == d.NA
    assert run(project, host="mac")["apple"].status == d.FIX
    (project / LOCAL).write_text('[apple]\napple_id = "a@b.c"\nteam_id = "T"\nsigning_identity = "Dev ID"\n')
    assert run(project, host="mac")["apple"].status == d.FIX            # no password yet
    assert run(project, host="mac", secrets_={("apple", "a@b.c")})["apple"].status == d.PASS


def test_epic_na_when_unconfigured(project):
    assert run(project)["epic"].status == d.NA


def test_epic_incomplete_is_fix(project):
    epic_toml(project, artifact_id="", client_id="")      # only org + product
    r = run(project)["epic"]
    assert r.status == d.FIX and "missing" in r.detail and r.action.kind == "open_config"


def test_epic_pass_with_bpt_and_secret(project, tmp_path, monkeypatch):
    monkeypatch.setattr(d.shutil, "which", lambda c: None)
    epic_toml(project)
    sdk = make_bpt(tmp_path / "bpt")
    r = run(project, epic_sdk=str(sdk), secrets_={("epic", "c")})["epic"]
    assert r.status == d.PASS and "artifact a" in r.detail


def test_epic_secret_from_env_passes(project, tmp_path, monkeypatch):
    monkeypatch.setattr(d.shutil, "which", lambda c: None)
    epic_toml(project)
    sdk = make_bpt(tmp_path / "bpt")
    assert run(project, epic_sdk=str(sdk),
               environ={"UETOOL_EPIC_CLIENT_SECRET": "s"})["epic"].status == d.PASS


def test_epic_fix_when_secret_missing(project, tmp_path, monkeypatch):
    monkeypatch.setattr(d.shutil, "which", lambda c: None)
    epic_toml(project)
    sdk = make_bpt(tmp_path / "bpt")
    r = run(project, epic_sdk=str(sdk))["epic"]            # bpt found, no secret
    assert r.status == d.FIX and "secret" in r.detail and r.action.kind == "open_config"


def test_epic_fix_locate_bpt_when_missing(project, monkeypatch):
    monkeypatch.setattr(d.shutil, "which", lambda c: None)  # BuildPatchTool not on PATH
    epic_toml(project)
    r = run(project, secrets_={("epic", "c")})["epic"]      # secret present, bpt missing
    assert r.status == d.FIX and r.action.kind == "pick_epic_sdk"


def test_export_lines_include_epic():
    assert d.export_lines("/s", "mac", "/e") == (
        'export UETOOL_STEAM_SDK="/s"\nexport UETOOL_EPIC_SDK="/e"')


def appstore_toml(project, **override):
    base = {"bundle_id": "com.x", "app_identity": "AppDist", "installer_identity": "Inst",
            "provision_path": str(project / "D6.provisionprofile"),
            "asc_key_id": "K1", "asc_issuer_id": "iss", **override}
    body = "[appstore]\n" + "".join(f'{k} = "{v}"\n' for k, v in base.items() if v)
    p = project / "uetool.toml"
    p.write_text(p.read_text() + "\n" + body)


def test_appstore_na_off_mac(project):
    assert run(project, host="win")["appstore"].status == d.NA


def test_appstore_na_when_unconfigured(project):
    assert run(project, host="mac")["appstore"].status == d.NA


def test_appstore_incomplete_is_fix(project):
    appstore_toml(project, installer_identity="", asc_key_id="")   # only some required fields
    r = run(project, host="mac")["appstore"]
    assert r.status == d.FIX and "missing" in r.detail and r.action.kind == "open_config"


def test_appstore_fix_when_profile_or_key_missing(project):
    appstore_toml(project)   # provision_path names a file that doesn't exist; no .p8
    r = run(project, host="mac")["appstore"]
    assert r.status == d.FIX


def test_appstore_pass(project):
    prof = project / "D6.provisionprofile"
    prof.write_text("x")
    keydir = project / "home/.appstoreconnect/private_keys"
    keydir.mkdir(parents=True)
    (keydir / "AuthKey_K1.p8").write_text("x")
    appstore_toml(project, provision_path=str(prof))
    assert run(project, host="mac", home=project / "home")["appstore"].status == d.PASS


def test_appstore_pass_with_relative_paths(project):
    # The committed form: provision/entitlements paths are relative to the project root,
    # not the UI's cwd. The Setup check must resolve them against the project.
    cfgdir = project / "Config/Mac"
    cfgdir.mkdir(parents=True)
    (cfgdir / "D6.provisionprofile").write_text("x")
    (cfgdir / "Sandbox.MAS.entitlements").write_text("<plist/>")
    keydir = project / "home/.appstoreconnect/private_keys"
    keydir.mkdir(parents=True)
    (keydir / "AuthKey_K1.p8").write_text("x")
    appstore_toml(project, provision_path="Config/Mac/D6.provisionprofile",
                  entitlements_path="Config/Mac/Sandbox.MAS.entitlements")
    assert run(project, host="mac", home=project / "home")["appstore"].status == d.PASS


def test_stamped_ini(project):
    assert run(project)["stamped"].status == d.PASS
    (project / "Config/DefaultGame.ini").write_text("ProjectVersion=v3.1.0.5\n")
    r = run(project)["stamped"]
    assert r.status == d.FAIL and r.action.kind == "restore_version" and "v3.1.0.5" in r.detail


def test_export_lines_and_summary(project):
    assert d.export_lines("/s/sdk", "mac") == 'export UETOOL_STEAM_SDK="/s/sdk"'
    assert d.export_lines("C:/sdk", "win").startswith("setx ")
    assert d.export_lines("") == ""
    assert d.summary(list(run(project).values())) == "needs setup"
