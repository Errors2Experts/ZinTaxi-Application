from django.core.management.base import BaseCommand

from apps.fleet.services import apply_due_blocks, send_expiry_reminders


class Command(BaseCommand):
    help = "Apply due 10-day ID blocks (FR-V-07) and send licence expiry reminders (FR-D-06). Run daily from cron."

    def handle(self, *args, **opts):
        blocked = apply_due_blocks()
        reminded = send_expiry_reminders()
        self.stdout.write(self.style.SUCCESS(f"Blocked {blocked} driver(s); sent {reminded} expiry reminder(s)."))
