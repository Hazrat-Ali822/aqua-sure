from django.core.management.base import BaseCommand, CommandError

from apps.accounting.reconciliation import run_checks


class Command(BaseCommand):
    help = (
        "Compare every control account with the records it summarises. Exits with an error if any "
        "differs. Run it daily, before closing a month, and after restoring a backup."
    )

    def handle(self, *args, **options):
        checks = run_checks()
        width = max(len(check.name) for check in checks)
        for check in checks:
            mark = "ok" if check.ok else "DIFFERENCE"
            self.stdout.write(
                f"{check.name:<{width}}  ledger {check.ledger:>16,.2f}  "
                f"records {check.source:>16,.2f}  {mark}"
            )
        failing = [check.name for check in checks if not check.ok]
        if failing:
            raise CommandError(f"The ledger does not reconcile: {', '.join(failing)}.")
        self.stdout.write(self.style.SUCCESS("All accounts reconcile."))
