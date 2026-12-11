import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.utils import timezone

from common.forms import BootstrapFormMixin, PhoneField

from .models import Event, FormField, PageSection, TicketCategory

RESERVED_LABELS = {"full name", "name", "email", "email address", "ticket", "ticket category"}


class EventForm(BootstrapFormMixin, forms.ModelForm):
    contact_phone = PhoneField(required=False, max_length=16)

    class Meta:
        model = Event
        fields = [
            "name", "category", "description", "date", "start_time", "end_time", "mode", "venue",
            "organizer_name", "contact_email", "contact_phone", "banner", "logo",
            "registration_start", "registration_end", "max_registrations",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "registration_start": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "registration_end": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "banner": forms.FileInput(attrs={"accept": "image/*"}),
            "logo": forms.FileInput(attrs={"accept": "image/*"}),
        }
        help_texts = {
            "registration_start": "Optional. Leave blank to open immediately after publishing.",
            "registration_end": "Optional. Registration stops automatically after this time.",
            "max_registrations": "Optional overall limit. Leave blank to use the sum of ticket quantities.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()
        self.fields["max_registrations"].widget.attrs["min"] = 1

    def clean_date(self):
        date = self.cleaned_data["date"]
        if not self.instance.pk and date < timezone.localdate():
            raise ValidationError("The event date cannot be in the past.")
        return date

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        if start and end and end <= start:
            self.add_error("end_time", "End time must be after the start time.")
        reg_start, reg_end = cleaned.get("registration_start"), cleaned.get("registration_end")
        if reg_start and reg_end and reg_end <= reg_start:
            self.add_error("registration_end", "Registration end must be after registration start.")
        return cleaned


class ThemeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Event
        fields = ["layout", "primary_color", "font", "hero_heading", "tagline", "highlights"]
        widgets = {
            "primary_color": forms.TextInput(attrs={"type": "color", "class": "form-control-color"}),
            "highlights": forms.Textarea(attrs={"rows": 4}),
        }


class SectionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PageSection
        fields = ["section_type", "title", "content", "visible"]
        widgets = {"content": forms.Textarea(attrs={"rows": 6})}


class TicketForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = TicketCategory
        fields = ["name", "description", "quantity"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].widget.attrs["min"] = 1

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if self.instance.pk and quantity < self.instance.taken:
            raise ValidationError(f"{self.instance.taken} people have already registered for this ticket.")
        return quantity


class FormFieldForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = FormField
        fields = ["label", "field_type", "required", "options", "help_text"]
        widgets = {"options": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event

    def clean_label(self):
        label = self.cleaned_data["label"].strip()
        if label.lower() in RESERVED_LABELS:
            raise ValidationError("Name, email and ticket category are always collected. Pick another label.")
        duplicates = FormField.objects.filter(event=self.event, label__iexact=label)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("You already have a field with this label.")
        return label

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("field_type") in FormField.CHOICE_TYPES:
            options = [o.strip() for o in cleaned.get("options", "").splitlines() if o.strip()]
            if not options:
                self.add_error("options", "Add at least one option (one per line).")
            else:
                cleaned["options"] = "\n".join(dict.fromkeys(options))  # de-duplicate, keep order
        else:
            cleaned["options"] = ""
        return cleaned

    def save(self, commit=True):
        self.instance.options = self.cleaned_data["options"]
        return super().save(commit)


class RegistrationForm(BootstrapFormMixin, forms.Form):
    """Public registration form: fixed fields + the fields the organizer configured."""

    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event

        tickets = list(event.tickets.annotate(taken_count=Count("registrations")))
        event_left = event.seats_remaining
        left = {t.pk: min(t.quantity - t.taken_count, event_left) for t in tickets}
        ticket_field = forms.ModelChoiceField(
            queryset=TicketCategory.objects.filter(pk__in=[pk for pk, n in left.items() if n > 0]),
            empty_label="Select a ticket category",
            label="Ticket category",
            error_messages={"invalid_choice": "That ticket category is no longer available."},
        )
        ticket_field.label_from_instance = lambda t: f"{t.name} ({left.get(t.pk, 0)} left)"
        self.fields["ticket"] = ticket_field

        self.dynamic = []
        for ff in event.form_fields.all():
            key = f"f_{ff.pk}"
            self.fields[key] = self._build_field(ff)
            self.dynamic.append((key, ff))
        self.apply_bootstrap()

    @staticmethod
    def _build_field(ff):
        kw = {"label": ff.label, "required": ff.required, "help_text": ff.help_text}
        choices = [(o, o) for o in ff.option_list]
        kind = ff.field_type
        if kind == "textarea":
            return forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 3}), **kw)
        if kind == "email":
            return forms.EmailField(**kw)
        if kind == "phone":
            return PhoneField(max_length=16, **kw)
        if kind == "number":
            return forms.FloatField(**kw)
        if kind == "dropdown":
            return forms.ChoiceField(choices=[("", "Select...")] + choices, **kw)
        if kind == "radio":
            return forms.ChoiceField(choices=choices, widget=forms.RadioSelect, **kw)
        if kind == "checkbox":
            if choices:
                return forms.MultipleChoiceField(choices=choices, widget=forms.CheckboxSelectMultiple, **kw)
            return forms.BooleanField(**kw)
        if kind == "date":
            return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **kw)
        return forms.CharField(max_length=255, **kw)

    @staticmethod
    def _serialize(value):
        if isinstance(value, bool):
            return "Yes" if value else "No"
        if isinstance(value, (list, tuple)):
            return ", ".join(value)
        if isinstance(value, float):
            return int(value) if value.is_integer() else value
        if isinstance(value, (datetime.date, datetime.datetime)):
            return value.isoformat()
        return "" if value is None else str(value)

    def get_answers(self):
        """JSON-safe {label: value} for every configured field."""
        return {ff.label: self._serialize(self.cleaned_data.get(key)) for key, ff in self.dynamic}

    @property
    def phone(self):
        for key, ff in self.dynamic:
            if ff.field_type == "phone" and self.cleaned_data.get(key):
                return self.cleaned_data[key]
        return ""
