from __future__ import absolute_import, unicode_literals
import os

from celery import Celery
from django.conf import settings
from celery.schedules import crontab

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('config')
app.conf.enable_utc = False
app.conf.update(timezone='Europe/Moscow')

app.config_from_object('django.conf:settings', namespace='CELERY')

app.conf.beat_schedule = {
    'test_schedule': {
        'task': 'commission.tasks.run_patch_task',
        'schedule': crontab(hour=10, minute=56),
        'options': {'expires': 3600 },
    },
    'auto_publish_morning': {
        'task': 'communities.tasks.schedule_publications_with_apps',
        'schedule': crontab(hour=8, minute=0),
        'options': {'expires': 3600 * 4},
    },
    'auto_publish_afternoon': {
        'task': 'communities.tasks.schedule_publications_with_apps',
        'schedule': crontab(hour=16, minute=0),
        'options': {'expires': 3600 * 4},
    },
    'auto_publish_evening': {
        'task': 'communities.tasks.schedule_publications_with_apps',
        'schedule': crontab(hour=2, minute=30),
        'options': {'expires': 3600 * 4},
    },

    'daily_update_story_ratings': {
        'task': 'communities.tasks.daily_update_story_ratings',
        'schedule': crontab(hour=3, minute=30),
    },
    'update-user-balances-daily': {
        'task': 'core.tasks.update_balances_task',
        'schedule': crontab(hour=4, minute=00),
    },
}

app.autodiscover_tasks()

@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}')

