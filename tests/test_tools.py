"""Read-only tools + the permission/path-safety layer."""

from scratchforge.tools import Registry


def test_read_and_list(tmp_path):
    (tmp_path / "a.txt").write_text("hello world", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    reg = Registry(tmp_path)

    content, is_error = reg.dispatch("read_file", {"path": "a.txt"}, ["read_file"])
    assert not is_error and "hello world" in content

    listing, is_error = reg.dispatch("list_dir", {"path": "."}, ["list_dir"])
    assert not is_error and "a.txt" in listing and "sub/" in listing


def test_grep(tmp_path):
    (tmp_path / "a.txt").write_text("alpha\nBETA line\ngamma", encoding="utf-8")
    reg = Registry(tmp_path)
    out, is_error = reg.dispatch("grep", {"pattern": "beta", "path": "."}, ["grep"])
    assert not is_error and "BETA line" in out


def test_permission_denied_outside_scope(tmp_path):
    reg = Registry(tmp_path)
    content, is_error = reg.dispatch("read_file", {"path": "a.txt"}, ["list_dir"])
    assert is_error and "Permission denied" in content


def test_path_confinement(tmp_path):
    reg = Registry(tmp_path)
    content, is_error = reg.dispatch("read_file", {"path": "../secret"}, ["read_file"])
    assert is_error and "escapes" in content
