from app.models import Device
from app.services import roulette
from app.services.devices import initialize_pages


def test_devices_share_result_and_bank_rejects_reserved_chips(client, db, monkeypatch):
    now = 100_000
    monkeypatch.setattr("app.api.roulette.time", lambda: now)
    monkeypatch.setattr("app.web.roulette.time", lambda: now)
    monkeypatch.setattr(roulette, "time", lambda: now)
    draws = []

    def draw(bound):
        assert bound == 37
        draws.append(17)
        return 17

    monkeypatch.setattr(roulette, "randbelow", draw)
    first = Device(device_id="leap-first", name="First", accent_color="#ff3300")
    second = Device(device_id="leap-second", name="Second", accent_color="#0044ff")
    for device in (first, second):
        device.enabled_games = ["roulette"]
        initialize_pages(device)
        db.add(device)
    db.commit()

    def play(device, **command):
        response = client.post(f"/api/v1/devices/{device.device_id}/roulette", json=command)
        assert response.status_code == 200
        return response.json()

    assert play(first)["phase"] == "betting"
    joined = play(second)
    assert joined["phase"] == "betting"
    assert [p["color"] for p in joined["players"]] == ["#ff3300", "#0044ff"]
    round_id = joined["round"]
    command = {"action": "bet", "round": round_id, "seq": 1, "field": 17, "amount": 10}
    assert play(first, **command)["balance"] == 990
    assert play(first, **command)["balance"] == 990
    assert play(second, action="bet", round=round_id, seq=1, field=45, amount=25)["balance"] == 975
    assert play(second, action="undo", round=round_id, seq=2)["balance"] == 1000
    assert play(second, action="bet", round=round_id, seq=3, field=45, amount=5)["balance"] == 995
    assert "990" in client.get("/roulette").text
    assert client.get("/roulette/status").json()[str(first.id)] == {
        "balance": 990, "reserved": 10, "payout": 0}
    response = client.post(f"/roulette/{first.id}", data={"mode": "set", "amount": 1})
    assert response.status_code == 409
    db.rollback()
    assert play(first, action="ready", round=round_id, seq=2)["phase"] == "betting"
    reply = play(second, action="ready", round=round_id, seq=4)
    assert (reply["phase"], reply["number"], reply["balance"], reply["payout"]) == ("result", 17, 995, 0)
    reply = play(first)
    assert (reply["number"], reply["balance"], reply["payout"]) == (17, 1350, 360)
    assert draws == [17]
    response = client.post(f"/roulette/{first.id}", data={"mode": "add", "amount": 150}, follow_redirects=False)
    assert response.status_code == 303
    assert play(first)["balance"] == 1500


def test_deadline_settles_disconnected_player_from_persisted_table(client, db, monkeypatch):
    from app.models import RouletteTable

    now = 100_000
    monkeypatch.setattr("app.api.roulette.time", lambda: now)
    monkeypatch.setattr(roulette, "time", lambda: now)
    monkeypatch.setattr(roulette, "randbelow", lambda _: 0)
    first = Device(device_id="first", name="First")
    second = Device(device_id="second", name="Second")
    for device in (first, second):
        device.enabled_games = ["roulette"]
        initialize_pages(device)
        db.add(device)
    db.commit()
    first_url = "/api/v1/devices/first/roulette"
    client.post(first_url, json={})
    state = client.post("/api/v1/devices/second/roulette", json={}).json()
    bet = {"action": "bet", "round": state["round"], "seq": 1, "field": 0, "amount": 5}
    assert client.post(first_url, json=bet).json()["stake"] == 5
    client.post(first_url, json={"action": "leave"})
    now += roulette.BET_SECONDS + 1
    roulette.tick(db)
    roulette.tick(db)
    db.refresh(first)
    table = db.get(RouletteTable, 1).state
    assert (table["phase"], table["number"]) == ("result", 0)
    assert (first.roulette_balance, first.roulette_payout) == (1175, 180)


def test_one_device_can_settle_and_start_the_next_online_round(client, db, monkeypatch):
    now = 100_000
    monkeypatch.setattr("app.api.roulette.time", lambda: now)
    monkeypatch.setattr(roulette, "time", lambda: now)
    monkeypatch.setattr(roulette, "randbelow", lambda _: 0)
    device = Device(device_id="alone", name="Alone", enabled_games=["roulette"])
    initialize_pages(device)
    db.add(device)
    db.commit()

    def play(**command):
        response = client.post("/api/v1/devices/alone/roulette", json=command)
        assert response.status_code == 200
        return response.json()

    first = play()
    assert first["phase"] == "betting" and len(first["players"]) == 1
    assert play(action="bet", round=first["round"], seq=1, field=0, amount=5)["balance"] == 995
    settled = play(action="ready", round=first["round"], seq=2)
    assert (settled["phase"], settled["number"], settled["balance"]) == ("result", 0, 1175)

    now += roulette.RESULT_SECONDS + 1
    repeat = play()
    assert repeat["phase"] == "betting" and repeat["round"] == first["round"] + 1
    assert repeat["stake"] == 0 and repeat["balance"] == 1175
