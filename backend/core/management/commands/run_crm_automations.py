from django.core.management.base import BaseCommand
from core.automation_engine import process_due_runs


class Command(BaseCommand):
    help = "Executes due CRM automation workflows (safe DB-backed queue with retries and backoff)."

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=50, help='Maximum runs to process in one batch.')

    def handle(self, *args, **options):
        summary = process_due_runs(limit=options['limit'])
        self.stdout.write(self.style.SUCCESS(
            f"Automation batch complete: processed={summary['processed']} "
            f"completed={summary['completed']} skipped={summary['skipped']} "
            f"cancelled={summary['cancelled']} failed={summary['failed']} dead_letter={summary['dead_letter']}"
        ))
