"""Views anyone can open without logging in: home, event landing page, confirmation."""
from django.contrib import messages
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import RegistrationForm
from .models import Event, Registration
from .services import RegistrationError, create_registration, send_confirmation_email


def home(request):
    if request.user.is_authenticated and hasattr(request.user, "organization"):
        return redirect("events:dashboard")
    upcoming = (
        Event.objects.filter(status=Event.Status.PUBLISHED, taken_down=False, date__gte=timezone.localdate())
        .select_related("organization")
        .order_by("date", "start_time")[:6]
    )
    return render(request, "home.html", {"events": upcoming})


def public_context(event, form, preview=False):
    is_open, reason = event.registration_status()
    return {
        "event": event,
        "sections": event.sections.filter(visible=True),
        "tickets": list(event.tickets.annotate(taken_count=Count("registrations"))),
        "form": form,
        "is_open": is_open,
        "closed_reason": reason,
        "seats_remaining": event.seats_remaining,
        "preview": preview,
    }


def event_public(request, slug):
    event = get_object_or_404(Event.objects.select_related("organization"), slug=slug)
    if not event.is_public:
        raise Http404
    is_open, reason = event.registration_status()
    form = None
    if request.method == "POST":
        if not is_open:
            messages.error(request, reason)
        else:
            form = RegistrationForm(request.POST, event=event)
            if form.is_valid():
                try:
                    registration = create_registration(event, form)
                except RegistrationError as exc:
                    form.add_error(None, str(exc))
                else:
                    send_confirmation_email(request, registration)
                    return redirect("events:confirmation", slug=event.slug, reg_id=registration.registration_id)
    elif is_open:
        form = RegistrationForm(event=event)
    return render(request, "public/event.html", public_context(event, form))


def confirmation(request, slug, reg_id):
    registration = get_object_or_404(
        Registration.objects.select_related("event", "ticket", "event__organization"),
        registration_id=reg_id,
        event__slug=slug,
    )
    return render(request, "public/confirmation.html", {"registration": registration, "event": registration.event})
