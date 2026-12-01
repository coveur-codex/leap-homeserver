from copy import deepcopy
from secrets import randbelow
from time import time

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from app.models import Device, RouletteTable

MAX_BALANCE = 999_999
CHIPS = (1, 5, 10, 25, 100)
RED = frozenset((1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36))
BET_SECONDS = 30
RESULT_SECONDS = 7
PRESENCE_SECONDS = 15


def multiplier(field, number):
    if field <= 36:
        return 36 if number == field else 0
    if number == 0:
        return 0
    if field <= 39:
        return 3 if (number - 1) % 3 == field - 37 else 0
    if field <= 42:
        return 3 if (number - 1) // 12 == field - 40 else 0
    wins = (number <= 18, number % 2 == 0, number in RED,
            number not in RED, number % 2 == 1, number >= 19)
    return 2 if wins[field - 43] else 0


def load_table(db):
    # Take the database write lock before reading. State and balances are
    # committed together, including when multiple requests settle a round.
    db.execute(insert(RouletteTable).values(id=1, state={}).on_conflict_do_nothing())
    row = db.get(RouletteTable, 1, populate_existing=True)
    state = deepcopy(row.state) or {"phase": "lobby", "round": 0, "deadline": 0,
                          "number": -1, "players": {}}
    return row, state


def save_table(db, row, state):
    row.state = dict(state)
    db.commit()


def stake(player):
    return sum(entry[1] for entry in player["bets"]) if player else 0


def active(player, now):
    return player["seen"] > now - PRESENCE_SECONDS


def begin_round(state, now):
    state.update(phase="betting", round=state["round"] + 1,
                 deadline=now + BET_SECONDS, number=-1)
    for player in state["players"].values():
        player.update(bets=[], ready=False, seq=0)


def advance(db, state, now):
    players = state["players"]
    if state["phase"] == "betting":
        seated = [player for player in players.values() if active(player, now)]
        if now >= state["deadline"] or (seated and all(p["ready"] for p in seated)):
            number = randbelow(37)
            for key, player in players.items():
                device = db.get(Device, int(key))
                if device:
                    unreserved = device.roulette_balance - stake(player)
                    returned = min(MAX_BALANCE - unreserved,
                                   sum(amount * multiplier(field, number) for field, amount in player["bets"]))
                    if player["bets"]:
                        device.roulette_payout = returned
                    device.roulette_balance = unreserved + returned
            state.update(phase="result", number=number, deadline=now + RESULT_SECONDS)
    if state["phase"] == "result" and now >= state["deadline"]:
        state.update(phase="lobby", number=-1, deadline=0)
    if state["phase"] == "lobby":
        state["players"] = {key: p for key, p in players.items() if active(p, now)}
        if len(state["players"]) >= 2:
            begin_round(state, now)


def play(db, row, state, device, command, now):
    advance(db, state, now)
    players = state["players"]
    key = str(device.id)
    player = players.get(key)
    error = ""
    if command.action == "leave":
        if player:
            player["seen"] = 0
        advance(db, state, now)
    elif not player and len(players) == 4:
        error = "full"
    else:
        if not player:
            player = players[key] = {"seen": now, "bets": [], "ready": False, "seq": 0}
        player["seen"] = now
        if command.action != "sync" and state["phase"] == "betting" and command.round == state["round"]:
            if command.seq > player["seq"]:
                player["seq"] = command.seq
                if command.action == "ready":
                    player["ready"] = True
                elif not player["ready"]:
                    if command.action == "undo" and player["bets"]:
                        player["bets"].pop()
                    if command.action == "bet":
                        if command.amount not in CHIPS:
                            error = "chip"
                        elif stake(player) + command.amount > device.roulette_balance:
                            error = "balance"
                        elif len(player["bets"]) >= 64:
                            error = "limit"
                        else:
                            player["bets"].append([command.field, command.amount])
        advance(db, state, now)

    response_players = []
    me = -1
    for player_key, player_state in state["players"].items():
        other = db.get(Device, int(player_key))
        if other is None:
            continue
        if player_key == key:
            me = len(response_players)
        totals = {}
        if state["phase"] != "lobby":
            for field, amount in player_state["bets"]:
                totals[field] = totals.get(field, 0) + amount
        response_players.append({"name": other.child_name or other.name, "color": other.accent_color,
                                 "ready": player_state["ready"] and state["phase"] != "lobby",
                                 "bets": sorted(totals.items())})
    player = state["players"].get(key)
    pending = stake(player) if state["phase"] == "betting" else 0
    response = {"round": state["round"], "phase": state["phase"], "number": state["number"],
                "remaining": max(0, round((state["deadline"] - now) * 1000)),
                "balance": device.roulette_balance - pending, "stake": pending,
                "payout": device.roulette_payout, "me": me, "players": response_players,
                "seq": player["seq"] if player and state["phase"] != "lobby" else 0, "error": error}
    save_table(db, row, state)
    return response


def tick(db):
    now = time()
    current = db.get(RouletteTable, 1)
    if not current or not current.state or not 0 < current.state["deadline"] <= now:
        return
    row, state = load_table(db)
    advance(db, state, time())
    save_table(db, row, state)


def bank_devices(db):
    return db.scalars(select(Device).where(Device.enabled.is_(True)).order_by(Device.name)).all()
