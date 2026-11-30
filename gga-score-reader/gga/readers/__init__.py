"""Local score readers for the four sample games.

The participant dataset ships no readers (`READERS` was empty: the official
ground-truth readers are withheld, and scoring happens in the evaluation
gateway). These are local replacements written from each game's own code, so
local runs can measure a full game's score the way the leaderboard does.
The score comes from the game's own state, never pixels.

Each Reader pins its bundle file by sha256 and instruments it at serve time
(`gga/state.py`): `replace` for an anchor that must occur exactly once, or
`append` for code added at the end of a classic script (same scope as the
game's globals). The page then exposes `globalThis.__ggaGroundTruthRead()`
returning {state, value, details?}; `gga/state.py`'s OBSERVER_JS polls it
every animation frame and keeps the run's best value, so a score that resets
(off_line per life, blarglike on restart, asteroid per attempt) still leaves
its best reading behind.

- off_line: plain JS (Ga engine). The displayed score is
  `Math.floor(score / 10)`; `score` resets per life in `reset()`, the
  observer keeps the best life. State from scene visibility and `g.state`.
- asteroid_capitalist: Phaser 3 webpack bundle. The module-scope
  `var x={score:0}` is the dollars total (`SCOREAWARDED` adds to it); `x.world`
  exists only while a run is live (`GAME.STARTED` creates it, `GAME.ENDED`
  clears it). The reader is defined by `replace` at the `x` declaration so it
  closes over the module scope.
- blarglike: GameMaker HTML5. `global.gmlplayer_score` is maintained by
  `gml_Script_scr_update_player_score` as floor x nutrients (the game's own
  metric); `global.gmlplayer_health == 0` is death, `g_pBuiltIn.room` is the
  current room (title is `room_first`).
- cavebots: Go + Ebiten WASM; no clean JS hook found yet (see
  runs/score-reader-fix.md §5). No Reader is registered for it until one is.
"""
from __future__ import annotations

from ..state import Hook, Reader, reader_js

_OFF_LINE_READER_JS = reader_js("""
  try {
    if (typeof g === "undefined" || typeof gameScene === "undefined"
        || typeof startScene === "undefined") return {state: "loading", value: 0};
    var value = Math.floor(score / 10);
    if (gameScene.visible) return {state: "playing", value: value};
    if (typeof end !== "undefined" && g.state === end) return {state: "terminal", value: value};
    return {state: "menu", value: 0};
  } catch (e) {
    return {state: "unavailable", reason: "off_line reader: " + String(e)};
  }
""")

_ASTEROID_READER_DEF = (
    'var x={score:0};'
    'var __ggaAsteroidSawWorld=false;'
    'globalThis.__ggaGroundTruthRead=function(){'
    'try{var w=x.world;'
    'if(w){__ggaAsteroidSawWorld=true;return{state:"playing",value:x.score};}'
    'if(__ggaAsteroidSawWorld)return{state:"terminal",value:x.score};'
    'return{state:"menu",value:0};'
    '}catch(e){return{state:"unavailable",reason:"asteroid reader: "+String(e)};}};'
)

_BLARGLIKE_READER_JS = reader_js("""
  try {
    if (typeof global === "undefined" || typeof g_pBuiltIn === "undefined" || !global)
      return {state: "loading", value: 0};
    var score = global.gmlplayer_score;
    if (typeof score !== "number" || !isFinite(score))
      return {state: "unavailable", reason: "blarglike: no player score yet"};
    if (global.gmlplayer_health === 0) return {state: "terminal", value: score};
    if (g_pBuiltIn.room === g_pBuiltIn.room_first) return {state: "menu", value: 0};
    return {state: "playing", value: score};
  } catch (e) {
    return {state: "unavailable", reason: "blarglike reader: " + String(e)};
  }
""")

READERS: dict[str, Reader] = {
    "off_line": Reader(
        game="off_line",
        hooks=(Hook(
            path="Racing/off-line/web_build/src/js/script.js",
            sha256="9a5bdb2ef5087c8f4d6561299d996147952642ac4634053018e41733282cce30",
            append=_OFF_LINE_READER_JS,
        ),),
        note="displayed score Math.floor(score/10); state from scene visibility and g.state",
    ),
    "asteroid_capitalist": Reader(
        game="asteroid_capitalist",
        hooks=(Hook(
            path="Action/asteroid-capitalist/web_build/dist/app.js",
            sha256="9e2953a511d63e12c5d0171b58750d8dce6f6f8660d184d558fbcfb80057fefb",
            replace=(("var x={score:0};", _ASTEROID_READER_DEF),),
        ),),
        note="module-scope x.score (dollars); x.world live only during a run, latched to terminal",
    ),
    "blarglike": Reader(
        game="blarglike",
        hooks=(Hook(
            path="Adventure/blarglike/web_build/html5game/Blarglike.js",
            sha256="99b7a2a6ed3fca7d63fd2b5b0fc235f1ffc8fa9362e118f80bc230706bd15a17",
            append=_BLARGLIKE_READER_JS,
        ),),
        note="global.gmlplayer_score (floor x nutrients); death is health == 0, menu is the title room",
    ),
}
