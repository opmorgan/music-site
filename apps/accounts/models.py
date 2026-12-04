from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """The site's user model.

    Empty for now. It exists from the first migration because Django makes
    it very hard to switch to a custom user model later.
    """
