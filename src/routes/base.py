from fastapi import FastAPI , APIRouter , Depends
import os
from helpers.config import get_settings , Settings
from datetime import datetime
from time import sleep
import logging
from tasks.mail_service import send_email_reports

logger = logging.getLogger('uvicorn.error')
base_router = APIRouter(
    prefix = "/api/v1" ,
    tags = ["api_v1"]
)

@base_router.get("/")
async def welcome(app_sett : Settings=Depends(get_settings)):
    # app_sett = get_settings()
    name = app_sett.APP_NAME
    version = app_sett.VERSION
    return {
        "name" : name,
        "version":version,
        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
#try to change in org not local files 

@base_router.get("/send_reports")
async def send_reports(app_sett : Settings=Depends(get_settings)):

    # for ix in range(15):
    #     logger.info(f"send email to user: {ix}")
    #     sleep(3) #thats for fastapi app i want it in celery

    task = send_email_reports.delay(
        mail_wait_seconds=3
    )

    return {
        "success":True,
        # "message" : "send 15 emails"
        "task_id":task.id
    }