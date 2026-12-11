from django.urls import path

from . import public_views, views

app_name = "events"

urlpatterns = [
    # public
    path("", public_views.home, name="home"),
    path("event/<slug:slug>/", public_views.event_public, name="public"),
    path("event/<slug:slug>/confirmation/<str:reg_id>/", public_views.confirmation, name="confirmation"),
    # organization area
    path("dashboard/", views.dashboard, name="dashboard"),
    path("events/new/", views.event_create, name="create"),
    path("events/<int:pk>/", views.event_manage, name="manage"),
    path("events/<int:pk>/edit/", views.event_edit, name="edit"),
    path("events/<int:pk>/status/<str:action>/", views.event_status, name="status"),
    path("events/<int:pk>/delete/", views.event_delete, name="delete"),
    path("events/<int:pk>/preview/", views.event_preview, name="preview"),
    # tickets
    path("events/<int:pk>/tickets/", views.tickets, name="tickets"),
    path("events/<int:pk>/tickets/<int:tid>/edit/", views.ticket_edit, name="ticket_edit"),
    path("events/<int:pk>/tickets/<int:tid>/delete/", views.ticket_delete, name="ticket_delete"),
    # registration form builder
    path("events/<int:pk>/form/", views.form_builder, name="form_builder"),
    path("events/<int:pk>/form/<int:fid>/edit/", views.form_field_edit, name="form_field_edit"),
    path("events/<int:pk>/form/<int:fid>/delete/", views.form_field_delete, name="form_field_delete"),
    path("events/<int:pk>/form/<int:fid>/move/<str:direction>/", views.form_field_move, name="form_field_move"),
    # landing page builder
    path("events/<int:pk>/page/", views.page_builder, name="page_builder"),
    path("events/<int:pk>/page/theme/", views.page_theme, name="page_theme"),
    path("events/<int:pk>/page/sections/<int:sid>/edit/", views.section_edit, name="section_edit"),
    path("events/<int:pk>/page/sections/<int:sid>/delete/", views.section_delete, name="section_delete"),
    path("events/<int:pk>/page/sections/<int:sid>/move/<str:direction>/", views.section_move, name="section_move"),
    path("events/<int:pk>/page/sections/<int:sid>/toggle/", views.section_toggle, name="section_toggle"),
    # participants
    path("events/<int:pk>/participants/", views.participants, name="participants"),
    path("events/<int:pk>/participants/<int:rid>/", views.participant_detail, name="participant_detail"),
]
