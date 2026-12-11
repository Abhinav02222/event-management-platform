from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

MAX_IMAGE_MB = 2

phone_validator = RegexValidator(
    r"^\+?[0-9]{7,15}$",
    "Enter a valid phone number (7-15 digits, optional leading +).",
)
hex_color_validator = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Enter a colour such as #0d6efd.")


def validate_image_size(file):
    if file.size > MAX_IMAGE_MB * 1024 * 1024:
        raise ValidationError(f"Image must be smaller than {MAX_IMAGE_MB} MB.")
