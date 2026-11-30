"""Pause policy for games with a reader.

`gga/browser.py` imports this module only when a game has a Reader
(`GameBrowser.start`). The local readers sample the page as it stands and
never need the game paused while reading, so both functions are no-ops by
design: `without_pause` returns the reader unchanged, and
`pause_input_script` returns an empty string, which `browser.py` treats as
"no pause script to inject".
"""


def without_pause(reader):
    """A reader with no pause behaviour to strip: return it unchanged."""
    return reader


def pause_input_script(game_id):
    """No in-game pause policy for local runs: nothing to inject."""
    return ""
