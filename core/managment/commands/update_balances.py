# core/management/commands/update_balances.py
import logging
from django.core.management.base import BaseCommand

from core.services import update_balances

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Обновление балансов пользователей (перенос логики в core.services.update_balances)"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Не вносить изменений в БД, только логировать")

    def handle(self, *args, **options):
        dry_run = options.get("dry_run", False)
        logger.info("[CMD] Start update_balances command (dry_run=%s)", dry_run)
        result = update_balances(dry_run=dry_run)
        logger.info("[CMD] update_balances finished: %s", result)
        self.stdout.write(self.style.SUCCESS(f"update_balances finished: {result}"))
