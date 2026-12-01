from time import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes import device_or_404
from app.core.database import get_db
from app.services import roulette
from app.services.devices import page_enabled

router = APIRouter(prefix="/api/v1")


class RouletteCommand(BaseModel):
    action: Literal["sync", "bet", "undo", "ready", "leave"] = "sync"
    round: int = Field(0, ge=0, le=2**31 - 1)
    seq: int = Field(0, ge=0, le=2**31 - 1)
    field: int = Field(0, ge=0, le=48)
    amount: int = Field(0, ge=0, le=100)


@router.post("/devices/{device_id}/roulette")
def play(device_id: str, command: RouletteCommand, request: Request, db: Session = Depends(get_db)):
    row, state = roulette.load_table(db)
    device = device_or_404(device_id, db)
    if "roulette" not in device.enabled_games or not any(
        page.page_id == "games" and page_enabled(device, page) for page in device.pages
    ):
        raise HTTPException(403, "Spiele sind für dieses Gerät deaktiviert")
    response = roulette.play(db, row, state, device, command, time())
    if response["phase"] != "lobby":
        job = request.app.state.roulette_scheduler.get_job("roulette")
        if job.next_run_time is None:
            job.resume()
    return response
