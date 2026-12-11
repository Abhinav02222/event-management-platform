from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.text import slugify

from accounts.models import Organization
from common.validators import hex_color_validator, phone_validator, validate_image_size

FONTS = {
    # key: (label, CSS font stack, Google Fonts family query or "")
    "system": ("System default", "system-ui, -apple-system, Segoe UI, Roboto, sans-serif", ""),
    "inter": ("Inter", "Inter, sans-serif", "Inter:wght@400;600;700"),
    "poppins": ("Poppins", "Poppins, sans-serif", "Poppins:wght@400;600;700"),
    "merriweather": ("Merriweather (serif)", "Merriweather, Georgia, serif", "Merriweather:wght@400;700"),
}


def unique_slug(name):
    base = slugify(name)[:140] or "event"
    slug, n = base, 2
    while Event.objects.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft (not public)"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Registrations closed"
        CANCELLED = "cancelled", "Cancelled"

    class Mode(models.TextChoices):
        OFFLINE = "offline", "Offline (in person)"
        ONLINE = "online", "Online"

    class Layout(models.TextChoices):
        CLASSIC = "classic", "Classic (banner on top)"
        MODERN = "modern", "Modern (full-width hero)"

    CATEGORIES = [
        ("conference", "Conference"), ("workshop", "Workshop"), ("hackathon", "Hackathon"),
        ("webinar", "Webinar"), ("meetup", "Meetup"), ("cultural", "Cultural"),
        ("sports", "Sports"), ("other", "Other"),
    ]

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="events")
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True, editable=False)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=CATEGORIES, default="other")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.OFFLINE)
    venue = models.CharField("Venue / meeting link", max_length=255)
    organizer_name = models.CharField(max_length=120)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    banner = models.ImageField(upload_to="event_banners/", blank=True, validators=[validate_image_size])
    logo = models.ImageField(upload_to="event_logos/", blank=True, validators=[validate_image_size])

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    taken_down = models.BooleanField(default=False, help_text="Set by the platform admin to hide a reported event.")
    registration_start = models.DateTimeField(null=True, blank=True)
    registration_end = models.DateTimeField(null=True, blank=True)
    max_registrations = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])

    # Landing page appearance
    layout = models.CharField(max_length=10, choices=Layout.choices, default=Layout.CLASSIC)
    primary_color = models.CharField(max_length=7, default="#0d6efd", validators=[hex_color_validator])
    font = models.CharField(max_length=15, choices=[(k, v[0]) for k, v in FONTS.items()], default="system")
    hero_heading = models.CharField(max_length=200, blank=True, help_text="Leave blank to use the event name.")
    tagline = models.CharField(max_length=255, blank=True)
    highlights = models.TextField(blank=True, help_text="One highlight per line.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self.name)
        super().save(*args, **kwargs)

    # ---- URLs / display helpers
    @property
    def public_path(self):
        return reverse("events:public", kwargs={"slug": self.slug})

    @property
    def font_stack(self):
        return FONTS[self.font][1]

    @property
    def google_font_href(self):
        family = FONTS[self.font][2]
        return f"https://fonts.googleapis.com/css2?family={family}&display=swap" if family else ""

    @property
    def is_public(self):
        return self.status != self.Status.DRAFT and not self.taken_down

    @property
    def is_past(self):
        return self.date < timezone.localdate()

    # ---- Capacity
    @property
    def total_taken(self):
        return self.registrations.count()

    @property
    def capacity(self):
        total = self.tickets.aggregate(s=Sum("quantity"))["s"] or 0
        return min(total, self.max_registrations) if self.max_registrations else total

    @property
    def seats_remaining(self):
        return max(self.capacity - self.total_taken, 0)

    def registration_status(self, now=None):
        """Return (is_open, reason). Single source of truth for 'can people register?'."""
        now = now or timezone.now()
        if self.taken_down:
            return False, "This event is not available."
        if self.status == self.Status.DRAFT:
            return False, "This event has not been published yet."
        if self.status == self.Status.CANCELLED:
            return False, "This event has been cancelled."
        if self.status == self.Status.CLOSED:
            return False, "Registrations are closed."
        if self.is_past:
            return False, "This event has already taken place."
        if self.registration_start and now < self.registration_start:
            when = timezone.localtime(self.registration_start).strftime("%d %b %Y, %I:%M %p")
            return False, f"Registrations open on {when}."
        if self.registration_end and now > self.registration_end:
            return False, "The registration period has ended."
        if self.seats_remaining <= 0:
            return False, "Sold out - no seats remaining."
        return True, ""


class PageSection(models.Model):
    class Type(models.TextChoices):
        ABOUT = "about", "About the Event"
        SCHEDULE = "schedule", "Event Schedule"
        SPEAKERS = "speakers", "Speakers / Guests"
        SPONSORS = "sponsors", "Sponsors"
        VENUE = "venue", "Venue Details"
        FAQS = "faqs", "FAQs"
        CONTACT = "contact", "Contact Information"

    HELP = {
        "about": "Free text. Leave empty to reuse the event description.",
        "schedule": "One item per line:  Time | Session title | optional description",
        "speakers": "One person per line:  Name | Role / company | optional short bio",
        "sponsors": "One sponsor per line:  Name | optional https://website",
        "venue": "Extra directions, parking or joining instructions. Venue and mode come from the event details.",
        "faqs": "One per line:  Question | Answer",
        "contact": "Extra notes. Organizer, email and phone come from the event details.",
    }

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="sections")
    section_type = models.CharField(max_length=10, choices=Type.choices)
    title = models.CharField(max_length=120)
    content = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    visible = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.event.name} - {self.title}"

    @property
    def help_text(self):
        return self.HELP.get(self.section_type, "")


