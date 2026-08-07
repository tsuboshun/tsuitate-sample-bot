from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from typing import Any

from .move_codec import ROLE_TO_CSA
from .view_codec import clock_seconds, player_view_to_sfen, remaining_fouls


INFO_NONE = 0
INFO_FOUL = 1
INFO_FOUL_UNDER_CHECK = 2
INFO_CHECK = 3


def _capture_between(old_view: dict[str, Any], new_view: dict[str, Any]) -> str | None:
    old_hand = old_view.get("yourHand") or {}
    new_hand = new_view.get("yourHand") or {}
    for role, csa in ROLE_TO_CSA.items():
        if role in {"king", "tokin", "promotedlance", "promotedknight", "promotedsilver", "horse", "dragon"}:
            continue
        if int(new_hand.get(role, 0)) > int(old_hand.get(role, 0)):
            return csa
    return None


def _lost_piece_between(old_view: dict[str, Any], new_view: dict[str, Any]) -> tuple[str, str] | None:
    new_squares = {
        item.get("square")
        for item in new_view.get("yourPieces") or []
        if isinstance(item, dict)
    }
    for item in old_view.get("yourPieces") or []:
        if not isinstance(item, dict) or item.get("square") in new_squares:
            continue
        role = item.get("role")
        csa = ROLE_TO_CSA.get(role)
        square = item.get("square")
        if csa and isinstance(square, str):
            return square, csa
    return None


