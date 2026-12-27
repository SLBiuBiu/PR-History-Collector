from collector.bots import is_bot


def test_public_bot_logins():
    assert is_bot("GitHub-Actions")
    assert is_bot("automation[bot]")
    assert not is_bot("example-user")
    assert not is_bot(None)