class TicketCategory(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="tickets")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "ticket categories"

    def __str__(self):
        return f"{self.name} ({self.event.name})"

    @property
    def taken(self):
        if hasattr(self, "taken_count"):  # set by .annotate(taken_count=Count("registrations"))
            return self.taken_count
        return self.registrations.count()

    @property
    def remaining(self):
        return max(self.quantity - self.taken, 0)


class FormField(models.Model):
    class FieldType(models.TextChoices):
        TEXT = "text", "Short text"
        TEXTAREA = "textarea", "Long text"
        EMAIL = "email", "Email"
        PHONE = "phone", "Phone"
        NUMBER = "number", "Number"
        DROPDOWN = "dropdown", "Dropdown"
        RADIO = "radio", "Radio buttons"
        CHECKBOX = "checkbox", "Checkboxes"
        DATE = "date", "Date"

    CHOICE_TYPES = ("dropdown", "radio", "checkbox")

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="form_fields")
    label = models.CharField(max_length=100)
    field_type = models.CharField(max_length=10, choices=FieldType.choices, default=FieldType.TEXT)
    required = models.BooleanField(default=False)
    options = models.TextField(blank=True, help_text="For dropdown / radio / checkbox: one option per line.")
    help_text = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.label} ({self.field_type})"

    @property
    def option_list(self):
        return [line.strip() for line in self.options.splitlines() if line.strip()]


def new_registration_id():
    return "EVT-" + get_random_string(10, allowed_chars="ABCDEFGHJKLMNPQRSTUVWXYZ23456789")


class Registration(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    # RESTRICT: a ticket with registrations cannot be deleted, but deleting the whole event still works.
    ticket = models.ForeignKey(TicketCategory, on_delete=models.RESTRICT, related_name="registrations")
    registration_id = models.CharField(max_length=20, unique=True, editable=False, default=new_registration_id)
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=16, blank=True)
    answers = models.JSONField(default=dict, blank=True)  # {field label: submitted value}
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["event", "email"], name="one_registration_per_email_per_event"),
        ]

    def __str__(self):
        return f"{self.registration_id} - {self.full_name}"
