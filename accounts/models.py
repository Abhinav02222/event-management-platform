from django.conf import settings
from django.db import models

from common.validators import phone_validator, validate_image_size


class Organization(models.Model):
    """Profile for an organizer. One Django User <-> one Organization."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organization")
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16, validators=[phone_validator])
    logo = models.ImageField(upload_to="org_logos/", blank=True, validators=[validate_image_size])
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def email(self):
        return self.user.email
