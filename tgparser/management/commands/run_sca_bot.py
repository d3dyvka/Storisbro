from django.core.management.base import BaseCommand
from tgparser.bots.sca_bot import run

class Command(BaseCommand):
    help = 'Запускает Telegram-бота для СЦА'

    def handle(self, *args, **kwargs):
        run()
