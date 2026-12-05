"""Sign-in steps that differ from allauth's (see adapter.py)."""

from allauth.account.stages import EmailVerificationStage


class StaffSkipEmailVerificationStage(EmailVerificationStage):
    """Asks for a confirmed email at sign-in, except from staff.

    Staff accounts are made with `createsuperuser` or in the admin, and may
    have no email address at all. Sign-up never makes one.
    """

    def handle(self):
        if self.login.user.is_staff:
            return None, True
        return super().handle()
