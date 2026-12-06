from celery_app import celery_app
from helpers.config import get_settings
from time import sleep 
from datetime import datetime
import logging
import asyncio
logger = logging.getLogger('celery.task')

@celery_app.task(bind=True)#thats celery task
def send_email_reports(self,mail_wait_seconds:int):
    return asyncio.run(_send_email_reports(self,mail_wait_seconds)) 




#task instance celery put  it , object refer to task 
async def _send_email_reports(task_instance,mail_wait_seconds:int):
    started_at = str(datetime.now())
    task_instance.update_state(
        state = "PROGRESS", # standard
        meta={
            "started_at": started_at
        }
    )
    for ix in range(15):
        logger.info(f"send email to user: {ix}")
        await asyncio.sleep(mail_wait_seconds)

    #return put it in result backend
    return {
        "no_emails":15,
        "end_at" : str(datetime.now())
    }
