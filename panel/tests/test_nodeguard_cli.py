"""Tests for the stdlib-only ``nodeguard`` CLI (update / status / version)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import shutil
import sqlite3
import sys
import tarfile
import time
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = ROOT / "nodeguard"


def _load_cli():
    loader = importlib.machinery.SourceFileLoader("nodeguard_cli", str(CLI_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


ng = _load_cli()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


class FakeInstall:
    """A disposable NodeGuard panel installation on disk."""

    def __init__(
        self,
        root,
        panel_version="1.2",
        agent_version="1.2",
        public_url="http://panel.example.com:8080/secret-panel",
        agents=None,
        caddy_text="",
        base_path="/secret-panel",
    ):
        self.root = Path(root)
        self.app_root = self.root / "opt-nodeguard"
        self.data_dir = self.root / "data-nodeguard"
        self.backup_dir = self.root / "backups"
        self.env_file = self.root / "etc-nodeguard" / "panel.env"
        self.caddyfile = self.root / "caddy" / "Caddyfile"
        self.db_path = self.data_dir / "nodeguard.db"
        write(
            self.app_root / "panel" / "app" / "version.py",
            '"""Installed panel and agent versions."""\n\n'
            'PANEL_VERSION = "%s"\nAGENT_VERSION = "%s"\n' % (panel_version, agent_version),
        )
        write(self.app_root / "panel" / "app" / "main.py", "# old main\n")
        write(self.app_root / "panel" / "static" / "app.js", 'console.log("old");\n')
        write(self.app_root / "panel" / "requirements.txt", "fastapi==0.115.6\nuvicorn==0.34.0\n")
        write(self.app_root / "agent" / "agent.py", 'AGENT_VERSION = "%s"\n' % agent_version)
        write(self.app_root / "agent" / "install-agent.sh", "#!/usr/bin/env bash\n")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._seed_db(public_url, agents or [])
        write(
            self.env_file,
            "NODEGUARD_DATA_DIR=%s\n"
            "NODEGUARD_HOST=0.0.0.0\n"
            "NODEGUARD_PORT=8080\n"
            "NODEGUARD_BASE_PATH=%s\n" % (self.data_dir, base_path),
        )
        write(self.caddyfile, caddy_text)
        self.overrides = {
            "NODEGUARD_APP_ROOT": str(self.app_root),
            "NODEGUARD_ENV_FILE": str(self.env_file),
            "NODEGUARD_CADDYFILE": str(self.caddyfile),
            "NODEGUARD_BACKUP_DIR": str(self.backup_dir),
            "NODEGUARD_SERVICE": "nodeguard-panel",
            "NODEGUARD_REPO": "onlyoneiliya/NodeGuard",
        }

    def _seed_db(self, public_url, agents):
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.executescript(
                "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                "CREATE TABLE servers ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
                "agent_token_hash TEXT, agent_version TEXT NOT NULL DEFAULT '', "
                "last_seen INTEGER NOT NULL DEFAULT 0, push_interval INTEGER NOT NULL DEFAULT 10);"
            )
            conn.execute("INSERT INTO settings(key, value) VALUES('public_url', ?)", (public_url,))
            now = int(time.time())
            for name, version, enrolled in agents:
                conn.execute(
                    "INSERT INTO servers(name, agent_token_hash, agent_version, last_seen, push_interval) "
                    "VALUES(?, ?, ?, ?, 10)",
                    (name, "hash" if enrolled else None, version, now - 5 if enrolled else 0),
                )
            conn.commit()
        finally:
            conn.close()

    def config(self):
        return ng.load_config(self.overrides)

    def apply(self, monkeypatch):
        for key, value in self.overrides.items():
            monkeypatch.setenv(key, value)
        monkeypatch.delenv("NO_COLOR", raising=False)


def run_cli(capsys, *argv):
    capsys.readouterr()
    code = ng.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def make_source_tar(path, version="1.3"):
    top = "NodeGuard-%s" % version
    files = {
        "%s/install-panel.sh" % top: "#!/usr/bin/env bash\nexit 0\n",
        "%s/panel/app/main.py" % top: "# fake main\n",
        "%s/panel/app/version.py" % top: 'PANEL_VERSION = "%s"\nAGENT_VERSION = "%s"\n' % (version, version),
        "%s/agent/agent.py" % top: 'AGENT_VERSION = "%s"\n' % version,
    }
    with tarfile.open(str(path), "w:gz") as archive:
        for name, text in files.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
    return Path(path)


def make_custom_tar(path, entries):
    with tarfile.open(str(path), "w:gz") as archive:
        for entry in entries:
            info = tarfile.TarInfo(entry["name"])
            kind = entry.get("type", "file")
            if kind == "sym":
                info.type = tarfile.SYMTYPE
                info.linkname = entry.get("linkname", "/etc/passwd")
                archive.addfile(info)
            elif kind == "dir":
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            else:
                data = entry.get("data", b"")
                if isinstance(data, str):
                    data = data.encode("utf-8")
                info.size = len(data)
                info.mode = entry.get("mode", 0o644)
                archive.addfile(info, io.BytesIO(data))
    return Path(path)


class FakeResponse:
    def __init__(self, body=b"", final_url="", headers=None):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")
        self.pos = 0
        self.final_url = final_url
        self.headers = headers or {}

    def read(self, size=-1):
        if size is None or size < 0:
            chunk = self.body[self.pos:]
            self.pos = len(self.body)
            return chunk
        chunk = self.body[self.pos:self.pos + size]
        self.pos += len(chunk)
        return chunk

    def geturl(self):
        return self.final_url

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class ScriptedOpener:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, request, timeout=None):
        url = getattr(request, "full_url", str(request))
        self.calls.append((url, timeout))
        return self.handler(url)


class RecordingProgress:
    def __init__(self):
        self.updates = []

    def update(self, done, total=None):
        self.updates.append((done, total))


# --------------------------------------------------------------------------- #
# Pure helpers: versions, env, access, database, agents
# --------------------------------------------------------------------------- #


def test_version_parsing_and_comparison():
    assert ng.parse_version("v1.10.3") == (1, 10, 3)
    assert ng.parse_version("1.2") == (1, 2)
    assert ng.parse_version("1.2.0-rc1") == (1, 2, 0)
    assert ng.parse_version("main") is None
    assert ng.parse_version("") is None
    assert ng.compare_versions("1.10", "1.2") == 1
    assert ng.compare_versions("v1.2", "1.2.0") == 0
    assert ng.compare_versions("1.2", "1.3") == -1
    assert ng.compare_versions("main", "1.2") is None
    assert ng.compare_versions("v1.2", "v1.2") == 0


def test_parse_env_file_and_load_config(tmp_path, monkeypatch):
    env_file = tmp_path / "panel.env"
    write(
        env_file,
        "# comment\n"
        "NODEGUARD_DATA_DIR=/var/lib/nodeguard\n"
        "NODEGUARD_HOST=127.0.0.1\n"
        "export NODEGUARD_PORT=9090\n"
        "NODEGUARD_BASE_PATH='/secret-path'\n",
    )
    assert ng.parse_env_file(env_file) == {
        "NODEGUARD_DATA_DIR": "/var/lib/nodeguard",
        "NODEGUARD_HOST": "127.0.0.1",
        "NODEGUARD_PORT": "9090",
        "NODEGUARD_BASE_PATH": "/secret-path",
    }
    assert ng.parse_env_file(tmp_path / "missing.env") == {}

    cfg = ng.load_config(
        {
            "NODEGUARD_ENV_FILE": str(env_file),
            "NODEGUARD_APP_ROOT": str(tmp_path / "app"),
            "NODEGUARD_CADDYFILE": str(tmp_path / "Caddyfile"),
            "NODEGUARD_BACKUP_DIR": str(tmp_path / "backups"),
            "NODEGUARD_SERVICE": "custom-panel",
            "NODEGUARD_REPO": "owner/repo",
        }
    )
    assert cfg.app_root == tmp_path / "app"
    assert cfg.caddyfile == tmp_path / "Caddyfile"
    assert cfg.backup_dir == tmp_path / "backups"
    assert cfg.service == "custom-panel" and cfg.repo == "owner/repo"
    assert cfg.data_dir.as_posix() == "/var/lib/nodeguard"
    assert cfg.db_path.as_posix() == "/var/lib/nodeguard/nodeguard.db"
    assert cfg.host == "127.0.0.1" and cfg.port == "9090"
    assert cfg.base_path == "/secret-path"

    monkeypatch.setenv("NODEGUARD_ENV_FILE", str(env_file))
    monkeypatch.setenv("NODEGUARD_APP_ROOT", str(tmp_path / "env-app"))
    monkeypatch.setenv("NODEGUARD_REPO", "other/project")
    live = ng.load_config()
    assert live.app_root == tmp_path / "env-app"
    assert live.repo == "other/project"
    assert live.port == "9090"


def test_installed_versions_and_installer_wiring(tmp_path):
    install = FakeInstall(tmp_path)
    assert ng.CLI_VERSION == "1.1"
    assert ng.read_installed_versions(install.app_root) == ("1.2", "1.2")
    assert ng.read_version_constants(tmp_path / "missing.py") == (None, None)
    assert ng.read_installed_versions(tmp_path / "missing-app") == (None, None)

    cli = CLI_PATH.read_text(encoding="utf-8")
    assert cli.startswith("#!/usr/bin/env python3\n")
    assert 'CLI_VERSION = "1.1"' in cli
    assert 'AGENT_VERSION = "' not in cli
    script = (ROOT / "install-panel.sh").read_text(encoding="utf-8")
    assert '[[ -f "${SRC_DIR}/nodeguard" ]]' in script
    assert 'install -m 755 "${SRC_DIR}/nodeguard" /usr/local/bin/nodeguard' in script
    assert "sudo nodeguard status" in script and "sudo nodeguard update" in script


def test_installer_command_preserves_existing_settings(tmp_path):
    install = FakeInstall(tmp_path, base_path="/my-secret")
    cfg = install.config()
    cfg.panel_env["NODEGUARD_HOST"] = "127.0.0.1"
    cfg.panel_env["NODEGUARD_PORT"] = "8443"
    src_dir = tmp_path / "src"
    cmd = ng.build_installer_command(cfg, src_dir, "https://panel.example.com/my-secret")
    assert cmd[:2] == ["bash", str(src_dir / "install-panel.sh")]
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert cmd[cmd.index("--port") + 1] == "8443"
    assert cmd[cmd.index("--base-path") + 1] == "/my-secret"
    assert "--setup-token" in cmd
    assert cmd[cmd.index("--setup-ttl") + 1] == "900"
    assert cmd[-2:] == ["--public-url", "https://panel.example.com/my-secret"]

    without_url = ng.build_installer_command(cfg, src_dir, "")
    assert "--public-url" not in without_url
    # A root-path install passes an explicit empty value to keep "/" rather than re-reading a default.
    cfg.panel_env["NODEGUARD_BASE_PATH"] = ""
    root_cmd = ng.build_installer_command(cfg, src_dir, "")
    assert root_cmd[root_cmd.index("--base-path") + 1] == ""


def test_readonly_db_info_and_agent_summary(tmp_path):
    install = FakeInstall(
        tmp_path,
        public_url="https://panel.example.com/secret-panel",
        agents=[("alpha", "1.2", True), ("beta", "1.1", True), ("gamma", "", False)],
    )
    info = ng.read_db_info(install.config())
    assert info["exists"] is True and info["error"] == ""
    assert info["public_url"] == "https://panel.example.com/secret-panel"
    assert len(info["servers"]) == 3

    summary = ng.agent_summary(info["servers"], "1.2", now=int(time.time()))
    assert summary["total"] == 2 and summary["pending"] == 1
    assert summary["online"] == 2
    assert summary["up_to_date"] == 1 and summary["outdated"] == 1
    assert summary["outdated_names"] == ["beta"]
    assert summary["versions"] == {"1.2": 1, "1.1": 1}

    message, is_warning = ng.agent_reminder_text(summary, "1.2")
    assert is_warning is True
    assert "1 of 2 enrolled agent(s)" in message and "1.1: 1" in message
    assert "Update agent" in message

    empty_summary = ng.agent_summary([], "1.2")
    message, is_warning = ng.agent_reminder_text(empty_summary, "1.2")
    assert is_warning is False and "No agents enrolled yet" in message
    pending_summary = ng.agent_summary(
        [{"enrolled": False, "agent_version": "", "last_seen": 0, "push_interval": 10}], "1.2"
    )
    message, is_warning = ng.agent_reminder_text(pending_summary, "1.2")
    assert is_warning is False and "1 server(s) waiting" in message
    ok_summary = ng.agent_summary(
        [{"enrolled": True, "agent_version": "1.2", "last_seen": int(time.time()), "push_interval": 10}],
        "1.2",
    )
    message, is_warning = ng.agent_reminder_text(ok_summary, "1.2")
    assert is_warning is False and "All 1 enrolled agent(s) are on 1.2" in message

    install.db_path.unlink()
    missing = ng.read_db_info(install.config())
    assert missing["exists"] is False and missing["public_url"] == "" and missing["servers"] == []


def test_detect_access_domain_proxy_and_http(tmp_path):
    domain_install = FakeInstall(
        tmp_path / "domain",
        caddy_text=(
            "# BEGIN NODEGUARD MANAGED BLOCK\n"
            "panel.example.com {\n"
            "\thandle /secret-panel* {\n"
            "\t\treverse_proxy 127.0.0.1:8080\n"
            "\t}\n"
            "}\n"
            "# END NODEGUARD MANAGED BLOCK\n"
        ),
    )
    cfg = domain_install.config()
    access = ng.detect_access(cfg)
    assert access["mode"] == "domain" and access["domain"] == "panel.example.com"
    assert access["label"] == "Domain + HTTPS (panel.example.com)"
    assert ng.display_url(cfg, "") == "https://panel.example.com/secret-panel"
    assert ng.display_url(cfg, "https://panel.example.com/secret-panel") == "https://panel.example.com/secret-panel"

    proxy_install = FakeInstall(tmp_path / "proxy")
    cfg = proxy_install.config()
    cfg.panel_env["NODEGUARD_HOST"] = "127.0.0.1"
    access = ng.detect_access(cfg)
    assert access["mode"] == "proxy" and access["label"] == "Reverse proxy (bound to 127.0.0.1)"

    cfg.panel_env["NODEGUARD_HOST"] = "0.0.0.0"
    access = ng.detect_access(cfg)
    assert access["mode"] == "http" and access["label"] == "Direct HTTP"
    assert ng.display_url(cfg, "") == "http://127.0.0.1:8080/secret-panel (public URL not set)"


# --------------------------------------------------------------------------- #
# Network: release lookup and resilient download
# --------------------------------------------------------------------------- #


def test_fetch_latest_release_uses_github_api():
    payload = {
        "tag_name": "v1.3",
        "html_url": "https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.3",
        "name": "NodeGuard 1.3",
        "published_at": "2026-12-28T00:00:00Z",
    }
    opener = ScriptedOpener(lambda url: FakeResponse(json.dumps(payload)))
    release = ng.fetch_latest_release("onlyoneiliya/NodeGuard", opener=opener)
    assert release.tag == "v1.3"
    assert release.name == "NodeGuard 1.3"
    assert release.published_at == "2026-12-28T00:00:00Z"
    assert release.html_url == payload["html_url"]
    assert len(opener.calls) == 1
    assert opener.calls[0][0] == "https://api.github.com/repos/onlyoneiliya/NodeGuard/releases/latest"


def test_fetch_latest_release_falls_back_to_releases_redirect_and_html():
    def redirect_handler(url):
        if "api.github.com" in url:
            raise urllib.error.URLError("API rate limit exceeded")
        return FakeResponse(
            final_url="https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.4"
        )

    opener = ScriptedOpener(redirect_handler)
    release = ng.fetch_latest_release("onlyoneiliya/NodeGuard", opener=opener)
    assert release.tag == "v1.4"
    assert release.html_url == "https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.4"
    assert len(opener.calls) == 2
    assert opener.calls[1][0] == "https://github.com/onlyoneiliya/NodeGuard/releases/latest"

    def html_handler(url):
        if "api.github.com" in url:
            raise urllib.error.URLError("blocked")
        return FakeResponse(
            body='<a href="/onlyoneiliya/NodeGuard/releases/tag/v1.5">latest</a>',
            final_url="https://github.com/onlyoneiliya/NodeGuard/releases/latest",
        )

    release = ng.fetch_latest_release("onlyoneiliya/NodeGuard", opener=ScriptedOpener(html_handler))
    assert release.tag == "v1.5"


def test_fetch_latest_release_reports_clear_error_when_offline():
    def offline(url):
        raise urllib.error.URLError("network is unreachable")

    with pytest.raises(ng.UpdateError) as excinfo:
        ng.fetch_latest_release("onlyoneiliya/NodeGuard", opener=ScriptedOpener(offline))
    assert "Could not find the latest NodeGuard release" in str(excinfo.value)


def test_download_archive_falls_back_between_urls_with_progress(tmp_path):
    data = b"pretend tar gz payload"
    urls_seen = []

    def handler(url):
        urls_seen.append(url)
        if "codeload.github.com" in url:
            raise urllib.error.URLError("codeload blocked")
        return FakeResponse(data, headers={"Content-Length": str(len(data))})

    dest = tmp_path / "nodeguard.tar.gz"
    progress = RecordingProgress()
    result = ng.download_archive(
        "onlyoneiliya/NodeGuard", "v1.3", dest, progress=progress, opener=ScriptedOpener(handler)
    )
    assert result == dest and dest.read_bytes() == data
    assert len(urls_seen) == 2
    assert urls_seen[0] == "https://codeload.github.com/onlyoneiliya/NodeGuard/tar.gz/v1.3"
    assert urls_seen[1] == "https://github.com/onlyoneiliya/NodeGuard/archive/refs/tags/v1.3.tar.gz"
    assert progress.updates and progress.updates[-1] == (len(data), len(data))


def test_download_rejects_truncated_response_and_reports_all_failures(tmp_path):
    def truncated(url):
        return FakeResponse(b"abc", headers={"Content-Length": "10"})

    dest = tmp_path / "short.tar.gz"
    with pytest.raises(ng.UpdateError) as excinfo:
        ng.download_archive(
            "onlyoneiliya/NodeGuard", "v1.3", dest, opener=ScriptedOpener(truncated)
        )
    assert "Incomplete download" in str(excinfo.value)
    assert not dest.exists()

    def offline(url):
        raise urllib.error.URLError("offline")

    with pytest.raises(ng.UpdateError) as excinfo:
        ng.download_archive(
            "onlyoneiliya/NodeGuard", "v1.3", dest, opener=ScriptedOpener(offline)
        )
    assert "Could not download NodeGuard v1.3" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Archive safety and source verification
# --------------------------------------------------------------------------- #


def test_safe_extract_archive_strips_top_folder(tmp_path):
    archive = make_source_tar(tmp_path / "nodeguard.tar.gz", "1.3")
    dest = ng.safe_extract_archive(archive, tmp_path / "out")
    assert (dest / "install-panel.sh").read_text(encoding="utf-8").startswith("#!/usr/bin/env bash")
    assert (dest / "panel" / "app" / "version.py").is_file()
    assert (dest / "agent" / "agent.py").is_file()
    assert not (dest / "NodeGuard-1.3").exists()

    result = ng.verify_extracted_source(dest, "1.3")
    assert result == {"panel": "1.3", "agent": "1.3"}
    with pytest.raises(ng.UpdateError) as excinfo:
        ng.verify_extracted_source(dest, "1.4")
    assert "reports panel version 1.3, expected 1.4" in str(excinfo.value)

    (dest / "agent" / "agent.py").unlink()
    with pytest.raises(ng.UpdateError) as excinfo:
        ng.verify_extracted_source(dest, "1.3")
    assert "missing agent/agent.py" in str(excinfo.value)


@pytest.mark.parametrize(
    "bad_name",
    [
        "../escape.txt",
        "/absolute.txt",
        "NodeGuard-1.3/../../escape.txt",
        "NodeGuard-1.3\\..\\escape.txt",
        "OtherTop/file.txt",
        "NodeGuard-1.3/dir:stream",
    ],
)
def test_safe_extract_archive_rejects_unsafe_paths(tmp_path, bad_name):
    archive = make_custom_tar(
        tmp_path / "bad.tar.gz",
        [
            {"name": "NodeGuard-1.3/ok.txt", "data": "ok"},
            {"name": bad_name, "data": "evil"},
        ],
    )
    with pytest.raises(ng.ArchiveError):
        ng.safe_extract_archive(archive, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "out" / "ok.txt").exists()


def test_safe_extract_archive_rejects_links_duplicates_and_empty(tmp_path):
    symlink_archive = make_custom_tar(
        tmp_path / "link.tar.gz",
        [
            {"name": "NodeGuard-1.3/ok.txt", "data": "ok"},
            {"name": "NodeGuard-1.3/link", "type": "sym", "linkname": "/etc/passwd"},
        ],
    )
    with pytest.raises(ng.ArchiveError) as excinfo:
        ng.safe_extract_archive(symlink_archive, tmp_path / "out-link")
    assert "unsupported entry" in str(excinfo.value)

    duplicate_archive = make_custom_tar(
        tmp_path / "dup.tar.gz",
        [
            {"name": "NodeGuard-1.3/ok.txt", "data": "one"},
            {"name": "NodeGuard-1.3/ok.txt", "data": "two"},
        ],
    )
    with pytest.raises(ng.ArchiveError) as excinfo:
        ng.safe_extract_archive(duplicate_archive, tmp_path / "out-dup")
    assert "Duplicate file" in str(excinfo.value)

    empty_archive = make_custom_tar(
        tmp_path / "empty.tar.gz", [{"name": "NodeGuard-1.3", "type": "dir"}]
    )
    with pytest.raises(ng.ArchiveError) as excinfo:
        ng.safe_extract_archive(empty_archive, tmp_path / "out-empty")
    assert "empty" in str(excinfo.value).lower()

    not_tar = write(tmp_path / "junk.tar.gz", "this is not a gzip archive")
    with pytest.raises(ng.ArchiveError) as excinfo:
        ng.safe_extract_archive(not_tar, tmp_path / "out-junk")
    assert "not a valid .tar.gz archive" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Backup and restore
# --------------------------------------------------------------------------- #


def test_backup_and_restore_code_and_database(tmp_path):
    install = FakeInstall(
        tmp_path,
        public_url="https://panel.example.com/secret-panel",
        agents=[("alpha", "1.2", True)],
    )
    write(install.app_root / "panel" / "app" / "__pycache__" / "x.pyc", b"junk")
    cfg = install.config()
    backups = ng.create_backups(cfg, stamp="20261228-120000")
    assert backups.db_backup is not None and backups.db_backup.is_file()
    assert backups.code_backup.is_file()
    assert backups.log_file == install.backup_dir / "update-20261228-120000.log"

    with tarfile.open(str(backups.code_backup), "r:gz") as bundle:
        names = bundle.getnames()
    assert "panel/app/version.py" in names
    assert "panel/static/app.js" in names
    assert "agent/agent.py" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)

    conn = sqlite3.connect(str(backups.db_backup))
    try:
        assert conn.execute("SELECT value FROM settings WHERE key='public_url'").fetchone()[0] == (
            "https://panel.example.com/secret-panel"
        )
    finally:
        conn.close()

    # Simulate a broken update touching code, the database and leaving WAL sidecars.
    write(install.app_root / "panel" / "app" / "version.py", 'PANEL_VERSION = "9.9"\nAGENT_VERSION = "9.9"\n')
    write(install.app_root / "panel" / "static" / "app.js", "corrupted")
    (install.app_root / "panel" / "app" / "main.py").unlink()
    conn = sqlite3.connect(str(install.db_path))
    try:
        conn.execute("UPDATE settings SET value='corrupted' WHERE key='public_url'")
        conn.commit()
    finally:
        conn.close()
    original_stat = install.db_path.stat()
    Path(str(install.db_path) + "-wal").write_bytes(b"stale wal")
    Path(str(install.db_path) + "-shm").write_bytes(b"stale shm")

    ng.restore_code(install.app_root, backups.code_backup)
    ng.restore_database(backups.db_backup, install.db_path, original_stat)
    assert 'PANEL_VERSION = "1.2"' in (install.app_root / "panel" / "app" / "version.py").read_text(encoding="utf-8")
    assert (install.app_root / "panel" / "app" / "main.py").read_text(encoding="utf-8") == "# old main\n"
    assert (install.app_root / "panel" / "static" / "app.js").read_text(encoding="utf-8") == 'console.log("old");\n'
    assert (install.app_root / "agent" / "agent.py").read_text(encoding="utf-8") == 'AGENT_VERSION = "1.2"\n'
    assert not Path(str(install.db_path) + "-wal").exists()
    assert not Path(str(install.db_path) + "-shm").exists()
    info = ng.read_db_info(install.config())
    assert info["public_url"] == "https://panel.example.com/secret-panel"


def test_new_stamp_avoids_collisions(tmp_path):
    directory = tmp_path / "backups"
    directory.mkdir()
    assert not (directory / "code-pre-update-20261228-120000.tar.gz").exists()
    base = ng.datetime.datetime.now(ng.datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    (directory / ("update-%s.log" % base)).write_text("existing", encoding="utf-8")
    stamp = ng.new_stamp(directory)
    assert stamp == "%s-2" % base


# --------------------------------------------------------------------------- #
# Update command: checks, success, failures and rollback
# --------------------------------------------------------------------------- #


def test_update_already_up_to_date_skips_download(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    monkeypatch.setattr(
        ng,
        "fetch_latest_release",
        lambda repo, **kwargs: ng.Release(
            tag="v1.2", html_url="https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.2"
        ),
    )

    def must_not_download(*args, **kwargs):
        raise AssertionError("download should not run when already up to date")

    monkeypatch.setattr(ng, "download_archive", must_not_download)
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 0
    assert "already up to date" in out and "1.2" in out
    assert "\x1b[" not in out + err


def test_update_check_only_never_downloads(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)

    def must_not_download(*args, **kwargs):
        raise AssertionError("download must not run in --check mode")

    monkeypatch.setattr(ng, "download_archive", must_not_download)
    monkeypatch.setattr(ng, "run_installer", must_not_download)
    monkeypatch.setattr(
        ng,
        "fetch_latest_release",
        lambda repo, **kwargs: ng.Release(
            tag="v1.3", html_url="https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.3"
        ),
    )
    code, out, err = run_cli(capsys, "update", "--check", "--no-color")
    assert code == 0
    assert "Update available: 1.2" in out and "1.3" in out
    assert "Run: sudo nodeguard update" in out
    assert not install.backup_dir.exists()

    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.2")
    )
    code, out, err = run_cli(capsys, "update", "--check", "--no-color")
    assert code == 0 and "already up to date" in out

    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.1")
    )
    code, out, err = run_cli(capsys, "update", "--check", "--no-color")
    assert code == 0 and "newer than" in out and "refusing to downgrade" not in err


def test_update_refuses_downgrade_unless_forced_and_supports_specific_version(
    tmp_path, monkeypatch, capsys
):
    install = FakeInstall(tmp_path, panel_version="1.2", agent_version="1.2")
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.1.tar.gz", "1.1")

    def must_not_query_latest(*args, **kwargs):
        raise AssertionError("--version must not query the latest release")

    monkeypatch.setattr(ng, "fetch_latest_release", must_not_query_latest)
    downloads = []

    def fake_download(repo, ref, dest_path, progress=None, opener=None):
        downloads.append((repo, ref))
        shutil.copyfile(archive, dest_path)
        return Path(dest_path)

    monkeypatch.setattr(ng, "download_archive", fake_download)
    monkeypatch.setattr(ng, "run_installer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not install")))
    code, out, err = run_cli(capsys, "update", "--version", "v1.1", "--no-color")
    assert code == 1
    assert "refusing to downgrade" in err and "Use --force" in err
    assert downloads == []
    assert 'PANEL_VERSION = "1.2"' in (install.app_root / "panel" / "app" / "version.py").read_text(encoding="utf-8")

    def fake_installer(cfg, src_dir, public_url, log_path):
        assert (Path(src_dir) / "install-panel.sh").is_file()
        Path(log_path).write_text("downgrade forced\n", encoding="utf-8")
        write(cfg.app_root / "panel" / "app" / "version.py", 'PANEL_VERSION = "1.1"\nAGENT_VERSION = "1.1"\n')
        return True, 0

    monkeypatch.setattr(ng, "run_installer", fake_installer)
    monkeypatch.setattr(ng, "service_is_active", lambda service: True)
    code, out, err = run_cli(
        capsys, "update", "--version", "v1.1", "--force", "--no-color"
    )
    assert code == 0, err
    assert "Update complete" in out and "1.2" in out and "1.1" in out
    assert "downgrade" not in out.lower() or "1.1" in out
    assert downloads == [("onlyoneiliya/NodeGuard", "v1.1")]
    assert 'PANEL_VERSION = "1.1"' in (install.app_root / "panel" / "app" / "version.py").read_text(encoding="utf-8")


def test_update_success_backs_up_downloads_installs_and_reminds_agents(
    tmp_path, monkeypatch, capsys
):
    install = FakeInstall(
        tmp_path,
        public_url="http://panel.example.com:8080/secret-panel",
        agents=[("alpha", "1.2", True), ("beta", "1.1", True), ("gamma", "", False)],
    )
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.3.tar.gz", "1.3")
    downloads = []

    def fake_download(repo, ref, dest_path, progress=None, opener=None):
        downloads.append((repo, ref))
        shutil.copyfile(archive, dest_path)
        return Path(dest_path)

    monkeypatch.setattr(ng, "download_archive", fake_download)
    monkeypatch.setattr(
        ng,
        "fetch_latest_release",
        lambda repo, **kwargs: ng.Release(
            tag="v1.3",
            html_url="https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.3",
            name="NodeGuard 1.3",
        ),
    )
    installers = []

    def fake_installer(cfg, src_dir, public_url, log_path):
        installers.append(
            {
                "src_dir": Path(src_dir),
                "public_url": public_url,
                "log_path": Path(log_path),
            }
        )
        assert (Path(src_dir) / "install-panel.sh").is_file()
        assert 'PANEL_VERSION = "1.3"' in (
            Path(src_dir) / "panel" / "app" / "version.py"
        ).read_text(encoding="utf-8")
        Path(log_path).write_text("fake installer ok\n", encoding="utf-8")
        write(
            cfg.app_root / "panel" / "app" / "version.py",
            'PANEL_VERSION = "1.3"\nAGENT_VERSION = "1.3"\n',
        )
        write(cfg.app_root / "panel" / "static" / "app.js", "new release asset")
        return True, 0

    monkeypatch.setattr(ng, "run_installer", fake_installer)
    monkeypatch.setattr(ng, "service_is_active", lambda service: True)
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 0, err
    assert "Update complete" in out and "1.2" in out and "1.3" in out
    assert "Downloaded v1.3" in out
    assert "Database backup:" in out and "Code backup:" in out
    assert "Installer log:" in out
    assert "https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.3" in out
    assert downloads == [("onlyoneiliya/NodeGuard", "v1.3")]
    assert len(installers) == 1
    assert installers[0]["public_url"] == "http://panel.example.com:8080/secret-panel"
    assert installers[0]["log_path"].is_file()
    assert "fake installer ok" in installers[0]["log_path"].read_text(encoding="utf-8")
    assert 'PANEL_VERSION = "1.3"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")
    assert (install.app_root / "panel" / "static" / "app.js").read_text(encoding="utf-8") == (
        "new release asset"
    )
    assert len(list(install.backup_dir.glob("nodeguard-pre-update-*.db"))) == 1
    assert len(list(install.backup_dir.glob("code-pre-update-*.tar.gz"))) == 1
    assert len(list(install.backup_dir.glob("update-*.log"))) == 1
    info = ng.read_db_info(install.config())
    assert info["public_url"] == "http://panel.example.com:8080/secret-panel"
    assert "Agents:" in out and "Update agent" in out and "1.3" in out


def test_update_aborts_before_backup_when_archive_version_mismatch(
    tmp_path, monkeypatch, capsys
):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "mismatch.tar.gz", "1.2.5")
    monkeypatch.setattr(
        ng,
        "fetch_latest_release",
        lambda repo, **kwargs: ng.Release(tag="v1.3"),
    )
    monkeypatch.setattr(
        ng,
        "download_archive",
        lambda repo, ref, dest_path, progress=None, opener=None: (
            shutil.copyfile(archive, dest_path) and dest_path
        ),
    )
    monkeypatch.setattr(ng, "run_installer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not install")))
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    assert "Downloaded source reports panel version 1.2.5, expected v1.3" in err
    assert not install.backup_dir.exists()
    assert 'PANEL_VERSION = "1.2"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")


def test_update_download_failure_leaves_installation_untouched(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.3")
    )

    def failing_download(repo, ref, dest_path, progress=None, opener=None):
        raise ng.UpdateError("Could not download NodeGuard v1.3 (offline)")

    monkeypatch.setattr(ng, "download_archive", failing_download)
    monkeypatch.setattr(ng, "run_installer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not install")))
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    assert "Could not download NodeGuard v1.3" in err
    assert "Database backup:" not in out
    assert not install.backup_dir.exists()
    assert 'PANEL_VERSION = "1.2"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")


def test_update_rolls_back_code_and_database_when_installer_fails(
    tmp_path, monkeypatch, capsys
):
    install = FakeInstall(
        tmp_path,
        public_url="https://panel.example.com/secret-panel",
        agents=[("alpha", "1.2", True)],
    )
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.3.tar.gz", "1.3")
    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.3")
    )
    monkeypatch.setattr(
        ng,
        "download_archive",
        lambda repo, ref, dest_path, progress=None, opener=None: (
            shutil.copyfile(archive, dest_path) and dest_path
        ),
    )

    def failing_installer(cfg, src_dir, public_url, log_path):
        Path(log_path).write_text(
            "installer line 1\nERROR: fake boom\n", encoding="utf-8"
        )
        write(
            cfg.app_root / "panel" / "app" / "version.py",
            'PANEL_VERSION = "1.3"\nAGENT_VERSION = "1.3"\n',
        )
        write(cfg.app_root / "panel" / "static" / "app.js", "broken new asset")
        conn = sqlite3.connect(str(cfg.db_path))
        try:
            conn.execute("UPDATE settings SET value='corrupted' WHERE key='public_url'")
            conn.commit()
        finally:
            conn.close()
        return False, 3

    monkeypatch.setattr(ng, "run_installer", failing_installer)
    syscalls = []

    def fake_systemctl(action, service):
        syscalls.append((action, service))
        return True, ""

    monkeypatch.setattr(ng, "systemctl", fake_systemctl)
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    combined = out + err
    assert "Installer failed with exit code 3" in combined
    assert "ERROR: fake boom" in combined
    assert "Rolled back to NodeGuard 1.2" in combined
    assert [action for action, _ in syscalls] == ["stop", "start"]
    assert all(service == "nodeguard-panel" for _, service in syscalls)
    assert 'PANEL_VERSION = "1.2"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")
    assert (install.app_root / "panel" / "static" / "app.js").read_text(encoding="utf-8") == (
        'console.log("old");\n'
    )
    info = ng.read_db_info(install.config())
    assert info["public_url"] == "https://panel.example.com/secret-panel"
    assert len(list(install.backup_dir.glob("nodeguard-pre-update-*.db"))) == 1
    assert "Update complete" not in combined


def test_update_rolls_back_when_installed_version_does_not_match(
    tmp_path, monkeypatch, capsys
):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.3.tar.gz", "1.3")
    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.3")
    )
    monkeypatch.setattr(
        ng,
        "download_archive",
        lambda repo, ref, dest_path, progress=None, opener=None: (
            shutil.copyfile(archive, dest_path) and dest_path
        ),
    )

    def wrong_version_installer(cfg, src_dir, public_url, log_path):
        Path(log_path).write_text("installer claimed success\n", encoding="utf-8")
        write(
            cfg.app_root / "panel" / "app" / "version.py",
            'PANEL_VERSION = "9.9"\nAGENT_VERSION = "9.9"\n',
        )
        return True, 0

    monkeypatch.setattr(ng, "run_installer", wrong_version_installer)
    monkeypatch.setattr(ng, "service_is_active", lambda service: True)
    syscalls = []
    monkeypatch.setattr(
        ng, "systemctl", lambda action, service: (syscalls.append(action) or True, "")
    )
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    combined = out + err
    assert "Verification failed: installed panel reports 9.9, expected v1.3" in combined
    assert "Rolled back to NodeGuard 1.2" in combined
    assert syscalls == ["stop", "start"]
    assert 'PANEL_VERSION = "1.2"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")


def test_update_rolls_back_when_service_is_not_active(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.3.tar.gz", "1.3")
    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.3")
    )
    monkeypatch.setattr(
        ng,
        "download_archive",
        lambda repo, ref, dest_path, progress=None, opener=None: (
            shutil.copyfile(archive, dest_path) and dest_path
        ),
    )

    def good_installer(cfg, src_dir, public_url, log_path):
        Path(log_path).write_text("installer ok\n", encoding="utf-8")
        write(
            cfg.app_root / "panel" / "app" / "version.py",
            'PANEL_VERSION = "1.3"\nAGENT_VERSION = "1.3"\n',
        )
        return True, 0

    monkeypatch.setattr(ng, "run_installer", good_installer)
    monkeypatch.setattr(ng, "service_is_active", lambda service: False)
    syscalls = []
    monkeypatch.setattr(
        ng, "systemctl", lambda action, service: (syscalls.append(action) or True, "")
    )
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    combined = out + err
    assert "service nodeguard-panel.service is not active" in combined
    assert "Rolled back to NodeGuard 1.2" in combined
    assert syscalls == ["stop", "start"]
    assert 'PANEL_VERSION = "1.2"' in (
        install.app_root / "panel" / "app" / "version.py"
    ).read_text(encoding="utf-8")


def test_update_rollback_failure_prints_backup_paths(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)
    archive = make_source_tar(tmp_path / "nodeguard-1.3.tar.gz", "1.3")
    monkeypatch.setattr(
        ng, "fetch_latest_release", lambda repo, **kwargs: ng.Release(tag="v1.3")
    )
    monkeypatch.setattr(
        ng,
        "download_archive",
        lambda repo, ref, dest_path, progress=None, opener=None: (
            shutil.copyfile(archive, dest_path) and dest_path
        ),
    )
    monkeypatch.setattr(ng, "run_installer", lambda cfg, src, url, log: (False, 7))
    monkeypatch.setattr(
        ng, "systemctl", lambda action, service: (False, "unit is masked") if action == "start" else (True, "")
    )
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1
    assert "Automatic rollback did not complete" in err
    assert "service start failed: unit is masked" in err
    assert "Restore manually from the backup files" in err
    assert "nodeguard-pre-update-" in err and "code-pre-update-" in err
    assert list(install.backup_dir.glob("nodeguard-pre-update-*.db"))


# --------------------------------------------------------------------------- #
# Status / version commands, terminal UI and parser
# --------------------------------------------------------------------------- #


def test_status_and_version_commands(tmp_path, monkeypatch, capsys):
    install = FakeInstall(
        tmp_path,
        public_url="http://panel.example.com:8080/secret-panel",
        agents=[("alpha", "1.2", True), ("beta", "1.1", True), ("gamma", "", False)],
    )
    install.apply(monkeypatch)
    monkeypatch.setattr(ng, "service_is_active", lambda service: True)
    code, out, err = run_cli(capsys, "status", "--no-color")
    assert code == 0, err
    assert "NodeGuard status" in out
    assert "Panel version:  1.2" in out
    assert "nodeguard-panel.service (active)" in out
    assert "http://panel.example.com:8080/secret-panel" in out
    assert "0.0.0.0:8080" in out
    assert "/secret-panel" in out and "Direct HTTP" in out
    assert "2 enrolled, 2 online, 1 pending" in out
    assert "1 up to date, 1 outdated" in out
    assert "sudo nodeguard update --check" in out
    assert "sudo nodeguard update" in out
    assert "\x1b[" not in out

    code, out, err = run_cli(capsys, "version")
    assert code == 0 and "nodeguard 1.1" in out
    assert "panel: 1.2" in out and "agent: 1.2" in out

    with pytest.raises(SystemExit) as excinfo:
        ng.main(["--version"])
    assert excinfo.value.code == 0
    assert "nodeguard 1.1" in capsys.readouterr().out


def test_status_and_update_without_installation_report_clearly(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "missing-install"
    monkeypatch.setenv("NODEGUARD_APP_ROOT", str(missing))
    monkeypatch.setenv("NODEGUARD_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setenv("NODEGUARD_CADDYFILE", str(tmp_path / "no.Caddyfile"))
    monkeypatch.setenv("NODEGUARD_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("NO_COLOR", raising=False)

    code, out, err = run_cli(capsys, "status", "--no-color")
    assert code == 1 and "not installed" in err
    code, out, err = run_cli(capsys, "version")
    assert code == 0 and "nodeguard 1.1" in out and "panel: not installed" in out
    code, out, err = run_cli(capsys, "update", "--check", "--no-color")
    assert code == 1 and "not installed" in err

    # Unreadable databases (corrupt file or a root/service-only data directory)
    # must be reported as unknown instead of pretending there are no servers.
    install = FakeInstall(tmp_path / "corrupt")
    install.apply(monkeypatch)
    monkeypatch.setattr(ng, "service_is_active", lambda service: True)
    write(install.db_path, b"this is not a sqlite database")
    code, out, err = run_cli(capsys, "status", "--no-color")
    assert code == 0, err
    assert "Database read:" in out
    assert "unknown (database not readable)" in out
    assert "none enrolled yet" not in out

    install2 = FakeInstall(tmp_path / "perm")
    install2.apply(monkeypatch)
    real_stat = ng.Path.stat

    def fake_stat(self, *args, **kwargs):
        if self == install2.db_path:
            raise PermissionError(13, "Permission denied", str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(ng.Path, "stat", fake_stat)
    info = ng.read_db_info(install2.config())
    assert info["exists"] is True
    assert "Permission denied" in info["error"]
    code, out, err = run_cli(capsys, "status", "--no-color")
    assert code == 0, err
    assert "Database read:  [Errno 13] Permission denied" in out
    assert "(not found)" not in out
    assert "unknown (database not readable)" in out


def test_update_reports_latest_release_lookup_error(tmp_path, monkeypatch, capsys):
    install = FakeInstall(tmp_path)
    install.apply(monkeypatch)

    def offline(repo, **kwargs):
        raise ng.UpdateError("Could not find the latest NodeGuard release (offline)")

    monkeypatch.setattr(ng, "fetch_latest_release", offline)
    code, out, err = run_cli(capsys, "update", "--no-color")
    assert code == 1 and "Could not find the latest NodeGuard release" in err
    assert "Update" not in out.replace("NodeGuard updater", "")


class TTYBuffer(io.StringIO):
    def isatty(self):
        return True

    @property
    def encoding(self):
        return "utf-8"


def test_ui_color_respects_tty_no_color_and_unicode(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    ui = ng.UI(stream=TTYBuffer(), error_stream=TTYBuffer())
    assert ui.color is True and ui.interactive is True and ui.unicode is True
    assert "\x1b[" in ui.paint("hello", "green", "bold")

    monkeypatch.setenv("NO_COLOR", "1")
    disabled = ng.UI(stream=TTYBuffer(), error_stream=TTYBuffer())
    assert disabled.color is False
    assert "\x1b[" not in disabled.paint("hello", "green")

    plain = ng.UI(stream=TTYBuffer(), error_stream=TTYBuffer(), color=False)
    assert plain.color is False
    assert "✓" in plain.glyph("ok")

    class AsciiBuffer(io.StringIO):
        @property
        def encoding(self):
            return "ascii"

    ascii_ui = ng.UI(stream=AsciiBuffer(), error_stream=AsciiBuffer(), color=False)
    assert ascii_ui.unicode is False
    assert ascii_ui.glyph("ok") == "[ok]"
    assert ascii_ui.glyph("arrow") == "->"


def test_parser_no_color_before_and_after_subcommand():
    parser = ng.build_parser()
    assert parser.parse_args(["--no-color", "status"]).no_color is True
    assert parser.parse_args(["status", "--no-color"]).no_color is True
    assert getattr(parser.parse_args(["status"]), "no_color", False) is False
    args = parser.parse_args(["update", "--version", "v1.3", "--check", "--force"])
    assert args.command == "update"
    assert args.version == "v1.3" and args.check is True and args.force is True
    assert args.func is ng.cmd_update


def test_installer_script_still_has_valid_bash_shape():
    script = (ROOT / "install-panel.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/usr/bin/env bash\n")
    assert "\r\n" not in script
    assert script.count("install -m 755 \"${SRC_DIR}/nodeguard\" /usr/local/bin/nodeguard") == 1
    # Existing helper and health modules remain untouched.
    assert "nodeguard-setup-token" in script
    assert "HEALTH_URL=" in script
