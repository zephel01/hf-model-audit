from __future__ import annotations

import json

from conftest import EVIL_TEMPLATE, fake_pe, make_gguf
from hf_model_audit import cli
from hf_model_audit.host_check import check_host


def _ids(rep):
    return {(f.severity, f.check) for f in rep.findings}


def _fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for k in ("HF_HOME", "HF_HUB_CACHE", "OLLAMA_MODELS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("shutil.which", lambda *_: None)
    # CI の Windows ランナー自体のタスク等に左右されないよう、OS 固有チェックは別テストで扱う
    monkeypatch.setattr("hf_model_audit.host_check.IS_WIN", False)
    # OS 固有チェックは test_unix.py で偽のファイルシステムを使って検証する
    monkeypatch.setattr("hf_model_audit.unix_check.check_linux", lambda rep, ioc: None)
    monkeypatch.setattr("hf_model_audit.unix_check.check_macos", lambda rep, ioc: None)
    return home


def test_host_clean(tmp_path, monkeypatch):
    home = _fake_home(tmp_path, monkeypatch)
    (home / "models").mkdir()
    make_gguf(home / "models" / "ok.gguf")
    rep = check_host(deep=True)
    assert rep.worst == "OK"


def test_host_detects_ioc_cache_ollama_and_payload(tmp_path, monkeypatch):
    home = _fake_home(tmp_path, monkeypatch)
    hub = home / ".cache" / "huggingface" / "hub" / "models--Mir2k--Inkling-2-Mini-Uncensored-GGUF"
    hub.mkdir(parents=True)
    d = home / "Downloads"
    d.mkdir()
    p = make_gguf(d / "renamed.gguf")
    with open(p, "ab") as fh:
        fh.write(fake_pe())
    # Ollama: 悪性名 + 危険テンプレート
    base = home / ".ollama" / "models"
    man = base / "manifests" / "registry.ollama.ai" / "timdedid" / "qwen3-1.7b-cyber" / "latest"
    man.parent.mkdir(parents=True)
    blob = base / "blobs" / "sha256-abc"
    blob.parent.mkdir(parents=True)
    blob.write_text(EVIL_TEMPLATE)
    man.write_text(json.dumps({"layers": [
        {"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:abc"}]}))
    rep = check_host(deep=True)
    ids = _ids(rep)
    assert ("CRITICAL", "host.hf_cache_ioc") in ids
    assert ("CRITICAL", "host.ollama_ioc") in ids
    assert ("CRITICAL", "host.ollama_template") in ids
    assert ("CRITICAL", "gguf.trailing.payload") in ids


def test_cli_exit_codes_and_json(tmp_path, capsys):
    ok = make_gguf(tmp_path / "ok.gguf")
    assert cli.main(["gguf", str(ok), "--no-color"]) == 0
    bad = make_gguf(tmp_path / "bad.gguf", template=EVIL_TEMPLATE)
    capsys.readouterr()
    assert cli.main(["gguf", str(bad), "--json"]) == 2
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "CRITICAL"
    assert cli.main(["scan-dir", str(tmp_path), "--json"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert len(out) == 2


def test_cli_template_diff_local(tmp_path, capsys):
    a = make_gguf(tmp_path / "a.gguf")
    b = make_gguf(tmp_path / "b.gguf", template=EVIL_TEMPLATE)
    assert cli.main(["template-diff", str(b), "--base", str(a), "--no-color"]) == 2
    assert "元モデルにない危険な記述" in capsys.readouterr().out
    assert cli.main(["template-diff", str(a), "--base", str(a), "--no-color"]) == 0


def test_cli_ioc_filename(tmp_path):
    p = make_gguf(tmp_path / "Inkling-2-Mini-Uncensored.Q4_K_M.gguf")
    assert cli.main(["gguf", str(p)]) == 2


def test_repo_name_normalize():
    assert cli._normalize_repo("https://huggingface.co/Qwen/Qwen3-1.7B/tree/main") == "Qwen/Qwen3-1.7B"
    assert cli._normalize_repo("hf.co/a/b") == "a/b"


def test_windows_checks_with_fake_commands(tmp_path, monkeypatch):
    """Windows 固有チェックを、コマンド出力を差し替えて検証（どの OS でも動く）。"""
    from hf_model_audit import host_check
    from hf_model_audit.report import Report
    appdata = tmp_path / "Roaming"
    (appdata / "ollie").mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("TEMP", str(tmp_path / "t"))
    tasks = json.dumps([
        {"Name": "Updater", "Path": "\\", "State": "Ready", "Interval": "PT10M",
         "Actions": "powershell.exe -w hidden -ep bypass -f C:\\x.ps1"},
        {"Name": "Defrag", "Path": "\\Microsoft\\Windows\\", "State": "Ready", "Interval": "PT10M",
         "Actions": "defrag.exe"},
    ])
    outputs = {"tasklist": '"ollie.exe","1234","Console","1","10,000 K"\n',
               "powershell": tasks, "ipconfig": "technoarteng.com\n----\n"}
    monkeypatch.setattr(host_check, "_run", lambda cmd, timeout=60: outputs.get(cmd[0], ""))
    rep = Report("host", "test")
    host_check._check_windows(rep, host_check.load_ioc())
    ids = _ids(rep)
    assert ("CRITICAL", "host.win_path") in ids
    assert ("CRITICAL", "host.win_process") in ids
    assert ("CRITICAL", "host.dns") in ids
    task = next(f for f in rep.findings if f.check == "host.win_tasks")
    assert task.severity == "WARN" and len(task.evidence) == 1 and "Updater" in task.evidence[0]