@dataclass
class GameSession:
    game_id: str
    your_color: str
    positions: dict[int, dict[str, Any]] = field(default_factory=dict)
    latest_view: dict[str, Any] | None = None
    synthetic_ply: int = 0
    last_thought_marker: tuple[int, int, int] | None = None
    last_dispatched_ply: int | None = None
    pending_payload: dict[str, Any] | None = None

    def ingest_initial(self, view: dict[str, Any]) -> None:
        self._validate_view(view)
        self.latest_view = copy.deepcopy(view)
        self.synthetic_ply = max(0, int(view.get("moveNumber", 1)) - 1)
        self.positions = {self.synthetic_ply: self._position(view)}
        self.last_thought_marker = None
        self.last_dispatched_ply = None
        self.pending_payload = None

    def ingest_server_view(self, view: dict[str, Any]) -> None:
        self._validate_view(view)
        if self.latest_view is None:
            self.ingest_initial(view)
            return

        old = self.latest_view
        old_number = int(old.get("moveNumber", 1))
        new_number = int(view.get("moveNumber", 1))
        if new_number < old_number:
            return
        if new_number > old_number:
            lost = _lost_piece_between(old, view)
            destination = lost[0] if lost else None
            capture = lost[1] if lost else None
            color = "-" if self.your_color == "sente" else "+"
            if destination:
                file = destination[0]
                rank = str("abcdefghi".index(destination[1]) + 1)
                last_move = f"{color}00{file}{rank}ZZ"
            else:
                last_move = f"{color}0000ZZ"
            info = INFO_CHECK if view.get("youInCheck") else INFO_NONE
            # A server view contains only the final observed position.  When a
            # reconnect skips multiple server move numbers, recording the full
            # difference would create holes for positions that we never saw.
            self.synthetic_ply += 1
            self.positions[self.synthetic_ply] = self._position(
                view, last_move, info, capture
            )
            self.last_thought_marker = None
            self.pending_payload = None
        self.latest_view = copy.deepcopy(view)

    def record_own_accepted(self, csa_move: str, view: dict[str, Any]) -> None:
        if self.latest_view is None:
            raise ValueError("session has no current view")
        self._validate_view(view)
        capture = _capture_between(self.latest_view, view)
        info = INFO_CHECK if view.get("opponentInCheck") else INFO_NONE
        self.synthetic_ply += 1
        self.positions[self.synthetic_ply] = self._position(
            view, csa_move, info, capture
        )
        self.latest_view = copy.deepcopy(view)
        self.last_thought_marker = None
        self.pending_payload = None

    def record_own_foul(self, csa_move: str, foul_count: int) -> None:
        if self.latest_view is None:
            raise ValueError("session has no current view")
        view = copy.deepcopy(self.latest_view)
        view.setdefault("fouls", {})["you"] = int(foul_count)
        info = INFO_FOUL_UNDER_CHECK if view.get("youInCheck") else INFO_FOUL
        self.synthetic_ply += 1
        self.positions[self.synthetic_ply] = self._position(view, csa_move, info)
        self.latest_view = view
        self.last_thought_marker = None
        self.pending_payload = None

    def should_think(self) -> bool:
        view = self.latest_view
        if not view or view.get("status") != "playing":
            return False
        if view.get("turn") != view.get("yourColor"):
            return False
        fouls = view.get("fouls") or {}
        marker = (
            int(view.get("moveNumber", 1)),
            int(fouls.get("you", 0)),
            self.synthetic_ply,
        )
        if marker == self.last_thought_marker:
            return False
        self.last_thought_marker = marker
        return True

    def strategy_payload(self, *, full_history: bool = False) -> dict[str, Any]:
        if self.latest_view is None:
            raise ValueError("session has no current view")
        if self.pending_payload is not None:
            return copy.deepcopy(self.pending_payload)

        color = "b" if self.your_color == "sente" else "w"
        payload: dict[str, Any] = {
            "requestId": str(uuid.uuid4()),
            "gameId": self.game_id,
            "color": color,
            "number": 0,
            "ply": self.synthetic_ply,
        }
        if full_history:
            expected = set(range(0, self.synthetic_ply + 1))
            if set(self.positions) != expected:
                raise ValueError("strategy payload has an incomplete history")
            payload["positions"] = {
                str(ply): copy.deepcopy(self.positions[ply])
                for ply in sorted(self.positions)
            }
            payload["game"] = self._game_payload()
        elif self.last_dispatched_ply is None:
            expected = set(range(0, self.synthetic_ply + 1))
            if set(self.positions) != expected:
                raise ValueError("initial strategy payload has an incomplete history")
            payload["positions"] = {
                str(ply): copy.deepcopy(self.positions[ply])
                for ply in sorted(self.positions)
            }
            payload["game"] = self._game_payload()
        else:
            first_ply = self.last_dispatched_ply + 1
            expected = set(range(first_ply, self.synthetic_ply + 1))
            available = {ply for ply in self.positions if ply >= first_ply}
            if available != expected or not expected:
                raise ValueError("subsequent strategy payload has an incomplete history")
            payload["basePly"] = self.last_dispatched_ply
            payload["positions"] = {
                str(ply): copy.deepcopy(self.positions[ply])
                for ply in sorted(expected)
            }

        self.pending_payload = copy.deepcopy(payload)
        return payload

    @staticmethod
    def _game_payload() -> dict[str, Any]:
        return {
            "type": "ついたて",
            "param": "visibility_rule=tsuitate",
            "requiredPlayers": {"b": 1, "w": 1},
        }

    def mark_strategy_response(self, payload: dict[str, Any]) -> None:
        if self.pending_payload is None:
            raise ValueError("session has no pending strategy payload")
        if payload.get("requestId") != self.pending_payload.get("requestId"):
            raise ValueError("strategy response does not match the pending request")
        self.last_dispatched_ply = int(self.pending_payload["ply"])
        self.pending_payload = None

    def _position(
        self,
        view: dict[str, Any],
        last_move: str | None = None,
        last_info: int | None = None,
        last_capture: str | None = None,
    ) -> dict[str, Any]:
        b_time, w_time = clock_seconds(view)
        b_fouls, w_fouls = remaining_fouls(view)
        result: dict[str, Any] = {
            "sfen": player_view_to_sfen(view),
            "fouls": {"b": b_fouls, "w": w_fouls},
            "times": {"b": b_time, "w": w_time},
            "byoyomiActive": {"b": False, "w": False},
        }
        if last_move is not None:
            result["lastMove"] = last_move
        if last_info is not None:
            result["lastInfo"] = last_info
        if last_capture is not None:
            result["lastCapture"] = last_capture
        return result

    def _validate_view(self, view: dict[str, Any]) -> None:
        if view.get("gameId") != self.game_id:
            raise ValueError("PlayerView gameId does not match the active game")
        if view.get("yourColor") != self.your_color:
            raise ValueError("PlayerView color does not match the active game")
