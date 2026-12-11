from django.contrib import admin
from django.db.models import Count

from .models import Event, Registration


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """Platform admin: see all events, take down reported/inappropriate ones."""

    list_display = ("name", "organization", "status", "date", "taken_down", "registration_count")
    list_filter = ("status", "taken_down", "category")
    search_fields = ("name", "slug", "organization__name")
    actions = ["take_down", "restore"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_regs=Count("registrations"))

    @admin.display(description="Registrations", ordering="_regs")
    def registration_count(self, obj):
        return obj._regs

    @admin.action(description="Take down selected events (hide from public)")
    def take_down(self, request, queryset):
        self.message_user(request, f"{queryset.update(taken_down=True)} event(s) taken down.")

    @admin.action(description="Restore selected events")
    def restore(self, request, queryset):
        self.message_user(request, f"{queryset.update(taken_down=False)} event(s) restored.")


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ("registration_id", "full_name", "email", "event", "ticket", "created_at")
    list_filter = ("event",)
    search_fields = ("registration_id", "full_name", "email", "phone")
    list_select_related = ("event", "ticket")

    def has_add_permission(self, request):
        return False
