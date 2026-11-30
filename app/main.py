import logging, time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from app import __version__
from app.api.routes import knowledge_asset_router, leap_router, router as api_router
from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Article,Category,Device,Feed
from app.services.devices import initialize_pages
from app.services.feeds import fetch_feed
from app.services.location_data import refresh_configured_locations
from app.web.routes import router as web_router
from app.api.distribution import router as distribution_api
from app.api.communication import router as communication_api
from app.web.distribution import router as distribution_web
logging.basicConfig(level=settings.log_level,format='%(asctime)s %(levelname)s %(name)s %(message)s')
log=logging.getLogger("leap"); START=time.monotonic()
async def scheduled_feeds():
    with SessionLocal() as db:
        now=datetime.now(timezone.utc)
        for feed in db.scalars(select(Feed).where(Feed.enabled==True)).all():
            last=feed.last_fetch.replace(tzinfo=timezone.utc) if feed.last_fetch and feed.last_fetch.tzinfo is None else feed.last_fetch
            if not last or last < now-timedelta(minutes=feed.update_interval): await fetch_feed(feed,db)
async def scheduled_podcasts():
    from app.services.podcasts import refresh_due
    with SessionLocal() as db:
        await refresh_due(db)

async def scheduled_finance():
    from app.services.finance import refresh_configured
    with SessionLocal() as db:
        await refresh_configured(db)

def cleanup():
    with SessionLocal() as db:
        old=db.scalars(select(Article).where(Article.fetched_at<datetime.now(timezone.utc)-timedelta(days=settings.news_retention_days))).all()
        for a in old: db.delete(a)
        from app.services.communication import prune_relay
        prune_relay(db)
        db.commit()
async def scheduled_location_data():
    with SessionLocal() as db:
        count=await refresh_configured_locations(db)
        log.info("location_refresh locations=%s",count)
def seed():
    if not settings.seed_demo_data:return
    with SessionLocal() as db:
        for slug,name in [("technik","Technik"),("gaming","Gaming"),("weltraum","Weltraum"),("tiere","Tiere"),("natur","Natur"),("sport","Sport")]:
            if not db.scalar(select(Category).where(Category.slug==slug)):db.add(Category(slug=slug,name=name))
        db.flush()
        for did,name,avatar,age in [("leap-erik","Erik","dragon",9),("leap-anna","Anna","jellyfish",8),("leap-lars","Lars","walrus",10)]:
            if not db.scalar(select(Device).where(Device.device_id==did)):
                d=Device(device_id=did,name=name,child_name=name,avatar=avatar,age=age);initialize_pages(d);db.add(d)
        db.commit()
def tick_roulette():
    from app.services import roulette
    with SessionLocal() as db:
        roulette.tick(db)

@asynccontextmanager
async def lifespan(app):
    app.state.started_at=datetime.now(timezone.utc)
    from app.services.distribution import ensure_packages
    from app.models import RouletteTable
    with SessionLocal() as db:
        ensure_packages(db)
        roulette_table = db.get(RouletteTable, 1)
        roulette_active = bool(roulette_table and roulette_table.state.get("deadline"))
    from app.api.snake import hub as snake_hub
    snake_hub.start()
    from app.api.connect_four import matchmaker as four_hub
    four_hub.start()
    from app.models import RangierwerkSettings
    from app.services.rangierwerk import YardService
    with SessionLocal() as db:
        yard_settings = db.get(RangierwerkSettings, 1)
        yard_difficulty = yard_settings.difficulty if yard_settings else 1
    yard_hub = YardService(yard_difficulty)
    app.state.rangierwerk = yard_hub
    yard_hub.start()
    from app.services.pfuetzenpost import PondService
    pond_hub = app.state.pfuetzenpost = PondService()
    pond_hub.start()
    from app.services.game_status import registry as game_status
    game_status.register("snake", "Snake (kooperativ)", snake_hub.status)
    game_status.register("connect_four", "Vier Gewinnt", four_hub.status)
    game_status.register("rangierwerk", "Rangierwerk", yard_hub.status)
    game_status.register("pfuetzenpost", "Pfützenpost", pond_hub.status)
    scheduler=AsyncIOScheduler()
    app.state.roulette_scheduler = scheduler
    scheduler.add_job(tick_roulette, "interval", seconds=1, max_instances=1, coalesce=True,
                      id="roulette", next_run_time=datetime.now(timezone.utc) if roulette_active else None)
    log.info("server_start version=%s",__version__); seed(); scheduler.add_job(scheduled_feeds,"interval",minutes=1,max_instances=1,coalesce=True,id="feeds");scheduler.add_job(scheduled_location_data,"interval",seconds=settings.aircraft_cache_seconds,max_instances=1,coalesce=True,id="location-data");scheduler.add_job(cleanup,"cron",hour=3,id="cleanup");scheduler.add_job(scheduled_finance,"interval",minutes=1,max_instances=1,coalesce=True,id="finance");scheduler.add_job(scheduled_podcasts,"interval",minutes=1,max_instances=1,coalesce=True,id="podcasts");scheduler.start()
    try:
        yield
    finally:
        await snake_hub.stop()
        await four_hub.stop()
        await yard_hub.stop()
        await pond_hub.stop()
        from app.services import chill
        await chill.shutdown()
        scheduler.shutdown(wait=False)
app=FastAPI(title="LEAP Home Server",version=__version__,lifespan=lifespan)
app.mount("/static",StaticFiles(directory="app/static"),name="static");app.include_router(api_router);app.include_router(leap_router);app.include_router(knowledge_asset_router);app.include_router(web_router)

app.include_router(distribution_api)
app.include_router(distribution_web)
from app.web.communication import router as communication_web
app.include_router(communication_web)
from app.api.quiz_tracking import router as quiz_tracking_api
app.include_router(quiz_tracking_api)

app.include_router(communication_api)

from app.web.finance import router as finance_web
app.include_router(finance_web)
from app.web.connectivity import router as connectivity_web
app.include_router(connectivity_web)

from app.api.snake import router as snake_api
app.include_router(snake_api)

from app.web.games import router as games_web
app.include_router(games_web)

from app.api.connect_four import router as connect_four_router
app.include_router(connect_four_router)

from app.api.podcasts import router as podcasts_api
from app.web.podcasts import router as podcasts_web
app.include_router(podcasts_api)
app.include_router(podcasts_web)

from app.api.rangierwerk import router as rangierwerk_api
app.include_router(rangierwerk_api)

from app.api.pfuetzenpost import router as pond_api
app.include_router(pond_api)

from app.api.roulette import router as roulette_api
from app.web.roulette import router as roulette_web
app.include_router(roulette_api)
app.include_router(roulette_web)
