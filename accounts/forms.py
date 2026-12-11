from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from common.forms import BootstrapFormMixin, PhoneField
from common.validators import validate_image_size

from .models import Organization

User = get_user_model()


class SignupForm(BootstrapFormMixin, forms.Form):
    org_name = forms.CharField(label="Organization name", max_length=120)
    email = forms.EmailField()
    phone = PhoneField(max_length=16)
    password = forms.CharField(widget=forms.PasswordInput(attrs={"minlength": 8}), help_text="At least 8 characters.")
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={"minlength": 8}))
    logo = forms.ImageField(required=False, validators=[validate_image_size], help_text="PNG/JPG, max 2 MB.")
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(username__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        password, confirm = cleaned.get("password"), cleaned.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        elif password:
            try:
                validate_password(password)
            except ValidationError as exc:
                self.add_error("password", exc)
        return cleaned

    def save(self):
        data = self.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(username=data["email"], email=data["email"], password=data["password"])
            Organization.objects.create(
                user=user,
                name=data["org_name"],
                phone=data["phone"],
                logo=data.get("logo") or "",
                description=data.get("description", ""),
            )
        return user


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()
