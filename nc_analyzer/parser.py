import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Callable, Any

_WORD_RE = re.compile(r"([A-Z])([+-]?\d*\.?\d+)")


@dataclass
class GWord:
    letter: str
    value: float


@dataclass
class GLine:
    line_no: int
    raw: str
    words: List[GWord] = field(default_factory=list)
    comment: str = ""


@dataclass
class ModalState:
    motion: Optional[float] = None
    feed: float = 0.0
    rapid_feed: float = 30000.0
    spindle_speed: float = 0.0
    tool: Optional[int] = None
    coord_mode: float = 90.0
    unit: float = 21.0
    plane: float = 17.0
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    i: float = 0.0
    j: float = 0.0
    k: float = 0.0
    r: Optional[float] = None
    spindle_on: bool = False
    coolant_on: bool = False
    coord_system_set: bool = False
    retract_set: bool = False
    unit_set: bool = False
    motion_ever_set: bool = False
    feed_ever_set: bool = False

    def clone(self):
        import copy
        return copy.deepcopy(self)


@dataclass
class ParsedMove:
    line_no: int
    motion: Optional[float]
    start_x: float
    start_y: float
    start_z: float
    end_x: float
    end_y: float
    end_z: float
    i: float = 0.0
    j: float = 0.0
    k: float = 0.0
    r: Optional[float] = None
    feed: float = 0.0
    spindle_speed: float = 0.0
    tool: Optional[int] = None
    is_rapid: bool = False
    is_incremental: bool = False
    plane: float = 17.0
    unit: float = 21.0


@dataclass
class ParsedEvent:
    line_no: int
    event_type: str
    value: Any = None


_ParsedItem = (ParsedMove, ParsedEvent)


class GCodeParser:
    MOTION_CODES = {0, 1, 2, 3, 28, 30, 53, 73, 81, 82, 83, 84, 85, 86, 87, 88, 89}
    M_MODES = {3, 4, 5, 6, 7, 8, 9}

    def __init__(self):
        self._handlers: Dict[str, Callable] = {}
        self._register_defaults()

    def register_handler(self, word_letter, handler):
        self._handlers[word_letter.upper()] = handler

    def _register_defaults(self):
        for letter in "GFMSXYZIJKR":
            self._handlers[letter] = self._handle_default
        self._handlers["T"] = self._handle_T
        self._handlers["M"] = self._handle_M

    def _handle_default(self, word, state, items):
        pass

    def _handle_T(self, word, state, items):
        new_tool = int(word.value)
        if state.tool is not None and state.tool != new_tool:
            items.append(ParsedEvent(
                line_no=0,
                event_type="tool_change",
                value=new_tool
            ))
        state.tool = new_tool

    def _handle_M(self, word, state, items):
        m_val = int(word.value)
        if m_val == 3 or m_val == 4:
            state.spindle_on = True
        elif m_val == 5:
            state.spindle_on = False
        elif m_val == 7 or m_val == 8:
            state.coolant_on = True
        elif m_val == 9:
            state.coolant_on = False
        items.append(ParsedEvent(
            line_no=0,
            event_type="m_code",
            value=m_val
        ))

    def parse_line(self, raw_line, line_no):
        line = raw_line.strip()
        if not line or line.startswith("%") or line.startswith("("):
            comment = ""
            if line.startswith("("):
                comment = line.strip("()")
            return GLine(line_no=line_no, raw=raw_line, comment=comment)
        ci = line.find("(")
        comment = ""
        if ci >= 0:
            comment = line[ci:].strip("()")
            line = line[:ci]
        sc = line.find(";")
        if sc >= 0:
            comment = line[sc + 1:].strip()
            line = line[:sc]
        words = []
        for m in _WORD_RE.finditer(line.upper()):
            letter = m.group(1)
            try:
                val = float(m.group(2))
            except ValueError:
                continue
            words.append(GWord(letter=letter, value=val))
        return GLine(line_no=line_no, raw=raw_line, words=words, comment=comment)

    def parse_program(self, text):
        lines = text.splitlines()
        state = ModalState()
        items = []
        for idx, raw in enumerate(lines, 1):
            gline = self.parse_line(raw, idx)
            if not gline.words:
                items.append(ParsedEvent(line_no=idx, event_type="comment", value=gline.comment))
                continue
            self._process_words(gline, state, items)
        return items, state

    def _process_words(self, gline, state, items):
        g_words = []
        other_words = []
        for w in gline.words:
            if w.letter == "G":
                g_words.append(w)
            else:
                other_words.append(w)

        for w in g_words:
            gv = int(w.value) if w.value == int(w.value) else w.value
            if gv in (90, 91):
                state.coord_mode = gv
                state.coord_system_set = True
            elif gv in (20, 21):
                state.unit = gv
                state.unit_set = True
            elif gv in (17, 18, 19):
                state.plane = gv
            elif gv == 28:
                items.append(ParsedMove(
                    line_no=gline.line_no,
                    motion=28,
                    start_x=state.x, start_y=state.y, start_z=state.z,
                    end_x=0.0, end_y=0.0, end_z=0.0,
                    feed=0, spindle_speed=state.spindle_speed,
                    tool=state.tool, is_rapid=True,
                    is_incremental=False, plane=state.plane, unit=state.unit
                ))
            elif gv == 53:
                pass
            else:
                if gv in self.MOTION_CODES:
                    state.motion = gv
                    state.motion_ever_set = True

        axis_words = {}
        for w in other_words:
            if w.letter in "XYZIJKR":
                axis_words[w.letter] = w.value
            elif w.letter == "F":
                state.feed = w.value
                state.feed_ever_set = True
            elif w.letter == "S":
                state.spindle_speed = w.value
            elif w.letter == "T":
                self._handle_T(w, state, items)
                for it in items:
                    if isinstance(it, ParsedEvent) and it.event_type == "tool_change":
                        it.line_no = gline.line_no
            elif w.letter == "M":
                self._handle_M(w, state, items)
                for it in items:
                    if isinstance(it, ParsedEvent) and it.event_type == "m_code":
                        if it.line_no == 0:
                            it.line_no = gline.line_no
            else:
                handler = self._handlers.get(w.letter)
                if handler:
                    handler(w, state, items)

        has_axis = any(a in axis_words for a in "XYZ")
        if state.motion in (0, 1, 2, 3) and has_axis:
            is_incr = (state.coord_mode == 91)
            sx, sy, sz = state.x, state.y, state.z

            if is_incr:
                ex = sx + axis_words.get("X", 0.0)
                ey = sy + axis_words.get("Y", 0.0)
                ez = sz + axis_words.get("Z", 0.0)
            else:
                ex = axis_words.get("X", sx)
                ey = axis_words.get("Y", sy)
                ez = axis_words.get("Z", sz)

            i_val = axis_words.get("I", 0.0)
            j_val = axis_words.get("J", 0.0)
            k_val = axis_words.get("K", 0.0)
            r_val = axis_words.get("R", None)

            move = ParsedMove(
                line_no=gline.line_no,
                motion=state.motion,
                start_x=sx, start_y=sy, start_z=sz,
                end_x=ex, end_y=ey, end_z=ez,
                i=i_val, j=j_val, k=k_val, r=r_val,
                feed=state.feed,
                spindle_speed=state.spindle_speed,
                tool=state.tool,
                is_rapid=(state.motion == 0),
                is_incremental=is_incr,
                plane=state.plane,
                unit=state.unit,
            )
            items.append(move)
            state.x, state.y, state.z = ex, ey, ez
