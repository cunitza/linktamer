from linktamer.desktop import URL_TOKEN, build_launch_argv, exec_to_argv, split_exec


def test_split_exec_quotes_and_escapes():
    assert split_exec(r'"my app" --x "a \"b\""') == ["my app", "--x", 'a "b"']
    assert split_exec(r"a\ b c") == ["a b", "c"]


def test_exec_to_argv_field_codes():
    assert exec_to_argv("/usr/bin/brave-browser %U") == ["/usr/bin/brave-browser", URL_TOKEN]
    assert exec_to_argv("app --url=%u %%") == ["app", f"--url={URL_TOKEN}", "%"]
    assert exec_to_argv("app %f %i %c") == ["app"]


def test_flatpak_exec():
    argv = exec_to_argv("flatpak run --file-forwarding org.mozilla.firefox @@u %u @@")
    assert argv == ["flatpak", "run", "--file-forwarding", "org.mozilla.firefox", URL_TOKEN]


def test_build_launch_argv():
    assert build_launch_argv(["brave"], "https://x") == ["brave", "https://x"]
    assert build_launch_argv(["edge", URL_TOKEN], "https://x",
                             ["--new-window"], app_mode=True) == \
        ["edge", "--new-window", "--app=https://x"]
    assert build_launch_argv(["z", URL_TOKEN], "u", ["-P", "work"]) == ["z", "-P", "work", "u"]
