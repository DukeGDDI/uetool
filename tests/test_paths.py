"""core.paths: command echo must never print a secret."""
import sys

import pytest

from core.paths import engine_association, run


def test_run_masks_secrets(capsys):
    run(["notarytool", "--password", "s3cret-value"], dry_run=True, secrets=["s3cret-value", None])
    out = capsys.readouterr().out
    assert "s3cret-value" not in out and "--password ****" in out


def test_engine_association_shapes(tmp_path):
    up = tmp_path / "X.uproject"
    up.write_text('{"EngineAssociation": "5.7"}')
    assert engine_association(up) == "5.7"
    up.write_text('{"EngineAssociation": "{5A1B-...}"}')     # source build
    assert engine_association(up) is None
    up.write_text("not json")
    assert engine_association(up) is None
    assert engine_association(tmp_path / "missing.uproject") is None
    assert engine_association(None) is None


def test_run_failure_keeps_secret_out_of_the_error(capsys):
    with pytest.raises(SystemExit) as exc:
        run([sys.executable, "-c", "import sys; sys.exit(3)", "--password", "s3cret-value"],
            secrets=["s3cret-value"])
    msg = str(exc.value)
    assert "exit status 3" in msg and "s3cret-value" not in msg and "--password ****" in msg
    assert "s3cret-value" not in capsys.readouterr().out
