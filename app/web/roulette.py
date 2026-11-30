from time import time
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Device
from app.services import roulette
from app.web.routes import templates

router = APIRouter()


def bank_entries(db):
    row, state = roulette.load_table(db)
    roulette.advance(db, state, time())
    entries = []
    for device in roulette.bank_devices(db):
        reserved = roulette.stake(state["players"].get(str(device.id))) if state["phase"] == "betting" else 0
        entries.append((device, reserved))
    roulette.save_table(db, row, state)
    return entries


@router.get("/roulette", response_class=HTMLResponse)
def bank(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "roulette.html",
                                      {"entries": bank_entries(db), "maximum": roulette.MAX_BALANCE})


@router.get("/roulette/status")
def bank_status(db: Session = Depends(get_db)):
    return {device.id: {"balance": device.roulette_balance - reserved,
                        "reserved": reserved, "payout": device.roulette_payout}
            for device, reserved in bank_entries(db)}


@router.post("/roulette/{id}")
def adjust(id: int, mode: Literal["add", "set"] = Form(), amount: int = Form(ge=0, le=roulette.MAX_BALANCE),
           db: Session = Depends(get_db)):
    row, state = roulette.load_table(db)
    roulette.advance(db, state, time())
    device = db.get(Device, id)
    if device is None or not device.enabled:
        raise HTTPException(404, "Gerät nicht gefunden")
    if state["phase"] == "betting" and roulette.stake(state["players"].get(str(id))):
        raise HTTPException(409, "Das Guthaben kann nach der laufenden Runde geändert werden")
    value = device.roulette_balance + amount if mode == "add" else amount
    if value > roulette.MAX_BALANCE:
        raise HTTPException(422, "Das maximale Guthaben wird überschritten")
    device.roulette_balance = value
    roulette.save_table(db, row, state)
    return RedirectResponse("/roulette", status_code=303)
