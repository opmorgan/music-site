"""allauth's sign-in, email and password forms, as this site shows them (see
ACCOUNT_FORMS and templates/account/card_fields.html)."""

from allauth.account import forms
from django.contrib.auth.password_validation import (
    MinimumLengthValidator,
    NumericPasswordValidator,
    get_default_password_validators,
)


class CardForm:
    """No placeholders: a field's placeholder, if it has one, becomes its
    label (allauth's either repeat the label or say more, such as "Username
    or email" for the field labelled "Login"). And the password rules, for
    the template's rules box."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            placeholder = field.widget.attrs.pop("placeholder", None)
            if placeholder:
                field.label = placeholder

    def password_rules(self):
        """The rules in AUTH_PASSWORD_VALIDATORS that static/js/password.js
        can check as you type: each one's text and check ("length" or
        "numeric"). The server checks every rule when the form is sent."""
        rules = []
        for validator in get_default_password_validators():
            if isinstance(validator, MinimumLengthValidator):
                rules.append({"text": validator.get_help_text(), "check": "length", "min_length": validator.min_length})
            elif isinstance(validator, NumericPasswordValidator):
                rules.append({"text": validator.get_help_text(), "check": "numeric"})
        return rules


class LoginForm(CardForm, forms.LoginForm):
    pass


class AddEmailForm(CardForm, forms.AddEmailForm):
    pass


class ChangePasswordForm(CardForm, forms.ChangePasswordForm):
    pass


class SetPasswordForm(CardForm, forms.SetPasswordForm):
    pass


class ResetPasswordKeyForm(CardForm, forms.ResetPasswordKeyForm):
    pass
