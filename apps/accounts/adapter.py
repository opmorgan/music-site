"""How allauth (sign-up and sign-in) behaves on this site."""

from allauth.account.adapter import DefaultAccountAdapter


class AccountAdapter(DefaultAccountAdapter):
    def get_login_stages(self):
        # By dotted path: importing allauth's stages here would be circular.
        ours = "apps.accounts.stages.StaffSkipEmailVerificationStage"
        default = "allauth.account.stages.EmailVerificationStage"
        return [ours if stage == default else stage for stage in super().get_login_stages()]
